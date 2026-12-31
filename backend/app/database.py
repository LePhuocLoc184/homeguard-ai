"""Database engine (PostgreSQL + SQLite fallback), connection pooling, slow query monitor,
advisory-locked versioned migrations, and index management (Phase 6)."""

import hashlib
import logging
import secrets
import threading
import time
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Dict, Generator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

_QUERY_LATENCIES_MS: deque[float] = deque(maxlen=250)
_QUERY_LATENCIES_LOCK = threading.Lock()
_MIGRATION_ADVISORY_LOCK_ID = 884210


def get_avg_query_latency_ms() -> float:
    with _QUERY_LATENCIES_LOCK:
        if not _QUERY_LATENCIES_MS:
            return 0.0
        return round(sum(_QUERY_LATENCIES_MS) / len(_QUERY_LATENCIES_MS), 2)


def build_engine(url: str) -> Engine:
    """Create a tuned SQLAlchemy Engine for PostgreSQL (`psycopg`) or SQLite."""
    if url.startswith("sqlite"):
        return create_engine(
            url,
            connect_args={"check_same_thread": False},
            pool_pre_ping=True,
        )

    # PostgreSQL (psycopg3) tuned for low-RAM VPS (1-2 vCPU, 1-2GB RAM)
    pg_options = (
        f"-c statement_timeout={int(settings.db_statement_timeout_ms)} "
        f"-c lock_timeout={int(settings.db_lock_timeout_ms)} "
        f"-c idle_in_transaction_session_timeout={int(settings.db_idle_tx_timeout_ms)}"
    )
    connect_args: Dict[str, str] = {"options": pg_options}
    if settings.db_sslmode.strip():
        connect_args["sslmode"] = settings.db_sslmode.strip()

    return create_engine(
        url,
        connect_args=connect_args,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        pool_recycle=settings.db_pool_recycle,
        pool_timeout=settings.db_pool_timeout,
    )


engine = build_engine(settings.effective_database_url)


def _attach_listeners(target_engine: Engine, is_sqlite: bool) -> None:
    if is_sqlite:
        @event.listens_for(target_engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.close()

    @event.listens_for(target_engine, "before_cursor_execute")
    def _before_cursor_execute(_conn, _cursor, _stmt, _params, context, _executemany) -> None:
        context._hg_query_start = time.perf_counter()

    @event.listens_for(target_engine, "after_cursor_execute")
    def _after_cursor_execute(_conn, _cursor, statement, _params, context, _executemany) -> None:
        start = getattr(context, "_hg_query_start", None)
        if start is None:
            return
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        with _QUERY_LATENCIES_LOCK:
            _QUERY_LATENCIES_MS.append(elapsed_ms)
        if elapsed_ms > 200.0:
            snippet = " ".join((statement or "").split())[:140]
            logger.warning("Slow SQL query (%.1fms): %s", elapsed_ms, snippet)


_attach_listeners(engine, settings.is_sqlite)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class for SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        try:
            db.close()
        except Exception as exc:
            logger.debug("Ignored DB session close error (connection likely recycled): %s", exc)


@contextmanager
def db_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        raise
    finally:
        try:
            db.close()
        except Exception as exc:
            logger.debug("Ignored db_session close error: %s", exc)


def _migrate_sqlite_columns(mig_engine: Engine) -> None:
    """Safely add Phase 2-6 columns to existing SQLite tables without data loss."""
    migrations: Dict[str, Dict[str, str]] = {
        "users": {
            "totp_secret_enc": "TEXT",
            "totp_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "recovery_codes_json": "TEXT NOT NULL DEFAULT '[]'",
        },
        "audit_logs": {
            "prev_hash": "VARCHAR(64) NOT NULL DEFAULT ''",
            "entry_hash": "VARCHAR(64) NOT NULL DEFAULT ''",
        },
        "system_state": {
            "face_match_threshold": "FLOAT NOT NULL DEFAULT 0.363",
            "schedule_notify_telegram": "BOOLEAN NOT NULL DEFAULT 1",
            "vision_provider": "VARCHAR(32) NOT NULL DEFAULT 'mock'",
            "vision_model": "VARCHAR(120) NOT NULL DEFAULT 'gemini-2.5-flash'",
            "vision_enable_on_yellow": "BOOLEAN NOT NULL DEFAULT 0",
            "vision_daily_date": "VARCHAR(16)",
            "vision_daily_calls": "INTEGER NOT NULL DEFAULT 0",
            "daily_digest_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "daily_digest_time": "VARCHAR(8) NOT NULL DEFAULT '21:00'",
            "last_digest_date": "VARCHAR(16)",
            "yolo_model_variant": "VARCHAR(32) NOT NULL DEFAULT 'yolo11n'",
            "face_ambiguity_margin": "FLOAT NOT NULL DEFAULT 0.05",
            "anti_spoof_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "vehicle_plate_hint_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "session_idle_timeout_minutes": "INTEGER NOT NULL DEFAULT 60",
            "escalation_delay_minutes": "INTEGER NOT NULL DEFAULT 3",
            "loitering_threshold_seconds": "INTEGER NOT NULL DEFAULT 90",
            "webhook_escalation_url_enc": "TEXT NOT NULL DEFAULT ''",
            "vision_api_key_enc": "TEXT NOT NULL DEFAULT ''",
            "low_disk_alerted_date": "VARCHAR(16)",
            "maintenance_until": "DATETIME",
            "maintenance_note": "VARCHAR(200) NOT NULL DEFAULT ''",
            "mode_profiles_json": "TEXT NOT NULL DEFAULT '{}'",
            "pending_house_mode": "VARCHAR(20)",
            "pending_mode_at": "DATETIME",
            "pending_mode_by": "VARCHAR(64)",
            "revert_to_mode": "VARCHAR(20)",
            "revert_at": "DATETIME",
            "last_panic_at": "DATETIME",
            "panic_active_until": "DATETIME",
            "presence_auto_switch": "BOOLEAN NOT NULL DEFAULT 1",
            "night_watch_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "night_watch_time": "VARCHAR(8) NOT NULL DEFAULT '23:00'",
            "last_night_watch_date": "VARCHAR(16)",
            "last_vacation_morning_date": "VARCHAR(16)",
            "llm_skipped_by_offline_ai": "INTEGER NOT NULL DEFAULT 0",
            "llm_skipped_by_dedup": "INTEGER NOT NULL DEFAULT 0",
            "llm_called_ambiguous": "INTEGER NOT NULL DEFAULT 0",
            "llm_called_manual": "INTEGER NOT NULL DEFAULT 0",
            "vapid_public_key": "VARCHAR(256) NOT NULL DEFAULT ''",
            "vapid_private_key_enc": "TEXT NOT NULL DEFAULT ''",
        },
        "cameras": {
            "roi_polygons_json": "TEXT NOT NULL DEFAULT '[]'",
            "heartbeat_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "offline_timeout_minutes": "INTEGER NOT NULL DEFAULT 15",
            "last_seen_at": "DATETIME",
            "is_offline": "BOOLEAN NOT NULL DEFAULT 0",
            "offline_alerted_at": "DATETIME",
            "offline_events_count": "INTEGER NOT NULL DEFAULT 0",
            "snoozed_until": "DATETIME",
            "maintenance_until": "DATETIME",
            "maintenance_note": "VARCHAR(200) NOT NULL DEFAULT ''",
            "fall_detection_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "last_fall_alert_at": "DATETIME",
            "last_vision_call_at": "DATETIME",
            "ingest_token": "VARCHAR(256)",
            "auto_enhance_low_light": "BOOLEAN NOT NULL DEFAULT 1",
            "tracked_classes_json": "TEXT NOT NULL DEFAULT '[\"person\", \"car\", \"motorcycle\", \"backpack\", \"handbag\", \"suitcase\"]'",
            "package_watch_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "clock_drift_seconds": "INTEGER",
            "static_fp_memory_json": "TEXT NOT NULL DEFAULT '[]'",
            "last_person_seen_start_at": "DATETIME",
            "last_person_seen_at": "DATETIME",
            "frame_diff_enabled": "BOOLEAN NOT NULL DEFAULT 0",
            "frame_diff_threshold": "FLOAT NOT NULL DEFAULT 0.8",
            "skipped_static_frames": "INTEGER NOT NULL DEFAULT 0",
            "skipped_illumination_frames": "INTEGER NOT NULL DEFAULT 0",
            "min_ingest_interval_ms": "INTEGER NOT NULL DEFAULT 300",
            "dropped_rate_limit_count": "INTEGER NOT NULL DEFAULT 0",
            "tamper_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "tamper_baseline_sharpness": "FLOAT",
            "tamper_reference_path": "VARCHAR(512)",
            "last_tamper_alert_at": "DATETIME",
            "group_name": "VARCHAR(64) NOT NULL DEFAULT ''",
            "sort_order": "INTEGER NOT NULL DEFAULT 0",
            "alert_override_note": "VARCHAR(200) NOT NULL DEFAULT ''",
            "camera_schedule_json": "TEXT NOT NULL DEFAULT '[]'",
            "package_state": "VARCHAR(24) NOT NULL DEFAULT 'none'",
            "package_since_at": "DATETIME",
            "connection_mode": "VARCHAR(24) NOT NULL DEFAULT 'ftp'",
            "last_ingest_status": "VARCHAR(32) NOT NULL DEFAULT 'never'",
            "last_ingest_detail": "VARCHAR(256) NOT NULL DEFAULT ''",
            "last_file_name": "VARCHAR(180) NOT NULL DEFAULT ''",
            "last_connection_test_at": "DATETIME",
            "ignored_non_image_count": "INTEGER NOT NULL DEFAULT 0",
            "rejected_corrupt_count": "INTEGER NOT NULL DEFAULT 0",
            "rejected_bad_token_count": "INTEGER NOT NULL DEFAULT 0",
        },
        "face_embeddings": {
            "quality_score": "FLOAT",
            "quality_warnings_json": "TEXT NOT NULL DEFAULT '[]'",
            "lighting_condition": "VARCHAR(16) NOT NULL DEFAULT 'normal'",
        },
        "events": {
            "matched_faces_json": "TEXT NOT NULL DEFAULT '[]'",
            "acknowledged": "BOOLEAN NOT NULL DEFAULT 0",
            "acknowledged_at": "DATETIME",
            "acknowledged_by": "VARCHAR(64)",
            "ai_description": "TEXT NOT NULL DEFAULT ''",
            "risk_hint": "VARCHAR(16)",
            "fall_detected": "BOOLEAN NOT NULL DEFAULT 0",
            "fall_confidence": "FLOAT",
            "fall_reason_vi": "TEXT",
            "vision_provider": "VARCHAR(32)",
            "vision_model": "VARCHAR(120)",
            "vision_latency_ms": "INTEGER",
            "is_starred": "BOOLEAN NOT NULL DEFAULT 0",
            "is_false_positive": "BOOLEAN NOT NULL DEFAULT 0",
            "suspicious_flags_json": "TEXT NOT NULL DEFAULT '[]'",
            "burst_group_id": "VARCHAR(64)",
            "burst_frames_json": "TEXT NOT NULL DEFAULT '[]'",
            "enhanced_applied": "BOOLEAN NOT NULL DEFAULT 0",
            "detected_classes_json": "TEXT NOT NULL DEFAULT '[]'",
            "vehicle_crop_path": "VARCHAR(512)",
            "vehicle_info_vi": "TEXT",
            "plate_hint": "VARCHAR(64)",
            "loitering_detected": "BOOLEAN NOT NULL DEFAULT 0",
            "package_detected": "BOOLEAN NOT NULL DEFAULT 0",
            "crossed_in": "INTEGER NOT NULL DEFAULT 0",
            "crossed_out": "INTEGER NOT NULL DEFAULT 0",
            "incident_id": "VARCHAR(64)",
            "escalated_at": "DATETIME",
            "suggested_ignore_zone_json": "TEXT",
            "risk_score": "INTEGER",
            "behavior_tag": "VARCHAR(48)",
            "scene_reasoning_vi": "TEXT",
            "pose_fall_score": "FLOAT",
            "pose_label": "VARCHAR(32)",
            "reid_match_score": "FLOAT",
            "reid_matched_camera": "VARCHAR(120)",
            "suggested_face_id": "INTEGER",
            "suggested_face_name": "VARCHAR(120)",
            "suggested_face_score": "FLOAT",
            "spoof_risk_score": "FLOAT",
            "transient_single_frame": "BOOLEAN NOT NULL DEFAULT 0",
            "llm_gate_decision": "VARCHAR(48)",
            "thumbnail_path": "VARCHAR(512)",
            "deleted_at": "DATETIME",
        },
    }

    with mig_engine.begin() as conn:
        for table_name, columns in migrations.items():
            rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            if not rows:
                continue
            existing_cols = {row[1] for row in rows}
            for col_name, col_def in columns.items():
                if col_name not in existing_cols:
                    logger.info("Migrating SQLite table %s: adding column %s", table_name, col_name)
                    conn.execute(
                        text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                    )


def _apply_postgres_migrations(mig_engine: Engine) -> None:
    """Apply idempotent, advisory-locked PostgreSQL schema, partial/GIN/pg_trgm indexes & least-privilege locks."""
    pg_steps = [
        (
            "006_phase6_columns",
            "Ensure Phase 6 operational columns exist on existing PostgreSQL tables",
            [
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS maintenance_until TIMESTAMPTZ",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS maintenance_note VARCHAR(200) NOT NULL DEFAULT ''",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS offline_events_count INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS maintenance_until TIMESTAMPTZ",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS maintenance_note VARCHAR(200) NOT NULL DEFAULT ''",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS thumbnail_path VARCHAR(512)",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ",
            ],
        ),
        (
            "006_phase6_indexes",
            "Create composite, partial, and JSONB GIN performance indexes",
            [
                "CREATE INDEX IF NOT EXISTS ix_events_cam_created_desc ON events (camera_id, created_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_events_lvl_created_desc ON events (alert_level, created_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_events_state_created_desc ON events (acknowledged, is_starred, deleted_at, created_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_events_unack_hot ON events (created_at DESC) WHERE acknowledged = false AND deleted_at IS NULL",
                "CREATE INDEX IF NOT EXISTS ix_events_fall_hot ON events (created_at DESC) WHERE fall_detected = true AND deleted_at IS NULL",
                "CREATE INDEX IF NOT EXISTS ix_events_starred_hot ON events (created_at DESC) WHERE is_starred = true",
                "CREATE INDEX IF NOT EXISTS ix_events_valid_hot ON events (camera_id, created_at DESC) WHERE is_false_positive = false AND deleted_at IS NULL",
                "CREATE INDEX IF NOT EXISTS ix_events_flags_gin ON events USING GIN (suspicious_flags_json)",
                "CREATE INDEX IF NOT EXISTS ix_events_dets_gin ON events USING GIN (detections_json)",
                "CREATE INDEX IF NOT EXISTS ix_audit_created_action_desc ON audit_logs (created_at DESC, action)",
                "CREATE INDEX IF NOT EXISTS ix_user_sessions_hot ON user_sessions (user_id, revoked_at, expires_at)",
            ],
        ),
        (
            "006_phase6_trgm",
            "Enable pg_trgm full-text search index on events.ai_description when permitted",
            [
                """
                DO $$
                BEGIN
                    CREATE EXTENSION IF NOT EXISTS pg_trgm;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'pg_trgm extension requires superuser; skipping CREATE EXTENSION.';
                END $$;
                """,
                """
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
                        CREATE INDEX IF NOT EXISTS ix_events_ai_desc_trgm
                            ON events USING GIN (ai_description gin_trgm_ops);
                    END IF;
                EXCEPTION WHEN OTHERS THEN
                    RAISE NOTICE 'Skipping ix_events_ai_desc_trgm: %', SQLERRM;
                END $$;
                """,
            ],
        ),
        (
            "006_least_privilege_audit",
            "Enforce append-only audit_logs privileges for runtime role homeguard_app",
            [
                """
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'homeguard_app') THEN
                        REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit_logs FROM homeguard_app;
                        GRANT SELECT, INSERT ON TABLE audit_logs TO homeguard_app;
                        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
                            users, user_sessions, ip_lockouts, api_tokens, system_state,
                            cameras, events, known_faces, face_embeddings, house_mode_schedules
                            TO homeguard_app;
                        GRANT SELECT ON TABLE schema_migrations TO homeguard_app;
                        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO homeguard_app;
                    END IF;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'Role grant update requires migrator/owner privileges; skipped.';
                END $$;
                """,
            ],
        ),
        (
            "007_phase7_wave2_columns",
            "Add Wave 2 camera intelligence, CPU optimization, tripwire, and package state columns",
            [
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS frame_diff_enabled BOOLEAN NOT NULL DEFAULT false",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS frame_diff_threshold DOUBLE PRECISION NOT NULL DEFAULT 0.8",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS skipped_static_frames BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS min_ingest_interval_ms INTEGER NOT NULL DEFAULT 300",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS dropped_rate_limit_count BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS tamper_enabled BOOLEAN NOT NULL DEFAULT true",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS tamper_baseline_sharpness DOUBLE PRECISION",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS tamper_reference_path VARCHAR(512)",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS last_tamper_alert_at TIMESTAMPTZ",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS group_name VARCHAR(64) NOT NULL DEFAULT ''",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS sort_order INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS alert_override_note VARCHAR(200) NOT NULL DEFAULT ''",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS camera_schedule_json JSONB NOT NULL DEFAULT '[]'::jsonb",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS package_state VARCHAR(24) NOT NULL DEFAULT 'none'",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS package_since_at TIMESTAMPTZ",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS crossed_in INTEGER NOT NULL DEFAULT 0",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS crossed_out INTEGER NOT NULL DEFAULT 0",
                "CREATE INDEX IF NOT EXISTS ix_cameras_sort_group ON cameras (sort_order, group_name, created_at)",
            ],
        ),
        (
            "008_phase7_wave3",
            "Add Wave 3 surveillance mode profiles, exit delay, auto-revert, panic, incidents, and member_presences",
            [
                """
                CREATE TABLE IF NOT EXISTS member_presences (
                    id SERIAL PRIMARY KEY,
                    member_key VARCHAR(64) NOT NULL UNIQUE,
                    display_name VARCHAR(120) NOT NULL,
                    is_home BOOLEAN NOT NULL DEFAULT true,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """,
                "CREATE INDEX IF NOT EXISTS ix_member_presences_key ON member_presences (member_key)",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS mode_profiles_json JSONB NOT NULL DEFAULT '{}'::jsonb",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS pending_house_mode VARCHAR(20)",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS pending_mode_at TIMESTAMPTZ",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS pending_mode_by VARCHAR(64)",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS revert_to_mode VARCHAR(20)",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS revert_at TIMESTAMPTZ",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS last_panic_at TIMESTAMPTZ",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS panic_active_until TIMESTAMPTZ",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS presence_auto_switch BOOLEAN NOT NULL DEFAULT true",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS night_watch_enabled BOOLEAN NOT NULL DEFAULT false",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS night_watch_time VARCHAR(8) NOT NULL DEFAULT '23:00'",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS last_night_watch_date VARCHAR(16)",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS last_vacation_morning_date VARCHAR(16)",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS incident_id VARCHAR(64)",
                "CREATE INDEX IF NOT EXISTS ix_events_incident_id ON events (incident_id, created_at DESC)",
                """
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'homeguard_app') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE member_presences TO homeguard_app;
                        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO homeguard_app;
                    END IF;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'Role grant update requires owner privileges; skipped.';
                END $$;
                """,
            ],
        ),
        (
            "009_phase7_camera_compat",
            "Add universal camera compatibility and ingest diagnostic telemetry columns",
            [
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS connection_mode VARCHAR(24) NOT NULL DEFAULT 'ftp'",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS last_ingest_status VARCHAR(32) NOT NULL DEFAULT 'never'",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS last_ingest_detail VARCHAR(256) NOT NULL DEFAULT ''",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS last_file_name VARCHAR(180) NOT NULL DEFAULT ''",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS last_connection_test_at TIMESTAMPTZ",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS ignored_non_image_count BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS rejected_corrupt_count BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS rejected_bad_token_count BIGINT NOT NULL DEFAULT 0",
            ],
        ),
        (
            "010_phase8_smart_ai_brain",
            "Add Phase 8 Smart AI Brain columns on events (risk_score, behavior_tag, pose, reid, active face)",
            [
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS risk_score INTEGER",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS behavior_tag VARCHAR(48)",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS scene_reasoning_vi TEXT",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS pose_fall_score DOUBLE PRECISION",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS reid_match_score DOUBLE PRECISION",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS reid_matched_camera VARCHAR(120)",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS suggested_face_id INTEGER",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS suggested_face_name VARCHAR(120)",
                "CREATE INDEX IF NOT EXISTS ix_events_risk_hot ON events (risk_score DESC, created_at DESC) WHERE risk_score >= 70 AND deleted_at IS NULL",
            ],
        ),
        (
            "011_phase8_vision_cascade",
            "Vision-First AI Brain & Smart LLM Cascade telemetry, lighting, tracker, spoof & gate columns",
            [
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS llm_skipped_by_offline_ai BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS llm_skipped_by_dedup BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS llm_called_ambiguous BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS llm_called_manual BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE cameras ADD COLUMN IF NOT EXISTS skipped_illumination_frames BIGINT NOT NULL DEFAULT 0",
                "ALTER TABLE face_embeddings ADD COLUMN IF NOT EXISTS lighting_condition VARCHAR(16) NOT NULL DEFAULT 'normal'",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS pose_label VARCHAR(32)",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS suggested_face_score DOUBLE PRECISION",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS spoof_risk_score DOUBLE PRECISION",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS transient_single_frame BOOLEAN NOT NULL DEFAULT false",
                "ALTER TABLE events ADD COLUMN IF NOT EXISTS llm_gate_decision VARCHAR(48)",
            ],
        ),
        (
            "012_web_notifications_push",
            "Add unified notifications & Web Push (VAPID) tables and system_state VAPID columns",
            [
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS vapid_public_key VARCHAR(256) NOT NULL DEFAULT ''",
                "ALTER TABLE system_state ADD COLUMN IF NOT EXISTS vapid_private_key_enc TEXT NOT NULL DEFAULT ''",
                """
                CREATE TABLE IF NOT EXISTS notifications (
                    id BIGSERIAL PRIMARY KEY,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    category VARCHAR(24) NOT NULL,
                    severity VARCHAR(16) NOT NULL DEFAULT 'info',
                    title VARCHAR(200) NOT NULL,
                    body TEXT NOT NULL DEFAULT '',
                    camera_id VARCHAR(64),
                    event_id BIGINT,
                    incident_id VARCHAR(64),
                    thumbnail_url VARCHAR(512),
                    deep_link VARCHAR(256) NOT NULL DEFAULT '/?open=notifications',
                    action_payload_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                    actions_taken_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    is_read BOOLEAN NOT NULL DEFAULT false,
                    read_at TIMESTAMPTZ,
                    expires_at TIMESTAMPTZ
                )
                """,
                """
                CREATE TABLE IF NOT EXISTS push_subscriptions (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    endpoint TEXT NOT NULL UNIQUE,
                    p256dh VARCHAR(256) NOT NULL,
                    auth VARCHAR(128) NOT NULL,
                    device_label VARCHAR(120) NOT NULL DEFAULT '',
                    platform VARCHAR(24) NOT NULL DEFAULT 'desktop',
                    prefs_json JSONB NOT NULL DEFAULT '{"red": true, "fall": true, "yellow": true, "tamper_offline": true, "night_watch": true, "digest": true, "sos": true, "sound_enabled": false}'::jsonb,
                    is_active BOOLEAN NOT NULL DEFAULT true,
                    fail_count INTEGER NOT NULL DEFAULT 0,
                    last_success_at TIMESTAMPTZ,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """,
                "CREATE INDEX IF NOT EXISTS ix_notifications_unread_created ON notifications (is_read, created_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_notifications_cat_created ON notifications (category, created_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_notifications_created_desc ON notifications (created_at DESC)",
                "CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user ON push_subscriptions (user_id, is_active)",
                """
                DO $$
                BEGIN
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'homeguard_app') THEN
                        GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE notifications, push_subscriptions TO homeguard_app;
                        GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO homeguard_app;
                    END IF;
                EXCEPTION WHEN insufficient_privilege THEN
                    RAISE NOTICE 'Role grant update requires owner privileges; skipped.';
                END $$;
                """,
            ],
        ),
    ]

    with mig_engine.connect() as conn:
        conn.execute(text(f"SELECT pg_advisory_lock({_MIGRATION_ADVISORY_LOCK_ID})"))
        conn.commit()
        try:
            for version, desc, stmts in pg_steps:
                checksum = hashlib.sha256("\n".join(stmts).encode("utf-8")).hexdigest()[:16]
                existing = conn.execute(
                    text("SELECT checksum FROM schema_migrations WHERE version = :v"),
                    {"v": version},
                ).fetchone()
                if existing is not None:
                    continue
                for stmt in stmts:
                    conn.execute(text(stmt))
                conn.execute(
                    text(
                        "INSERT INTO schema_migrations (version, description, checksum, applied_at) "
                        "VALUES (:v, :d, :c, :t) ON CONFLICT (version) DO NOTHING"
                    ),
                    {
                        "v": version,
                        "d": desc,
                        "c": checksum,
                        "t": datetime.now(timezone.utc),
                    },
                )
                conn.commit()
                logger.info("Applied PostgreSQL migration %s: %s", version, desc)
        finally:
            conn.execute(text(f"SELECT pg_advisory_unlock({_MIGRATION_ADVISORY_LOCK_ID})"))
            conn.commit()


def _create_sqlite_indexes(mig_engine: Engine) -> None:
    stmts = [
        "CREATE INDEX IF NOT EXISTS ix_events_cam_created_desc ON events (camera_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_events_lvl_created_desc ON events (alert_level, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_events_unack_hot ON events (created_at DESC) WHERE acknowledged = 0 AND deleted_at IS NULL",
        "CREATE INDEX IF NOT EXISTS ix_events_fall_hot ON events (created_at DESC) WHERE fall_detected = 1 AND deleted_at IS NULL",
        "CREATE INDEX IF NOT EXISTS ix_events_starred_hot ON events (created_at DESC) WHERE is_starred = 1",
        "CREATE INDEX IF NOT EXISTS ix_events_incident_id ON events (incident_id, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_notifications_unread_created ON notifications (is_read, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_notifications_cat_created ON notifications (category, created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_notifications_created_desc ON notifications (created_at DESC)",
        "CREATE INDEX IF NOT EXISTS ix_push_subscriptions_user ON push_subscriptions (user_id, is_active)",
    ]
    with mig_engine.begin() as conn:
        for stmt in stmts:
            conn.execute(text(stmt))


def init_db() -> None:
    """Create tables, run advisory-locked versioned migrations, backfill tokens & hash chain."""
    from app import models  # noqa: F401
    from app.services.auth_service import compute_audit_hash, hash_password

    mig_url = settings.effective_migration_url
    mig_engine = (
        engine
        if mig_url == settings.effective_database_url
        else build_engine(mig_url)
    )

    try:
        try:
            Base.metadata.create_all(bind=mig_engine)
        except Exception as exc:
            if settings.is_postgres and not settings.migration_database_url.strip():
                logger.warning(
                    "create_all skipped/partial under runtime role (set MIGRATION_DATABASE_URL to homeguard_migrator for DDL): %s",
                    exc,
                )
            else:
                raise

        if mig_url.startswith("sqlite"):
            _migrate_sqlite_columns(mig_engine)
            _create_sqlite_indexes(mig_engine)
            with mig_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT OR IGNORE INTO schema_migrations (version, description, checksum, applied_at) "
                        "VALUES (:v, :d, :c, :t)"
                    ),
                    {
                        "v": "012_sqlite_web_notifications_push",
                        "d": "SQLite Web Notification Center & Web Push VAPID tables",
                        "c": "sqlite-webpush-012",
                        "t": datetime.now(timezone.utc).isoformat(),
                    },
                )
        else:
            _apply_postgres_migrations(mig_engine)
    finally:
        if mig_engine is not engine:
            mig_engine.dispose()

    with db_session() as db:
        state = db.query(models.SystemState).filter(models.SystemState.id == 1).first()
        if state is None:
            db.add(
                models.SystemState(
                    id=1,
                    house_mode=settings.default_house_mode,
                    face_match_threshold=settings.face_match_threshold,
                    schedule_notify_telegram=settings.schedule_notify_telegram,
                    vision_provider=settings.vision_llm_provider,
                    vision_model=settings.vision_llm_model,
                    vision_enable_on_yellow=settings.vision_enable_on_yellow,
                    daily_digest_enabled=settings.daily_digest_enabled,
                    daily_digest_time=settings.daily_digest_time,
                    yolo_model_variant=settings.yolo_model_variant,
                    face_ambiguity_margin=settings.face_ambiguity_margin,
                    anti_spoof_enabled=settings.anti_spoof_enabled,
                    vehicle_plate_hint_enabled=settings.vehicle_plate_hint_enabled,
                    session_idle_timeout_minutes=settings.session_idle_timeout_minutes,
                    escalation_delay_minutes=settings.escalation_delay_minutes,
                    loitering_threshold_seconds=settings.loitering_threshold_seconds,
                    updated_by="system",
                )
            )

        cameras_without_token = (
            db.query(models.Camera)
            .filter(
                (models.Camera.ingest_token.is_(None)) | (models.Camera.ingest_token == "")
            )
            .all()
        )
        for cam in cameras_without_token:
            cam.ingest_token = secrets.token_urlsafe(24)
            db.add(cam)

        # Backfill hash chain only when empty (skip if homeguard_app has append-only lock and chain is intact)
        unchained = (
            db.query(models.AuditLog)
            .filter(models.AuditLog.entry_hash == "")
            .order_by(models.AuditLog.id.asc())
            .all()
        )
        if unchained:
            try:
                all_logs = db.query(models.AuditLog).order_by(models.AuditLog.id.asc()).all()
                prev_h = "GENESIS"
                for log in all_logs:
                    if not log.entry_hash:
                        log.prev_hash = prev_h
                        log.entry_hash = compute_audit_hash(prev_h, log)
                        db.add(log)
                    prev_h = log.entry_hash
            except Exception as exc:
                logger.info("Audit backfill skipped (append-only role active): %s", exc)
                db.rollback()

        if settings.admin_password.strip():
            user_count = db.query(models.User).count()
            if user_count == 0:
                db.add(
                    models.User(
                        username="admin",
                        password_hash=hash_password(settings.admin_password.strip()),
                        role="admin",
                        is_active=True,
                    )
                )
                logger.info("Bootstrapped initial 'admin' user from ADMIN_PASSWORD.")

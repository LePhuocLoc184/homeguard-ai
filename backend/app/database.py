"""SQLite database engine, session management, and safe Phase 2-5 migration."""

import logging
import secrets
from contextlib import contextmanager
from typing import Dict, Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()

connect_args = {}
if settings.database_url.startswith("sqlite"):
    connect_args["check_same_thread"] = False

engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    pool_pre_ping=True,
)


if settings.database_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    """Base class for SQLAlchemy ORM models."""


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def db_session() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _migrate_sqlite_columns() -> None:
    """Safely add Phase 2-5 columns to existing SQLite tables without data loss."""
    if not settings.database_url.startswith("sqlite"):
        return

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
        },
        "cameras": {
            "roi_polygons_json": "TEXT NOT NULL DEFAULT '[]'",
            "heartbeat_enabled": "BOOLEAN NOT NULL DEFAULT 1",
            "offline_timeout_minutes": "INTEGER NOT NULL DEFAULT 15",
            "last_seen_at": "DATETIME",
            "is_offline": "BOOLEAN NOT NULL DEFAULT 0",
            "offline_alerted_at": "DATETIME",
            "snoozed_until": "DATETIME",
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
        },
        "face_embeddings": {
            "quality_score": "FLOAT",
            "quality_warnings_json": "TEXT NOT NULL DEFAULT '[]'",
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
            "escalated_at": "DATETIME",
            "suggested_ignore_zone_json": "TEXT",
        },
    }

    with engine.begin() as conn:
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


def init_db() -> None:
    """Create tables, run safe migrations, backfill tokens & audit hash chain, bootstrap state."""
    from app import models  # noqa: F401
    from app.services.auth_service import compute_audit_hash, hash_password

    Base.metadata.create_all(bind=engine)
    _migrate_sqlite_columns()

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

        # Backfill ingest_token for existing cameras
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

        # Backfill hash chain on pre-Phase-5 audit_logs rows that lack entry_hash
        unchained = (
            db.query(models.AuditLog)
            .filter(models.AuditLog.entry_hash == "")
            .order_by(models.AuditLog.id.asc())
            .all()
        )
        if unchained:
            all_logs = db.query(models.AuditLog).order_by(models.AuditLog.id.asc()).all()
            prev_h = "GENESIS"
            for log in all_logs:
                if not log.entry_hash:
                    log.prev_hash = prev_h
                    log.entry_hash = compute_audit_hash(prev_h, log)
                    db.add(log)
                prev_h = log.entry_hash

        # Optional ADMIN_PASSWORD bootstrap when users table is empty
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

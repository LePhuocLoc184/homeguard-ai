"""SQLAlchemy ORM models for HomeGuard AI (Phase 1-6: Dual PostgreSQL & SQLite)."""

import json
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class UtcDateTime(TypeDecorator):
    """Guarantees timezone-aware UTC datetimes on both PostgreSQL TIMESTAMPTZ and SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(DateTime(timezone=True))

    def process_bind_param(self, value: Any, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value

    def process_result_value(self, value: Any, dialect):
        if value is None:
            return None
        if isinstance(value, str):
            value = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if isinstance(value, datetime) and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class JsonbText(TypeDecorator):
    """Stores structured JSONB on PostgreSQL (GIN-indexable) and Text on SQLite."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.JSONB(astext_type=Text()))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            if isinstance(value, str):
                try:
                    return json.loads(value)
                except (ValueError, TypeError):
                    return value
            return value
        if isinstance(value, (list, dict)):
            return json.dumps(value)
        return str(value)

    def process_result_value(self, value: Any, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql" and not isinstance(value, str):
            return json.dumps(value)
        return value


class FloatArrayText(TypeDecorator):
    """Stores DOUBLE PRECISION[] on PostgreSQL and JSON Text on SQLite for SFace embeddings."""

    impl = Text
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            return dialect.type_descriptor(postgresql.ARRAY(Float(precision=53)))
        return dialect.type_descriptor(Text())

    def process_bind_param(self, value: Any, dialect):
        if value is None:
            return None
        if dialect.name == "postgresql":
            if isinstance(value, str):
                parsed = json.loads(value)
                return [float(x) for x in parsed]
            return [float(x) for x in value]
        if isinstance(value, str):
            return value
        return json.dumps([float(x) for x in value])

    def process_result_value(self, value: Any, dialect):
        if value is None:
            return "[]"
        if dialect.name == "postgresql" and not isinstance(value, str):
            return json.dumps([float(x) for x in value])
        return value


class SchemaMigration(Base):
    """Versioned schema migration tracker (Phase 6)."""

    __tablename__ = "schema_migrations"

    version: Mapped[str] = mapped_column(String(32), primary_key=True)
    description: Mapped[str] = mapped_column(String(256), nullable=False)
    checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    applied_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )


class User(Base):
    """Dashboard user account with scrypt password hash, role, and optional TOTP 2FA."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    totp_secret_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    recovery_codes_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )


class UserSession(Base):
    """Server-tracked login session (stores SHA-256 hash of session token, never raw token)."""

    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_active", "user_id", "revoked_at", "expires_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    user_agent: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    device_label: Mapped[str] = mapped_column(String(128), nullable=False, default="Web Browser")
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime(), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    sudo_until: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )


class IpLockout(Base):
    """Persistent progressive brute-force lockout record (web login & FTP)."""

    __tablename__ = "ip_lockouts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False, default="web", index=True)
    username_key: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    last_failed_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )


class ApiToken(Base):
    """Scoped automation token (stores SHA-256 hash only) for webhooks/Shortcuts."""

    __tablename__ = "api_tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    token_prefix: Mapped[str] = mapped_column(String(16), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    scopes_json: Mapped[str] = mapped_column(JsonbText, nullable=False, default='["mode:write"]')
    created_by: Mapped[str] = mapped_column(String(64), nullable=False, default="admin")
    expires_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    last_used_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )


class AuditLog(Base):
    """Tamper-evident append-only hash-chained security & administrative audit trail."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_created_action", "created_at", "action"),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False, index=True
    )
    username: Mapped[str] = mapped_column(String(64), nullable=False, default="anonymous")
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    success: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    entry_hash: Mapped[str] = mapped_column(String(64), nullable=False, default="")


class SystemState(Base):
    """Singleton row storing global house mode, maintenance mode, AI settings, quota, and escalation."""

    __tablename__ = "system_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    house_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="away")
    face_match_threshold: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.363
    )
    schedule_notify_telegram: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )

    # Vision LLM overrides & daily quota tracking
    vision_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    vision_model: Mapped[str] = mapped_column(String(120), nullable=False, default="gemini-2.5-flash")
    vision_enable_on_yellow: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    vision_daily_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    vision_daily_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_skipped_by_offline_ai: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=False, default=0
    )
    llm_skipped_by_dedup: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=False, default=0
    )
    llm_called_ambiguous: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=False, default=0
    )
    llm_called_manual: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=False, default=0
    )

    # Daily Digest
    daily_digest_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    daily_digest_time: Mapped[str] = mapped_column(String(8), nullable=False, default="21:00")
    last_digest_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Pro AI, Security, Escalation & Maintenance Mode
    yolo_model_variant: Mapped[str] = mapped_column(String(32), nullable=False, default="yolo11n")
    face_ambiguity_margin: Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    anti_spoof_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    vehicle_plate_hint_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    session_idle_timeout_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    escalation_delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    loitering_threshold_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    webhook_escalation_url_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    vision_api_key_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")
    low_disk_alerted_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Phase 6: Whole-house Maintenance Mode
    maintenance_until: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    maintenance_note: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    # Phase 7 Wave 3: Mode Profiles, Exit Delay, Auto-Revert, Panic SOS, Presence & Night-Watch
    mode_profiles_json: Mapped[str] = mapped_column(JsonbText, default="{}", nullable=False)
    pending_house_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    pending_mode_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    pending_mode_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    revert_to_mode: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    revert_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)
    last_panic_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    panic_active_until: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    presence_auto_switch: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    night_watch_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    night_watch_time: Mapped[str] = mapped_column(
        String(8), nullable=False, default="23:00"
    )
    last_night_watch_date: Mapped[Optional[str]] = mapped_column(
        String(16), nullable=True
    )
    last_vacation_morning_date: Mapped[Optional[str]] = mapped_column(
        String(16), nullable=True
    )
    vapid_public_key: Mapped[str] = mapped_column(
        String(256), nullable=False, default=""
    )
    vapid_private_key_enc: Mapped[str] = mapped_column(
        Text, nullable=False, default=""
    )

    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")


class Camera(Base):
    """Registered camera configuration, Zone Studio rules, AI toggles, and credentials."""

    __tablename__ = "cameras"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    ftp_username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    ftp_password: Mapped[str] = mapped_column(String(256), nullable=False)
    ingest_token: Mapped[Optional[str]] = mapped_column(String(256), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.45, nullable=False)
    cooldown_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)

    # Zone Studio polygons
    roi_polygons_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)

    # Health Check, Snooze & Maintenance Mode
    heartbeat_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    offline_timeout_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    is_offline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    offline_alerted_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    offline_events_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    snoozed_until: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    maintenance_until: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    maintenance_note: Mapped[str] = mapped_column(String(200), nullable=False, default="")

    # Fall Detection & Vision LLM cooldown
    fall_detection_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_fall_alert_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    last_vision_call_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )

    # Low-light enhancer, Multi-class tracking, Package Watch, Loitering & Diagnostics
    auto_enhance_low_light: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    tracked_classes_json: Mapped[str] = mapped_column(
        JsonbText,
        default='["person", "car", "motorcycle", "backpack", "handbag", "suitcase"]',
        nullable=False,
    )
    package_watch_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    clock_drift_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    static_fp_memory_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    last_person_seen_start_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    last_person_seen_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )

    # Wave 2: CPU Frame-Diff Skip, Storm Protection, Tamper Detection, Grouping, Schedule & Stateful Package
    frame_diff_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    frame_diff_threshold: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    skipped_static_frames: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False
    )
    skipped_illumination_frames: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False
    )
    min_ingest_interval_ms: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    dropped_rate_limit_count: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False
    )
    tamper_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    tamper_baseline_sharpness: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tamper_reference_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    last_tamper_alert_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    group_name: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    alert_override_note: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    camera_schedule_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    package_state: Mapped[str] = mapped_column(String(24), default="none", nullable=False)
    package_since_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )

    # Universal Camera Compatibility & Connection Diagnostics
    connection_mode: Mapped[str] = mapped_column(String(24), default="ftp", nullable=False)
    last_ingest_status: Mapped[str] = mapped_column(String(32), default="never", nullable=False)
    last_ingest_detail: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    last_file_name: Mapped[str] = mapped_column(String(180), default="", nullable=False)
    last_connection_test_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    ignored_non_image_count: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False
    )
    rejected_corrupt_count: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False
    )
    rejected_bad_token_count: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), default=0, nullable=False
    )

    last_alert_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    last_snapshot_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    last_snapshot_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )

    events: Mapped[List["Event"]] = relationship(
        "Event", back_populates="camera", cascade="all, delete-orphan"
    )


class Event(Base):
    """Processed AI detection event from a camera snapshot (supports soft-delete & thumbnail)."""

    __tablename__ = "events"
    __table_args__ = (
        Index("ix_events_camera_created", "camera_id", "created_at"),
        Index("ix_events_level_created", "alert_level", "created_at"),
        Index(
            "ix_events_state_created",
            "acknowledged",
            "is_starred",
            "deleted_at",
            "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    camera_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False, index=True
    )
    house_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    alert_level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    person_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detections_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    matched_faces_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    raw_image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    annotated_image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    thumbnail_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    telegram_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Vision LLM (F10 + F11)
    ai_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    risk_hint: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    fall_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fall_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fall_reason_vi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    vision_provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    vision_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    vision_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Starred, False Positive, Suspicious Flags & Burst Grouping
    is_starred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_false_positive: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    suspicious_flags_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    burst_group_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    burst_frames_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)

    # Enhancer, Multi-class, Vehicle/Plate Hint, Loitering, Package Watch, Escalation
    enhanced_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    detected_classes_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    vehicle_crop_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    vehicle_info_vi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    plate_hint: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    loitering_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    package_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    crossed_in: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    crossed_out: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    incident_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    escalated_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True
    )
    suggested_ignore_zone_json: Mapped[Optional[str]] = mapped_column(
        JsonbText, nullable=True
    )
    # Phase 8: Smart AI Brain (Risk Score, Behavior Tag, Pose Fall, Cross-Cam Re-ID, Active Face Hint)
    risk_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    behavior_tag: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    scene_reasoning_vi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    pose_fall_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pose_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    reid_match_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    reid_matched_camera: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    suggested_face_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    suggested_face_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    suggested_face_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    spoof_risk_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    transient_single_frame: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    llm_gate_decision: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)

    deleted_at: Mapped[Optional[datetime]] = mapped_column(
        UtcDateTime(), nullable=True, index=True
    )

    source: Mapped[str] = mapped_column(String(20), default="http", nullable=False)
    notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    camera: Mapped["Camera"] = relationship("Camera", back_populates="events")


class KnownFace(Base):
    """Household or trusted person profile with allowed schedule (F08/F09/F22)."""

    __tablename__ = "known_faces"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    trust_level: Mapped[str] = mapped_column(String(16), nullable=False, default="GREEN")
    always_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    allowed_days_json: Mapped[str] = mapped_column(
        JsonbText, default="[0, 1, 2, 3, 4, 5, 6]", nullable=False
    )
    allowed_start: Mapped[str] = mapped_column(String(8), default="00:00", nullable=False)
    allowed_end: Mapped[str] = mapped_column(String(8), default="23:59", nullable=False)
    notify_on_green: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )

    embeddings: Mapped[List["FaceEmbedding"]] = relationship(
        "FaceEmbedding", back_populates="face", cascade="all, delete-orphan"
    )


class FaceEmbedding(Base):
    """128-D SFace embedding vector linked to a KnownFace, with quality score."""

    __tablename__ = "face_embeddings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    face_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("known_faces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    embedding_json: Mapped[str] = mapped_column(FloatArrayText, nullable=False)
    sample_image_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    quality_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    quality_warnings_json: Mapped[str] = mapped_column(
        JsonbText, default="[]", nullable=False
    )
    lighting_condition: Mapped[str] = mapped_column(
        String(16), default="normal", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )

    face: Mapped["KnownFace"] = relationship("KnownFace", back_populates="embeddings")


class HouseModeSchedule(Base):
    """Automatic house-mode schedule rule (F14)."""

    __tablename__ = "house_mode_schedules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    trigger_time: Mapped[str] = mapped_column(String(8), nullable=False)  # HH:MM
    days_of_week_json: Mapped[str] = mapped_column(
        JsonbText, default="[0, 1, 2, 3, 4, 5, 6]", nullable=False
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_triggered_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class MemberPresence(Base):
    """Household member home/away presence updated via webhook for multi-member automation."""

    __tablename__ = "member_presences"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    member_key: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_home: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )


class Notification(Base):
    """Unified Web Notification Center item (replaces Telegram alerts, digests, Night-Watch, SOS)."""

    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"),
        primary_key=True,
        autoincrement=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(16), nullable=False, default="info")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    camera_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    event_id: Mapped[Optional[int]] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), nullable=True, index=True
    )
    incident_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    thumbnail_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    deep_link: Mapped[str] = mapped_column(
        String(256), nullable=False, default="/?open=notifications"
    )
    action_payload_json: Mapped[str] = mapped_column(JsonbText, default="[]", nullable=False)
    actions_taken_json: Mapped[str] = mapped_column(JsonbText, default="{}", nullable=False)
    is_read: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    read_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)


class PushSubscription(Base):
    """W3C Web Push (VAPID) subscription for iPhone PWA and Desktop browsers."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    endpoint: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    p256dh: Mapped[str] = mapped_column(String(256), nullable=False)
    auth: Mapped[str] = mapped_column(String(128), nullable=False)
    device_label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    platform: Mapped[str] = mapped_column(String(24), nullable=False, default="desktop")
    prefs_json: Mapped[str] = mapped_column(
        JsonbText,
        default='{"red": true, "fall": true, "yellow": true, "tamper_offline": true, "night_watch": true, "digest": true, "sos": true, "sound_enabled": false}',
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    fail_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_success_at: Mapped[Optional[datetime]] = mapped_column(UtcDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime(), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UtcDateTime(), default=utcnow, onupdate=utcnow, nullable=False
    )

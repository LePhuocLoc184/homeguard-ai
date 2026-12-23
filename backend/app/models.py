"""SQLAlchemy ORM models for HomeGuard AI (Phase 1-4)."""

from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class User(Base):
    """Dashboard user account with scrypt password hash and role (admin | viewer)."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="viewer")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    last_login_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class AuditLog(Base):
    """Security and administrative audit trail."""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    username: Mapped[str] = mapped_column(String(64), nullable=False, default="anonymous")
    role: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(128), nullable=False, default="")
    ip_address: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail: Mapped[str] = mapped_column(Text, nullable=False, default="")
    success: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class SystemState(Base):
    """Singleton row storing global house mode, AI settings, quota, and daily digest."""

    __tablename__ = "system_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    house_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="away")
    face_match_threshold: Mapped[float] = mapped_column(
        Float, nullable=False, default=0.363
    )
    schedule_notify_telegram: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )

    # Phase 3: Vision LLM overrides & daily quota tracking
    vision_provider: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    vision_model: Mapped[str] = mapped_column(String(120), nullable=False, default="gemini-2.5-flash")
    vision_enable_on_yellow: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    vision_daily_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    vision_daily_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Phase 4: Daily Digest
    daily_digest_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    daily_digest_time: Mapped[str] = mapped_column(String(8), nullable=False, default="21:00")
    last_digest_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )
    updated_by: Mapped[str] = mapped_column(String(64), nullable=False, default="system")


class Camera(Base):
    """Registered camera configuration, ROI, health-check, fall detection, and credentials."""

    __tablename__ = "cameras"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    ftp_username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    ftp_password: Mapped[str] = mapped_column(String(128), nullable=False)
    ingest_token: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    confidence_threshold: Mapped[float] = mapped_column(Float, default=0.45, nullable=False)
    cooldown_seconds: Mapped[int] = mapped_column(Integer, default=60, nullable=False)

    # Phase 2: ROI polygons (normalized 0.0 -> 1.0 JSON list)
    roi_polygons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    # Phase 2: F05 Health Check & F19 Snooze
    heartbeat_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    offline_timeout_minutes: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_offline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    offline_alerted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    snoozed_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Phase 3: F10 Fall Detection & F11 Vision LLM per-camera cooldown
    fall_detection_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_fall_alert_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_vision_call_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    last_alert_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_snapshot_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_snapshot_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    events: Mapped[List["Event"]] = relationship(
        "Event", back_populates="camera", cascade="all, delete-orphan"
    )


class Event(Base):
    """Processed AI detection event from a camera snapshot."""

    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camera_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False, index=True
    )
    house_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    alert_level: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    person_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detections_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    matched_faces_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    raw_image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    annotated_image_path: Mapped[str] = mapped_column(String(512), nullable=False)
    telegram_sent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    acknowledged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    acknowledged_by: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Phase 3: Vision LLM (F10 + F11)
    ai_description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    risk_hint: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    fall_detected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fall_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fall_reason_vi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    vision_provider: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    vision_model: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    vision_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Phase 4: Starred, False Positive, Suspicious Flags & Burst Grouping
    is_starred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_false_positive: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False, index=True
    )
    suspicious_flags_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    burst_group_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    burst_frames_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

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
        Text, default="[0, 1, 2, 3, 4, 5, 6]", nullable=False
    )
    allowed_start: Mapped[str] = mapped_column(String(8), default="00:00", nullable=False)
    allowed_end: Mapped[str] = mapped_column(String(8), default="23:59", nullable=False)
    notify_on_green: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    embeddings: Mapped[List["FaceEmbedding"]] = relationship(
        "FaceEmbedding", back_populates="face", cascade="all, delete-orphan"
    )


class FaceEmbedding(Base):
    """128-D SFace embedding vector linked to a KnownFace."""

    __tablename__ = "face_embeddings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    face_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("known_faces.id", ondelete="CASCADE"), nullable=False, index=True
    )
    embedding_json: Mapped[str] = mapped_column(Text, nullable=False)
    sample_image_path: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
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
        Text, default="[0, 1, 2, 3, 4, 5, 6]", nullable=False
    )
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_triggered_date: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

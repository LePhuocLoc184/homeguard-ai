"""Pydantic schemas for API request/response validation (Phase 1 + Phase 2 + Phase 3)."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HouseMode(str, Enum):
    """Supported house security modes."""

    HOME = "home"
    AWAY = "away"
    NIGHT = "night"


class AlertLevel(str, Enum):
    """Severity levels for detection events."""

    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"


class FaceTrustLevel(str, Enum):
    """Trust levels for known faces."""

    GREEN = "GREEN"
    YELLOW = "YELLOW"


class ROIPolygon(BaseModel):
    """Normalized polygon zone (0.0 -> 1.0 coordinates)."""

    name: str = Field(default="Vùng cấm", max_length=64)
    points: List[List[float]] = Field(..., min_length=3)


class ROIConfigUpdate(BaseModel):
    """Payload to replace ROI polygons for a camera."""

    polygons: List[ROIPolygon] = Field(default_factory=list)


class SystemModeUpdate(BaseModel):
    """Payload to update the current house mode."""

    house_mode: HouseMode
    updated_by: str = Field(default="dashboard", max_length=64)


class SystemSettingsUpdate(BaseModel):
    """Payload to update global Phase 2 & Phase 3 settings."""

    face_match_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    schedule_notify_telegram: Optional[bool] = None
    vision_provider: Optional[str] = Field(default=None, pattern=r"^(mock|gemini|openai_compatible)$")
    vision_model: Optional[str] = Field(default=None, min_length=1, max_length=120)
    vision_enable_on_yellow: Optional[bool] = None


class SystemStatusResponse(BaseModel):
    """Current system status including house mode, camera counts, and AI model status."""

    house_mode: HouseMode
    updated_at: datetime
    updated_by: str
    total_cameras: int
    active_cameras: int
    offline_cameras: int
    telegram_configured: bool
    ftp_enabled: bool
    ftp_port: int
    retention_days: int
    face_models_ready: bool
    face_match_threshold: float
    schedule_notify_telegram: bool
    # Phase 3 Vision LLM status (never exposes raw API key)
    vision_provider: str
    vision_model: str
    vision_api_key_configured: bool
    vision_api_key_masked: str
    vision_enable_on_yellow: bool
    vision_daily_calls: int
    vision_max_daily_calls: int


class CameraBase(BaseModel):
    """Shared camera attributes."""

    name: str = Field(..., min_length=1, max_length=120)
    location: str = Field(default="", max_length=120)
    is_active: bool = True
    confidence_threshold: float = Field(default=0.45, ge=0.1, le=0.99)
    cooldown_seconds: int = Field(default=60, ge=0, le=86400)
    heartbeat_enabled: bool = True
    offline_timeout_minutes: int = Field(default=15, ge=1, le=1440)
    fall_detection_enabled: bool = False


class CameraCreate(CameraBase):
    """Payload for creating a new camera."""

    id: Optional[str] = Field(
        default=None,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Optional slug ID; auto-generated from name if omitted.",
    )
    ftp_username: Optional[str] = Field(default=None, max_length=64)
    ftp_password: Optional[str] = Field(default=None, min_length=4, max_length=128)


class CameraUpdate(BaseModel):
    """Payload for updating an existing camera."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    location: Optional[str] = Field(default=None, max_length=120)
    ftp_password: Optional[str] = Field(default=None, min_length=4, max_length=128)
    is_active: Optional[bool] = None
    confidence_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.99)
    cooldown_seconds: Optional[int] = Field(default=None, ge=0, le=86400)
    heartbeat_enabled: Optional[bool] = None
    offline_timeout_minutes: Optional[int] = Field(default=None, ge=1, le=1440)
    fall_detection_enabled: Optional[bool] = None


class ConnectionInfo(BaseModel):
    """FTP and HTTP connection details for configuring a physical camera."""

    ftp_host: str
    ftp_port: int
    ftp_username: str
    ftp_password: str
    ftp_directory: str
    http_ingest_url: str


class CameraResponse(CameraBase):
    """Camera details returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    ftp_username: str
    ftp_password: str
    roi_polygons: List[ROIPolygon] = Field(default_factory=list)
    last_seen_at: Optional[datetime] = None
    is_offline: bool = False
    snoozed_until: Optional[datetime] = None
    last_alert_at: Optional[datetime] = None
    last_snapshot_at: Optional[datetime] = None
    last_snapshot_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    connection_info: Optional[ConnectionInfo] = None


class EventResponse(BaseModel):
    """Event record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    camera_id: str
    camera_name: Optional[str] = None
    created_at: datetime
    house_mode: HouseMode
    alert_level: AlertLevel
    person_count: int
    detections: List[Dict[str, Any]] = Field(default_factory=list)
    matched_faces: List[Dict[str, Any]] = Field(default_factory=list)
    raw_image_url: str
    annotated_image_url: str
    telegram_sent: bool
    acknowledged: bool = False
    acknowledged_at: Optional[datetime] = None
    acknowledged_by: Optional[str] = None
    ai_description: str = ""
    risk_hint: Optional[str] = None
    fall_detected: bool = False
    fall_confidence: Optional[float] = None
    fall_reason_vi: Optional[str] = None
    vision_provider: Optional[str] = None
    vision_model: Optional[str] = None
    vision_latency_ms: Optional[int] = None
    source: str
    notes: str


class EventListResponse(BaseModel):
    """Paginated list of events."""

    total: int
    items: List[EventResponse]


class IngestResponse(BaseModel):
    """Response returned after ingesting and processing a snapshot."""

    status: str
    message: str
    event: Optional[EventResponse] = None


# --- Phase 2: Known Faces ---

class FaceEmbeddingResponse(BaseModel):
    """Single enrolled face sample."""

    id: int
    sample_image_url: Optional[str] = None
    created_at: datetime


class KnownFaceCreate(BaseModel):
    """Payload for creating a face profile."""

    name: str = Field(..., min_length=1, max_length=120)
    trust_level: FaceTrustLevel = FaceTrustLevel.GREEN
    always_allowed: bool = True
    allowed_days: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    allowed_start: str = Field(default="00:00", pattern=r"^\d{2}:\d{2}$")
    allowed_end: str = Field(default="23:59", pattern=r"^\d{2}:\d{2}$")
    notify_on_green: bool = False


class KnownFaceUpdate(BaseModel):
    """Payload for updating a face profile."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    trust_level: Optional[FaceTrustLevel] = None
    always_allowed: Optional[bool] = None
    allowed_days: Optional[List[int]] = None
    allowed_start: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    allowed_end: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    notify_on_green: Optional[bool] = None


class KnownFaceResponse(BaseModel):
    """KnownFace profile with enrolled sample count and thumbnails."""

    id: int
    name: str
    trust_level: FaceTrustLevel
    always_allowed: bool
    allowed_days: List[int]
    allowed_start: str
    allowed_end: str
    notify_on_green: bool
    sample_count: int
    samples: List[FaceEmbeddingResponse] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# --- Phase 2: House Mode Schedules ---

class ScheduleCreate(BaseModel):
    """Payload for creating an automatic house-mode schedule."""

    name: str = Field(..., min_length=1, max_length=120)
    target_mode: HouseMode
    trigger_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    days_of_week: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    is_enabled: bool = True


class ScheduleUpdate(BaseModel):
    """Payload for updating an automatic house-mode schedule."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    target_mode: Optional[HouseMode] = None
    trigger_time: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    days_of_week: Optional[List[int]] = None
    is_enabled: Optional[bool] = None


class ScheduleResponse(BaseModel):
    """House mode schedule item."""

    id: int
    name: str
    target_mode: HouseMode
    trigger_time: str
    days_of_week: List[int]
    is_enabled: bool
    last_triggered_date: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# --- Phase 3: "Quản gia AI" Assistant ---

class AssistantQueryRequest(BaseModel):
    """Natural-language Vietnamese question for Quản gia AI."""

    question: str = Field(..., min_length=1, max_length=500)
    camera_id: Optional[str] = None


class AssistantQueryResponse(BaseModel):
    """Structured response from Quản gia AI."""

    answer_vi: str
    intent: str  # live_snapshot | event_history | mode_control | general
    snapshot_urls: List[str] = Field(default_factory=list)
    pending_action: Optional[Dict[str, Any]] = None

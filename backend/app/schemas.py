"""Pydantic schemas for API request/response validation (Phase 1-4)."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class HouseMode(str, Enum):
    HOME = "home"
    AWAY = "away"
    NIGHT = "night"


class AlertLevel(str, Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    RED = "RED"


class FaceTrustLevel(str, Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"


class UserRole(str, Enum):
    ADMIN = "admin"
    VIEWER = "viewer"


# --- Phase 4: Auth & Users ---

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: UserRole
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class AuthStatusResponse(BaseModel):
    needs_setup: bool
    authenticated: bool
    user: Optional[UserResponse] = None


class SetupAdminRequest(BaseModel):
    username: str = Field(default="admin", min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=8, max_length=128)


class UserCreateRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole = UserRole.VIEWER


class UserUpdateRequest(BaseModel):
    is_active: Optional[bool] = None
    role: Optional[UserRole] = None
    reset_password: Optional[str] = Field(default=None, min_length=8, max_length=128)


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    created_at: datetime
    username: str
    role: str
    action: str
    target: str
    ip_address: str
    detail: str
    success: bool


class AuditLogListResponse(BaseModel):
    total: int
    items: List[AuditLogResponse]


# --- ROI & System ---

class ROIPolygon(BaseModel):
    name: str = Field(default="Vùng cấm", max_length=64)
    points: List[List[float]] = Field(..., min_length=3)


class ROIConfigUpdate(BaseModel):
    polygons: List[ROIPolygon] = Field(default_factory=list)


class SystemModeUpdate(BaseModel):
    house_mode: HouseMode
    updated_by: str = Field(default="dashboard", max_length=64)


class SystemSettingsUpdate(BaseModel):
    face_match_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    schedule_notify_telegram: Optional[bool] = None
    vision_provider: Optional[str] = Field(default=None, pattern=r"^(mock|gemini|openai_compatible)$")
    vision_model: Optional[str] = Field(default=None, min_length=1, max_length=120)
    vision_enable_on_yellow: Optional[bool] = None
    daily_digest_enabled: Optional[bool] = None
    daily_digest_time: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class SystemStatusResponse(BaseModel):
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
    vision_provider: str
    vision_model: str
    vision_api_key_configured: bool
    vision_api_key_masked: str
    vision_enable_on_yellow: bool
    vision_daily_calls: int
    vision_max_daily_calls: int
    daily_digest_enabled: bool
    daily_digest_time: str
    require_camera_token: bool
    storage_used_mb: float = 0.0
    disk_free_gb: float = 0.0


# --- Cameras ---

class CameraBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    location: str = Field(default="", max_length=120)
    is_active: bool = True
    confidence_threshold: float = Field(default=0.45, ge=0.1, le=0.99)
    cooldown_seconds: int = Field(default=60, ge=0, le=86400)
    heartbeat_enabled: bool = True
    offline_timeout_minutes: int = Field(default=15, ge=1, le=1440)
    fall_detection_enabled: bool = False


class CameraCreate(CameraBase):
    id: Optional[str] = Field(
        default=None,
        max_length=64,
        pattern=r"^[a-zA-Z0-9_-]+$",
    )
    ftp_username: Optional[str] = Field(default=None, max_length=64)
    ftp_password: Optional[str] = Field(default=None, min_length=4, max_length=128)


class CameraUpdate(BaseModel):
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
    ftp_host: str
    ftp_port: int
    ftp_username: str
    ftp_password: str
    ftp_directory: str
    http_ingest_url: str
    ingest_token: str


class CameraResponse(CameraBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ftp_username: Optional[str] = None
    ftp_password: Optional[str] = None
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


# --- Events & Bulk Actions ---

class EventResponse(BaseModel):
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
    is_starred: bool = False
    is_false_positive: bool = False
    suspicious_flags: List[str] = Field(default_factory=list)
    burst_group_id: Optional[str] = None
    burst_frames: List[Dict[str, Any]] = Field(default_factory=list)
    source: str
    notes: str


class EventListResponse(BaseModel):
    total: int
    items: List[EventResponse]


class EventBulkRequest(BaseModel):
    event_ids: List[int] = Field(..., min_length=1, max_length=200)
    action: str = Field(..., pattern=r"^(ack|star|unstar|false_positive|clear_fp|delete)$")


class IngestResponse(BaseModel):
    status: str
    message: str
    event: Optional[EventResponse] = None


# --- Faces & Schedules ---

class FaceEmbeddingResponse(BaseModel):
    id: int
    sample_image_url: Optional[str] = None
    created_at: datetime


class KnownFaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    trust_level: FaceTrustLevel = FaceTrustLevel.GREEN
    always_allowed: bool = True
    allowed_days: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    allowed_start: str = Field(default="00:00", pattern=r"^\d{2}:\d{2}$")
    allowed_end: str = Field(default="23:59", pattern=r"^\d{2}:\d{2}$")
    notify_on_green: bool = False


class KnownFaceUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    trust_level: Optional[FaceTrustLevel] = None
    always_allowed: Optional[bool] = None
    allowed_days: Optional[List[int]] = None
    allowed_start: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    allowed_end: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    notify_on_green: Optional[bool] = None


class KnownFaceResponse(BaseModel):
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


class ScheduleCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    target_mode: HouseMode
    trigger_time: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    days_of_week: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    is_enabled: bool = True


class ScheduleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    target_mode: Optional[HouseMode] = None
    trigger_time: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    days_of_week: Optional[List[int]] = None
    is_enabled: Optional[bool] = None


class ScheduleResponse(BaseModel):
    id: int
    name: str
    target_mode: HouseMode
    trigger_time: str
    days_of_week: List[int]
    is_enabled: bool
    last_triggered_date: Optional[str] = None
    created_at: datetime
    updated_at: datetime


# --- Assistant ---

class AssistantQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    camera_id: Optional[str] = None


class AssistantQueryResponse(BaseModel):
    answer_vi: str
    intent: str
    snapshot_urls: List[str] = Field(default_factory=list)
    pending_action: Optional[Dict[str, Any]] = None

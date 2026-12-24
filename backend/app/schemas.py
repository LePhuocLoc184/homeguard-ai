"""Pydantic request and response schemas for HomeGuard AI (Phase 1-6)."""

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
    RED = "RED"


class UserRole(str, Enum):
    ADMIN = "admin"
    VIEWER = "viewer"


class ZoneType(str, Enum):
    FORBIDDEN = "forbidden"
    WARNING = "warning"
    IGNORE = "ignore"
    PRIVACY = "privacy"


# --- Auth, 2FA, Sessions & RBAC ---

class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: UserRole
    is_active: bool
    totp_enabled: bool = False
    created_at: datetime
    last_login_at: Optional[datetime] = None


class AuthStatusResponse(BaseModel):
    needs_setup: bool
    authenticated: bool
    sudo_active: bool = False
    sudo_until: Optional[datetime] = None
    csrf_token: Optional[str] = None
    user: Optional[UserResponse] = None


class SetupAdminRequest(BaseModel):
    username: str = Field(default="admin", min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)
    otp_code: Optional[str] = Field(default=None, max_length=32)


class LoginResponse(BaseModel):
    requires_2fa: bool = False
    user: Optional[UserResponse] = None
    csrf_token: Optional[str] = None


class ReAuthRequest(BaseModel):
    password: Optional[str] = Field(default=None, max_length=128)
    otp_code: Optional[str] = Field(default=None, max_length=32)


class TotpSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    qr_svg: str
    qr_matrix: List[List[int]] = Field(default_factory=list)


class TotpVerifyRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=16)


class TotpEnableResponse(BaseModel):
    totp_enabled: bool
    recovery_codes: List[str]


class SessionInfoResponse(BaseModel):
    id: int
    ip_address: str
    device_label: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    is_current: bool = False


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


class ApiTokenCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    scopes: List[str] = Field(default_factory=lambda: ["mode:write"])
    expires_in_days: Optional[int] = Field(default=365, ge=1, le=3650)


class ApiTokenResponse(BaseModel):
    id: int
    name: str
    token_prefix: str
    scopes: List[str]
    created_by: str
    expires_at: Optional[datetime] = None
    last_used_at: Optional[datetime] = None
    created_at: datetime
    raw_token: Optional[str] = None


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
    prev_hash: str = ""
    entry_hash: str = ""


class AuditLogListResponse(BaseModel):
    total: int
    items: List[AuditLogResponse]
    next_cursor: Optional[str] = None


# --- Zone Studio & System ---

class ROIPolygon(BaseModel):
    name: str = Field(default="Vùng cấm", max_length=80)
    zone_type: ZoneType = ZoneType.FORBIDDEN
    points: List[List[float]] = Field(..., min_length=3)
    active_modes: List[HouseMode] = Field(
        default_factory=lambda: [HouseMode.AWAY, HouseMode.NIGHT]
    )
    package_watch: bool = False


class ROIConfigUpdate(BaseModel):
    polygons: List[ROIPolygon] = Field(default_factory=list)


class SystemModeUpdate(BaseModel):
    house_mode: HouseMode
    updated_by: str = Field(default="dashboard", max_length=64)


class MaintenanceRequest(BaseModel):
    minutes: int = Field(default=60, ge=0, le=1440)
    note: str = Field(default="", max_length=200)


class SystemSettingsUpdate(BaseModel):
    face_match_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    face_ambiguity_margin: Optional[float] = Field(default=None, ge=0.0, le=0.35)
    anti_spoof_enabled: Optional[bool] = None
    yolo_model_variant: Optional[str] = Field(default=None, pattern=r"^(yolo11n|yolo11s)$")
    vehicle_plate_hint_enabled: Optional[bool] = None
    schedule_notify_telegram: Optional[bool] = None
    vision_provider: Optional[str] = Field(default=None, pattern=r"^(mock|gemini|openai_compatible)$")
    vision_model: Optional[str] = Field(default=None, min_length=1, max_length=120)
    vision_api_key: Optional[str] = Field(default=None, max_length=256)
    vision_enable_on_yellow: Optional[bool] = None
    daily_digest_enabled: Optional[bool] = None
    daily_digest_time: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    session_idle_timeout_minutes: Optional[int] = Field(default=None, ge=5, le=10080)
    escalation_delay_minutes: Optional[int] = Field(default=None, ge=1, le=120)
    loitering_threshold_seconds: Optional[int] = Field(default=None, ge=15, le=3600)
    webhook_escalation_url: Optional[str] = Field(default=None, max_length=512)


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
    ftps_enabled: bool = False
    retention_days: int
    face_models_ready: bool
    face_match_threshold: float
    face_ambiguity_margin: float = 0.05
    anti_spoof_enabled: bool = True
    yolo_model_variant: str = "yolo11n"
    vehicle_plate_hint_enabled: bool = False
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
    session_idle_timeout_minutes: int = 60
    escalation_delay_minutes: int = 3
    loitering_threshold_seconds: int = 90
    webhook_configured: bool = False
    smtp_configured: bool = False
    encryption_ready: bool = False
    require_camera_token: bool
    storage_used_mb: float = 0.0
    disk_free_gb: float = 0.0
    disk_free_percent: float = 100.0
    maintenance_until: Optional[datetime] = None
    maintenance_note: str = ""
    db_backend: str = "sqlite"
    avg_query_ms: float = 0.0
    ai_queue_active: int = 0
    ai_queue_max: int = 30
    ram_used_mb: float = 0.0
    ram_total_mb: float = 0.0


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
    auto_enhance_low_light: bool = True
    tracked_classes: List[str] = Field(
        default_factory=lambda: ["person", "car", "motorcycle", "backpack", "handbag", "suitcase"]
    )
    package_watch_enabled: bool = False


class CameraCreate(CameraBase):
    id: Optional[str] = Field(default=None, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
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
    auto_enhance_low_light: Optional[bool] = None
    tracked_classes: Optional[List[str]] = None
    package_watch_enabled: Optional[bool] = None


class ConnectionInfo(BaseModel):
    ftp_host: str
    ftp_port: int
    ftps_enabled: bool = False
    ftp_username: str
    ftp_password: str
    ftp_directory: str
    http_ingest_url: str
    ingest_token: str
    secrets_unlocked: bool = False


class CameraResponse(CameraBase):
    model_config = ConfigDict(from_attributes=True)

    id: str
    ftp_username: Optional[str] = None
    ftp_password: Optional[str] = None
    roi_polygons: List[ROIPolygon] = Field(default_factory=list)
    clock_drift_seconds: Optional[int] = None
    last_seen_at: Optional[datetime] = None
    is_offline: bool = False
    snoozed_until: Optional[datetime] = None
    maintenance_until: Optional[datetime] = None
    maintenance_note: str = ""
    last_alert_at: Optional[datetime] = None
    last_snapshot_at: Optional[datetime] = None
    last_snapshot_url: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    connection_info: Optional[ConnectionInfo] = None


# --- Events ---

class EventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    camera_id: str
    camera_name: Optional[str] = None
    created_at: datetime
    house_mode: HouseMode
    alert_level: AlertLevel
    person_count: int
    detections: List[Dict[str, Any]]
    matched_faces: List[Dict[str, Any]] = Field(default_factory=list)
    raw_image_url: str
    annotated_image_url: str
    thumbnail_url: Optional[str] = None
    telegram_sent: bool
    acknowledged: bool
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
    camera_fall_enabled: bool = False
    is_starred: bool = False
    is_false_positive: bool = False
    suspicious_flags: List[str] = Field(default_factory=list)
    burst_group_id: Optional[str] = None
    burst_frames: List[Dict[str, Any]] = Field(default_factory=list)
    enhanced_applied: bool = False
    detected_classes: List[str] = Field(default_factory=list)
    vehicle_crop_url: Optional[str] = None
    vehicle_info_vi: Optional[str] = None
    plate_hint: Optional[str] = None
    loitering_detected: bool = False
    package_detected: bool = False
    escalated_at: Optional[datetime] = None
    suggested_ignore_zone: Optional[Dict[str, Any]] = None
    deleted_at: Optional[datetime] = None
    source: str
    notes: str


class EventListResponse(BaseModel):
    total: int
    items: List[EventResponse]
    next_cursor: Optional[str] = None
    has_more: bool = False


class EventBulkRequest(BaseModel):
    event_ids: List[int] = Field(..., min_length=1, max_length=200)
    action: str = Field(
        ...,
        pattern=r"^(ack|star|unstar|false_positive|clear_fp|soft_delete|restore|delete)$",
    )


class ActiveEnrollFaceRequest(BaseModel):
    face_id: Optional[int] = None
    new_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    trust_level: FaceTrustLevel = FaceTrustLevel.GREEN


class IngestResponse(BaseModel):
    status: str
    message: str
    event: Optional[EventResponse] = None


# --- Known Faces ---

class FaceEmbeddingResponse(BaseModel):
    id: int
    sample_image_url: Optional[str] = None
    quality_score: Optional[float] = None
    quality_warnings: List[str] = Field(default_factory=list)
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
    samples: List[FaceEmbeddingResponse]
    created_at: datetime
    updated_at: datetime


# --- Schedules & Assistant ---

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


class AssistantQueryRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    camera_id: Optional[str] = None


class AssistantQueryResponse(BaseModel):
    answer_vi: str
    intent: str
    snapshot_urls: List[str] = Field(default_factory=list)
    pending_action: Optional[Dict[str, Any]] = None


class HookModeRequest(BaseModel):
    house_mode: HouseMode
    source_label: str = Field(default="shortcut", max_length=64)

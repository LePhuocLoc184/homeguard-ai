"""Pydantic request and response schemas for HomeGuard AI (Phase 1-6)."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class HouseMode(str, Enum):
    HOME = "home"
    AWAY = "away"
    NIGHT = "night"
    GUEST = "guest"
    VACATION = "vacation"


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
    TRIPWIRE = "tripwire"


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
    telegram_ui_hidden: bool = True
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
    points: List[List[float]] = Field(..., min_length=2)
    active_modes: List[HouseMode] = Field(
        default_factory=lambda: [HouseMode.AWAY, HouseMode.NIGHT]
    )
    package_watch: bool = False
    tripwire_direction: str = Field(default="in", pattern=r"^(in|out)$")

    @model_validator(mode="after")
    def _validate_points_count(self) -> "ROIPolygon":
        min_pts = 2 if self.zone_type == ZoneType.TRIPWIRE else 3
        if len(self.points) < min_pts:
            raise ValueError(f"Zone '{self.zone_type.value}' requires at least {min_pts} points")
        return self


class ROIConfigUpdate(BaseModel):
    polygons: List[ROIPolygon] = Field(default_factory=list)


class ModeProfileItem(BaseModel):
    cooldown_multiplier: float = Field(default=1.0, ge=0.2, le=5.0)
    escalation_delay_minutes: int = Field(default=3, ge=1, le=120)
    loitering_threshold_seconds: int = Field(default=90, ge=15, le=3600)
    fall_min_confidence: float = Field(default=0.75, ge=0.4, le=0.99)
    vision_enabled: bool = True
    tamper_alert_enabled: bool = True
    notify_min_level: str = Field(default="YELLOW", pattern=r"^(YELLOW|RED)$")


class ModeProfilesUpdate(BaseModel):
    profiles: Dict[str, ModeProfileItem]


class SystemModeUpdate(BaseModel):
    house_mode: HouseMode
    updated_by: str = Field(default="dashboard", max_length=64)
    delay_seconds: int = Field(default=0, ge=0, le=300)
    revert_after_minutes: int = Field(default=0, ge=0, le=10080)
    revert_to_mode: Optional[HouseMode] = None


class PanicRequest(BaseModel):
    note: str = Field(default="", max_length=200)


class MemberPresenceRequest(BaseModel):
    member_key: str = Field(..., min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    display_name: str = Field(..., min_length=1, max_length=120)
    is_home: bool


class MemberPresenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    member_key: str
    display_name: str
    is_home: bool
    updated_at: datetime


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
    presence_auto_switch: Optional[bool] = None
    night_watch_enabled: Optional[bool] = None
    night_watch_time: Optional[str] = Field(default=None, pattern=r"^\d{2}:\d{2}$")


class SystemStatusResponse(BaseModel):
    house_mode: HouseMode
    updated_at: datetime
    updated_by: str
    pending_house_mode: Optional[HouseMode] = None
    pending_mode_at: Optional[datetime] = None
    revert_to_mode: Optional[HouseMode] = None
    revert_at: Optional[datetime] = None
    panic_active_until: Optional[datetime] = None
    presence_auto_switch: bool = True
    night_watch_enabled: bool = False
    night_watch_time: str = "23:00"
    mode_profiles: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
    total_cameras: int
    active_cameras: int
    offline_cameras: int
    telegram_configured: bool
    telegram_enabled: bool = False
    telegram_ui_hidden: bool = True
    vapid_configured: bool = False
    unread_notifications: int = 0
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
    disk_total_gb: float = 0.0
    disk_free_gb: float = 0.0
    disk_free_percent: float = 100.0
    disk_used_percent: float = 0.0
    maintenance_until: Optional[datetime] = None
    maintenance_note: str = ""
    db_backend: str = "sqlite"
    avg_query_ms: float = 0.0
    ai_queue_active: int = 0
    ai_queue_max: int = 30
    ram_used_mb: float = 0.0
    ram_total_mb: float = 0.0


# --- Cameras ---

class CameraScheduleRule(BaseModel):
    name: str = Field(default="Khung giờ", max_length=80)
    start: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    end: str = Field(..., pattern=r"^\d{2}:\d{2}$")
    days: List[int] = Field(default_factory=lambda: [0, 1, 2, 3, 4, 5, 6])
    enabled: bool = True
    conf_override: Optional[float] = Field(default=None, ge=0.1, le=0.99)
    fall_override: Optional[bool] = None
    notify_level_min: str = Field(default="YELLOW", pattern=r"^(GREEN|YELLOW|RED|NONE)$")


class CameraBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    location: str = Field(default="", max_length=120)
    group_name: str = Field(default="", max_length=64)
    sort_order: int = Field(default=0, ge=-1000, le=10000)
    alert_override_note: str = Field(default="", max_length=200)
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
    frame_diff_enabled: bool = False
    frame_diff_threshold: float = Field(default=0.8, ge=0.05, le=50.0)
    min_ingest_interval_ms: int = Field(default=300, ge=0, le=60000)
    tamper_enabled: bool = True
    connection_mode: str = Field(default="ftp", pattern=r"^(ftp|http|rtsp|webcam)$")


class CameraCreate(CameraBase):
    id: Optional[str] = Field(default=None, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    ftp_username: Optional[str] = Field(default=None, max_length=64)
    ftp_password: Optional[str] = Field(default=None, min_length=4, max_length=128)
    camera_schedule: List[CameraScheduleRule] = Field(default_factory=list)


class CameraUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    location: Optional[str] = Field(default=None, max_length=120)
    group_name: Optional[str] = Field(default=None, max_length=64)
    sort_order: Optional[int] = Field(default=None, ge=-1000, le=10000)
    alert_override_note: Optional[str] = Field(default=None, max_length=200)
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
    frame_diff_enabled: Optional[bool] = None
    frame_diff_threshold: Optional[float] = Field(default=None, ge=0.05, le=50.0)
    min_ingest_interval_ms: Optional[int] = Field(default=None, ge=0, le=60000)
    tamper_enabled: Optional[bool] = None
    connection_mode: Optional[str] = Field(default=None, pattern=r"^(ftp|http|rtsp|webcam)$")
    camera_schedule: Optional[List[CameraScheduleRule]] = None


class ConnectionInfo(BaseModel):
    ftp_host: str
    ftp_port: int
    ftp_passive_ports: str = "30000-30010"
    ftp_public_host_is_local: bool = False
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
    camera_schedule: List[CameraScheduleRule] = Field(default_factory=list)
    tamper_baseline_sharpness: Optional[float] = None
    has_reference_frame: bool = False
    skipped_static_frames: int = 0
    skipped_illumination_frames: int = 0
    dropped_rate_limit_count: int = 0
    package_state: str = "none"
    package_since_at: Optional[datetime] = None
    clock_drift_seconds: Optional[int] = None
    last_seen_at: Optional[datetime] = None
    is_offline: bool = False
    snoozed_until: Optional[datetime] = None
    maintenance_until: Optional[datetime] = None
    maintenance_note: str = ""
    last_alert_at: Optional[datetime] = None
    last_snapshot_at: Optional[datetime] = None
    last_snapshot_url: Optional[str] = None
    last_ingest_status: str = "never"
    last_ingest_detail: str = ""
    last_file_name: str = ""
    last_connection_test_at: Optional[datetime] = None
    ignored_non_image_count: int = 0
    rejected_corrupt_count: int = 0
    rejected_bad_token_count: int = 0
    created_at: datetime
    updated_at: datetime
    connection_info: Optional[ConnectionInfo] = None


class CameraDiagnosticsResponse(BaseModel):
    camera_id: str
    camera_name: str
    last_seen_at: Optional[datetime] = None
    last_ingest_status: str = "never"
    last_ingest_detail: str = ""
    last_file_name: str = ""
    last_connection_test_at: Optional[datetime] = None
    ignored_non_image_count: int = 0
    rejected_corrupt_count: int = 0
    rejected_bad_token_count: int = 0
    skipped_static_frames: int = 0
    skipped_illumination_frames: int = 0
    dropped_rate_limit_count: int = 0
    tamper_baseline_sharpness: Optional[float] = None
    has_reference_frame: bool = False
    total_events_7d: int = 0
    false_positive_rate_7d: float = 0.0
    active_schedule_rule: Optional[str] = None
    avg_ai_latency_ms: float = 0.0
    package_state: str = "none"
    package_since_at: Optional[datetime] = None


class CameraHeatmapResponse(BaseModel):
    camera_id: str
    days: int
    cols: int = 32
    rows: int = 18
    total_points: int = 0
    grid: List[List[float]] = Field(default_factory=list)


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
    crossed_in: int = 0
    crossed_out: int = 0
    incident_id: Optional[str] = None
    escalated_at: Optional[datetime] = None
    suggested_ignore_zone: Optional[Dict[str, Any]] = None
    risk_score: Optional[int] = None
    behavior_tag: Optional[str] = None
    scene_reasoning_vi: Optional[str] = None
    pose_fall_score: Optional[float] = None
    pose_label: Optional[str] = None
    reid_match_score: Optional[float] = None
    reid_matched_camera: Optional[str] = None
    reid_match_camera: Optional[str] = None
    suggested_face_id: Optional[int] = None
    suggested_face_name: Optional[str] = None
    suggested_face_score: Optional[float] = None
    spoof_risk_score: Optional[float] = None
    transient_single_frame: bool = False
    llm_gate_decision: Optional[str] = None
    deleted_at: Optional[datetime] = None
    source: str
    notes: str


class EventListResponse(BaseModel):
    total: int
    items: List[EventResponse]
    next_cursor: Optional[str] = None
    has_more: bool = False


class EventSummaryResponse(BaseModel):
    today_date: str
    active_total: int = 0
    trashed_count: int = 0
    unhandled_count: int = 0
    attention_count: int = 0
    family_need_review_count: int = 0
    starred_count: int = 0
    false_positive_count: int = 0
    fall_count: int = 0
    today_total: int = 0
    today_red: int = 0
    today_red_unhandled: int = 0
    today_yellow: int = 0
    today_green: int = 0
    today_fall: int = 0
    today_hourly: List[Dict[str, int]] = Field(default_factory=list)
    risk_matrix: Dict[str, List[int]] = Field(default_factory=dict)
    latest_event_created_at: Optional[datetime] = None


class IncidentStepResponse(BaseModel):
    event_id: int
    camera_id: str
    camera_name: str
    created_at: datetime
    alert_level: AlertLevel
    person_count: int
    fall_detected: bool = False
    acknowledged: bool = False
    thumbnail_url: Optional[str] = None
    annotated_image_url: str
    ai_description: str = ""
    notes: str = ""
    risk_score: Optional[int] = None
    behavior_tag: Optional[str] = None
    reid_match_score: Optional[float] = None
    reid_matched_camera: Optional[str] = None
    reid_match_camera: Optional[str] = None


class IncidentGroupResponse(BaseModel):
    incident_id: str
    started_at: datetime
    ended_at: datetime
    max_alert_level: AlertLevel
    event_count: int
    acknowledged_all: bool
    has_fall: bool = False
    cameras: List[str] = Field(default_factory=list)
    journey: List[IncidentStepResponse] = Field(default_factory=list)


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
    lighting_condition: str = "normal"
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
    missing_low_light_sample: bool = False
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
    session_id: Optional[str] = Field(default=None, max_length=64)
    ui_profile: str = Field(default="admin", max_length=16)


class AssistantQueryResponse(BaseModel):
    answer_vi: str
    intent: str
    snapshot_urls: List[str] = Field(default_factory=list)
    pending_action: Optional[Dict[str, Any]] = None
    tools_used: List[str] = Field(default_factory=list)
    cards: List[Dict[str, Any]] = Field(default_factory=list)


class HookModeRequest(BaseModel):
    house_mode: HouseMode
    source_label: str = Field(default="shortcut", max_length=64)


# --- Unified Web Notification Center & Web Push (VAPID) ---

class PushPrefsModel(BaseModel):
    red: bool = True
    fall: bool = True
    yellow: bool = True
    tamper_offline: bool = True
    night_watch: bool = True
    digest: bool = True
    sos: bool = True
    sound_enabled: bool = False


class PushSubscribeRequest(BaseModel):
    endpoint: str = Field(..., min_length=10, max_length=2000)
    p256dh: str = Field(..., min_length=16, max_length=256)
    auth: str = Field(..., min_length=8, max_length=128)
    device_label: str = Field(default="", max_length=120)
    platform: str = Field(default="desktop", pattern=r"^(ios_pwa|android|desktop)$")
    prefs: PushPrefsModel = Field(default_factory=PushPrefsModel)


class PushDeviceUpdateRequest(BaseModel):
    device_label: Optional[str] = Field(default=None, max_length=120)
    is_active: Optional[bool] = None
    prefs: Optional[PushPrefsModel] = None


class PushDeviceResponse(BaseModel):
    id: int
    user_id: int
    device_label: str
    platform: str
    endpoint_preview: str
    prefs: PushPrefsModel
    is_active: bool
    fail_count: int = 0
    last_success_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class PushPublicKeyResponse(BaseModel):
    vapid_public_key: str
    telegram_enabled: bool = False
    telegram_ui_hidden: bool = True
    https_detected: bool = False


class PushTestRequest(BaseModel):
    device_id: Optional[int] = None


class NotificationResponse(BaseModel):
    id: int
    created_at: datetime
    category: str
    severity: str
    title: str
    body: str
    camera_id: Optional[str] = None
    event_id: Optional[int] = None
    incident_id: Optional[str] = None
    thumbnail_url: Optional[str] = None
    deep_link: str
    actions: List[str] = Field(default_factory=list)
    actions_taken: Dict[str, Any] = Field(default_factory=dict)
    is_read: bool
    read_at: Optional[datetime] = None


class NotificationListResponse(BaseModel):
    total: int
    unread_count: int
    items: List[NotificationResponse]
    next_cursor: Optional[str] = None


class NotificationActionRequest(BaseModel):
    action: str = Field(
        ...,
        pattern=r"^(ack|snooze_15m|mark_fp|star|nw_night|nw_skip|dismiss_sos)$",
    )


class NotificationActionResponse(BaseModel):
    status: str
    message_vi: str
    notification: NotificationResponse
    unread_count: int


class StorageSummaryResponse(BaseModel):
    events_total: int = 0
    events_active: int = 0
    events_trashed: int = 0
    events_starred: int = 0
    notifications_total: int = 0
    notifications_unread: int = 0
    notifications_read: int = 0
    audit_logs_count: int = 0
    storage_files_count: int = 0
    storage_bytes: int = 0
    storage_mb: float = 0.0


class EventPurgeRequest(BaseModel):
    mode: str = Field(..., pattern=r"^(trash|older_than_days|all)$")
    older_than_days: int = Field(default=30, ge=1, le=3650)
    include_starred: bool = False
    dry_run: bool = True


class EventPurgeResponse(BaseModel):
    dry_run: bool
    mode: str
    matched_events: int
    deleted_events: int
    deleted_files: int
    estimated_freed_mb: float
    preserved_starred: int


class NotificationClearRequest(BaseModel):
    mode: str = Field(..., pattern=r"^(read|older_than_days|all)$")
    older_than_days: int = Field(default=7, ge=1, le=3650)
    dry_run: bool = True


class NotificationClearResponse(BaseModel):
    dry_run: bool
    mode: str
    matched_count: int
    deleted_count: int
    unread_count: int

"""Application configuration loaded from environment variables (Phase 1-5 Pro Edition)."""

import secrets
from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Central configuration for HomeGuard AI."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Server & Environment
    app_name: str = "HomeGuard AI"
    app_env: str = "development"  # development | production
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    public_base_url: str = "http://localhost:8000"
    log_level: str = "INFO"
    timezone: str = "Asia/Ho_Chi_Minh"

    # Phase 4 & 5 Security & Defense-in-Depth
    auth_secret_key: str = ""
    secrets_encryption_key: str = ""
    admin_password: str = ""
    cookie_secure: bool = False
    session_ttl_hours: int = 168
    session_idle_timeout_minutes: int = 60
    sudo_ttl_minutes: int = 5
    signed_media_ttl_seconds: int = 600
    allowed_origins: str = "http://localhost:5173,http://localhost:8000"
    trusted_proxies: str = "127.0.0.1,::1"
    admin_ip_allowlist: str = ""
    require_camera_token: bool = False
    max_upload_mb: int = 8
    max_image_pixels: int = 25_000_000
    ftp_max_failed_attempts: int = 5
    ftp_block_seconds: int = 600

    # Storage & Database (relative paths by default)
    database_url: str = "sqlite:///./data/homeguard.db"
    storage_dir: Path = Path("./storage")
    ftp_root_dir: Path = Path("./ftp_root")
    frontend_dist_dir: Path = Path("./frontend/dist")
    models_dir: Path = Path("./backend/models")

    # AI Model & CPU Accuracy (Phase 5)
    yolo_model_variant: str = "yolo11n"  # yolo11n | yolo11s
    yolo_model_path: str = "yolo11n.pt"
    yolo_use_onnx: bool = True
    yolo_imgsz: int = 640
    default_confidence: float = 0.45
    yolo_twopass_enabled: bool = True
    yolo_twopass_low_conf: float = 0.28
    auto_enhance_low_light: bool = True

    # Phase 2 & 5 Face Recognition
    face_match_threshold: float = 0.363
    face_detection_threshold: float = 0.60
    face_ambiguity_margin: float = 0.05
    anti_spoof_enabled: bool = True

    # Phase 3 & 5 Vision LLM ("Quan gia AI")
    vision_llm_provider: str = "mock"  # mock | gemini | openai_compatible
    vision_llm_api_key: str = ""
    vision_llm_model: str = "gemini-2.5-flash"
    vision_llm_base_url: str = "https://api.openai.com/v1"
    vision_max_image_side: int = 896
    vision_jpeg_quality: int = 78
    vision_llm_timeout_seconds: int = 12
    vision_llm_cooldown_seconds: int = 30
    vision_llm_max_daily_calls: int = 200
    vision_enable_on_yellow: bool = False
    vehicle_plate_hint_enabled: bool = False
    fall_alert_min_confidence: float = 0.75
    fall_cooldown_seconds: int = 120
    snapshot_stale_minutes: int = 10

    # Phase 4 & 5 Operations: Burst, Digest, Escalation, Loitering, Diagnostics
    burst_window_seconds: int = 8
    daily_digest_enabled: bool = True
    daily_digest_time: str = "21:00"
    escalation_delay_minutes: int = 3
    loitering_threshold_seconds: int = 90
    clock_drift_warn_seconds: int = 120
    low_disk_warn_percent: int = 15

    # Multi-channel Escalation
    webhook_escalation_url: str = ""
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_to: str = ""

    # Rule Engine, Retention, Scheduler & Health Check
    default_house_mode: str = "away"
    alert_cooldown_seconds: int = 60
    retention_days: int = 14
    retention_interval_hours: int = 6
    schedule_notify_telegram: bool = True
    schedule_check_interval_seconds: int = 30
    health_check_interval_seconds: int = 60

    # FTP / FTPS Server
    ftp_enabled: bool = True
    ftp_host: str = "0.0.0.0"
    ftp_port: int = 2121
    ftp_public_host: str = "localhost"
    ftp_passive_ports_start: int = 30000
    ftp_passive_ports_end: int = 30010
    ftp_tls_cert: str = ""
    ftp_tls_key: str = ""

    # Telegram Bot
    telegram_bot_token: str = ""
    allowed_chat_ids: str = Field(default="")

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def allowed_origin_list(self) -> List[str]:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    @property
    def trusted_proxy_list(self) -> List[str]:
        return [p.strip() for p in self.trusted_proxies.split(",") if p.strip()]

    @property
    def admin_ip_allowlist_items(self) -> List[str]:
        return [item.strip() for item in self.admin_ip_allowlist.split(",") if item.strip()]

    @property
    def ftps_configured(self) -> bool:
        return bool(
            self.ftp_tls_cert.strip()
            and self.ftp_tls_key.strip()
            and Path(self.ftp_tls_cert).is_file()
            and Path(self.ftp_tls_key).is_file()
        )

    @property
    def allowed_chat_id_list(self) -> List[int]:
        ids: List[int] = []
        for raw in self.allowed_chat_ids.split(","):
            raw = raw.strip()
            if not raw:
                continue
            try:
                ids.append(int(raw))
            except ValueError:
                continue
        return ids

    @property
    def effective_auth_secret(self) -> str:
        """Return AUTH_SECRET_KEY or persist a strong random key in ./data/.auth_secret."""
        if self.auth_secret_key.strip():
            return self.auth_secret_key.strip()
        secret_file = Path("./data/.auth_secret")
        if secret_file.exists():
            val = secret_file.read_text(encoding="utf-8").strip()
            if val:
                return val
        Path("./data").mkdir(parents=True, exist_ok=True)
        generated = secrets.token_urlsafe(48)
        secret_file.write_text(generated, encoding="utf-8")
        return generated

    @property
    def masked_vision_api_key(self) -> str:
        key = self.vision_llm_api_key.strip()
        if not key:
            return ""
        if len(key) <= 8:
            return "*" * len(key)
        return f"{key[:4]}...{key[-4:]}"

    @property
    def snapshots_dir(self) -> Path:
        return self.storage_dir / "snapshots"

    @property
    def faces_dir(self) -> Path:
        return self.storage_dir / "faces"

    @property
    def vehicles_dir(self) -> Path:
        return self.storage_dir / "vehicles"

    @property
    def yunet_model_path(self) -> Path:
        return self.models_dir / "face_detection_yunet_2023mar.onnx"

    @property
    def sface_model_path(self) -> Path:
        return self.models_dir / "face_recognition_sface_2021dec.onnx"

    def ensure_directories(self) -> None:
        Path("./data").mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.faces_dir.mkdir(parents=True, exist_ok=True)
        self.vehicles_dir.mkdir(parents=True, exist_ok=True)
        self.ftp_root_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_directories()
    return settings

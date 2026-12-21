"""Application configuration loaded from environment variables."""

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

    # Server
    app_name: str = "HomeGuard AI"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    public_base_url: str = "http://localhost:8000"
    log_level: str = "INFO"
    timezone: str = "Asia/Ho_Chi_Minh"

    # Storage & Database (relative paths by default)
    database_url: str = "sqlite:///./data/homeguard.db"
    storage_dir: Path = Path("./storage")
    ftp_root_dir: Path = Path("./ftp_root")
    frontend_dist_dir: Path = Path("./frontend/dist")
    models_dir: Path = Path("./backend/models")

    # AI Model (CPU-optimized)
    yolo_model_path: str = "yolo11n.pt"
    yolo_use_onnx: bool = True
    yolo_imgsz: int = 640
    default_confidence: float = 0.45

    # Phase 2 Face Recognition (YuNet + SFace)
    face_match_threshold: float = 0.363
    face_detection_threshold: float = 0.60

    # Rule Engine, Retention, Scheduler & Health Check
    default_house_mode: str = "away"
    alert_cooldown_seconds: int = 60
    retention_days: int = 14
    retention_interval_hours: int = 6
    schedule_notify_telegram: bool = True
    schedule_check_interval_seconds: int = 30
    health_check_interval_seconds: int = 60

    # FTP Server
    ftp_enabled: bool = True
    ftp_host: str = "0.0.0.0"
    ftp_port: int = 2121
    ftp_public_host: str = "localhost"
    ftp_passive_ports_start: int = 30000
    ftp_passive_ports_end: int = 30010

    # Telegram Bot
    telegram_bot_token: str = ""
    allowed_chat_ids: str = Field(default="")

    @property
    def allowed_chat_id_list(self) -> List[int]:
        """Parse comma-separated Telegram chat IDs into a list of integers."""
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
    def snapshots_dir(self) -> Path:
        """Directory storing raw and annotated snapshots."""
        return self.storage_dir / "snapshots"

    @property
    def faces_dir(self) -> Path:
        """Directory storing face sample thumbnails."""
        return self.storage_dir / "faces"

    @property
    def yunet_model_path(self) -> Path:
        """Path to YuNet ONNX face detection model."""
        return self.models_dir / "face_detection_yunet_2023mar.onnx"

    @property
    def sface_model_path(self) -> Path:
        """Path to SFace ONNX face recognition model."""
        return self.models_dir / "face_recognition_sface_2021dec.onnx"

    def ensure_directories(self) -> None:
        """Create required runtime directories if they do not exist."""
        Path("./data").mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.faces_dir.mkdir(parents=True, exist_ok=True)
        self.ftp_root_dir.mkdir(parents=True, exist_ok=True)
        self.models_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    settings = Settings()
    settings.ensure_directories()
    return settings

"""Camera CRUD service, Zone Studio helpers, encrypted secrets & Sudo masking."""

import json
import re
import secrets
from pathlib import Path
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, get_settings
from app.models import Camera
from app.schemas import CameraCreate, CameraResponse, CameraUpdate, ConnectionInfo, ROIPolygon
from app.services.auth_service import sign_media_url
from app.services.cache_service import get_hot_cache
from app.services.crypto_service import decrypt_secret, encrypt_secret


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip().lower()).strip("_-")
    return slug[:48] or "cam"


def to_storage_url(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    settings = get_settings()
    try:
        rel = Path(file_path).resolve().relative_to(settings.storage_dir.resolve())
        return "/storage/" + rel.as_posix()
    except Exception:
        normalized = file_path.replace("\\", "/")
        if "/storage/" in normalized:
            return normalized[normalized.index("/storage/") :]
        if normalized.startswith("storage/"):
            return "/" + normalized
        if not normalized.startswith("/"):
            normalized = "/" + normalized
        return normalized


def storage_url_to_path(url_or_path: Optional[str]) -> Optional[Path]:
    """Resolve a `/storage/...?exp=...` URL or filesystem string to an absolute Path safely."""
    if not url_or_path:
        return None
    clean = url_or_path.split("?", 1)[0]
    settings = get_settings()
    if clean.startswith("/storage/"):
        sub = clean[len("/storage/") :]
        cand = (settings.storage_dir / sub).resolve()
        if cand.is_relative_to(settings.storage_dir.resolve()):
            return cand
        return None
    p = Path(clean)
    if not p.is_absolute():
        p = (PROJECT_ROOT / p).resolve()
    return p


def build_connection_info(camera: Camera, secrets_unlocked: bool = False) -> ConnectionInfo:
    settings = get_settings()
    base_url = settings.public_base_url.rstrip("/")
    raw_pw = decrypt_secret(camera.ftp_password) if secrets_unlocked else "••••••••••••"
    raw_tok = decrypt_secret(camera.ingest_token) if secrets_unlocked else "••••••••••••"
    return ConnectionInfo(
        ftp_host=settings.ftp_public_host,
        ftp_port=settings.ftp_port,
        ftps_enabled=settings.ftps_configured,
        ftp_username=camera.ftp_username,
        ftp_password=raw_pw,
        ftp_directory="/",
        http_ingest_url=f"{base_url}/api/ingest/{camera.id}",
        ingest_token=raw_tok,
        secrets_unlocked=secrets_unlocked,
    )


def parse_roi_polygons(raw_json: Optional[str]) -> List[ROIPolygon]:
    if not raw_json:
        return []
    try:
        items = json.loads(raw_json)
        return [ROIPolygon(**item) for item in items]
    except (ValueError, TypeError):
        return []


def parse_tracked_classes(raw_json: Optional[str]) -> List[str]:
    try:
        items = json.loads(raw_json or "[]")
        return items if isinstance(items, list) and items else ["person"]
    except (ValueError, TypeError):
        return ["person"]


def to_camera_response(
    camera: Camera, include_secrets: bool = True, secrets_unlocked: bool = False
) -> CameraResponse:
    snap_url = sign_media_url(to_storage_url(camera.last_snapshot_path))
    return CameraResponse(
        id=camera.id,
        name=camera.name,
        location=camera.location,
        ftp_username=camera.ftp_username if include_secrets else None,
        ftp_password=(
            decrypt_secret(camera.ftp_password)
            if (include_secrets and secrets_unlocked)
            else ("••••••••••••" if include_secrets else None)
        ),
        is_active=camera.is_active,
        confidence_threshold=camera.confidence_threshold,
        cooldown_seconds=camera.cooldown_seconds,
        heartbeat_enabled=camera.heartbeat_enabled,
        offline_timeout_minutes=camera.offline_timeout_minutes,
        fall_detection_enabled=camera.fall_detection_enabled,
        auto_enhance_low_light=bool(camera.auto_enhance_low_light),
        tracked_classes=parse_tracked_classes(camera.tracked_classes_json),
        package_watch_enabled=bool(camera.package_watch_enabled),
        roi_polygons=parse_roi_polygons(camera.roi_polygons_json),
        clock_drift_seconds=camera.clock_drift_seconds,
        last_seen_at=camera.last_seen_at,
        is_offline=camera.is_offline,
        snoozed_until=camera.snoozed_until,
        maintenance_until=camera.maintenance_until,
        maintenance_note=camera.maintenance_note or "",
        last_alert_at=camera.last_alert_at,
        last_snapshot_at=camera.last_snapshot_at,
        last_snapshot_url=snap_url,
        created_at=camera.created_at,
        updated_at=camera.updated_at,
        connection_info=(
            build_connection_info(camera, secrets_unlocked=secrets_unlocked)
            if include_secrets
            else None
        ),
    )


def list_cameras(db: Session) -> List[Camera]:
    return db.query(Camera).order_by(Camera.created_at.asc()).all()


def get_camera(db: Session, camera_id: str) -> Optional[Camera]:
    return db.query(Camera).filter(Camera.id == camera_id).first()


def create_camera(db: Session, payload: CameraCreate) -> Camera:
    settings = get_settings()

    camera_id = payload.id or f"{_slugify(payload.name)}_{secrets.token_hex(2)}"
    if get_camera(db, camera_id) is not None:
        raise ValueError(f"Camera ID '{camera_id}' already exists")

    ftp_username = payload.ftp_username or camera_id
    existing_user = db.query(Camera).filter(Camera.ftp_username == ftp_username).first()
    if existing_user is not None:
        raise ValueError(f"FTP username '{ftp_username}' already exists")

    raw_pw = payload.ftp_password or secrets.token_urlsafe(12)
    raw_tok = secrets.token_urlsafe(24)

    camera = Camera(
        id=camera_id,
        name=payload.name,
        location=payload.location,
        ftp_username=ftp_username,
        ftp_password=encrypt_secret(raw_pw),
        ingest_token=encrypt_secret(raw_tok),
        is_active=payload.is_active,
        confidence_threshold=payload.confidence_threshold,
        cooldown_seconds=payload.cooldown_seconds,
        heartbeat_enabled=payload.heartbeat_enabled,
        offline_timeout_minutes=payload.offline_timeout_minutes,
        fall_detection_enabled=payload.fall_detection_enabled,
        auto_enhance_low_light=payload.auto_enhance_low_light,
        tracked_classes_json=json.dumps(payload.tracked_classes or ["person"]),
        package_watch_enabled=payload.package_watch_enabled,
    )
    db.add(camera)
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")

    (settings.ftp_root_dir / camera.id).mkdir(parents=True, exist_ok=True)
    return camera


def update_camera(db: Session, camera: Camera, payload: CameraUpdate) -> Camera:
    update_data = payload.model_dump(exclude_unset=True)
    if "ftp_password" in update_data and update_data["ftp_password"]:
        update_data["ftp_password"] = encrypt_secret(update_data["ftp_password"])
    if "tracked_classes" in update_data and update_data["tracked_classes"] is not None:
        camera.tracked_classes_json = json.dumps(update_data.pop("tracked_classes"))
    for field, value in update_data.items():
        setattr(camera, field, value)
    db.add(camera)
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")
    return camera


def rotate_camera_credentials(
    db: Session, camera: Camera, rotate_ftp: bool = True, rotate_token: bool = True
) -> Camera:
    if rotate_ftp:
        camera.ftp_password = encrypt_secret(secrets.token_urlsafe(12))
    if rotate_token:
        camera.ingest_token = encrypt_secret(secrets.token_urlsafe(24))
    db.add(camera)
    db.commit()
    db.refresh(camera)
    return camera


def update_camera_roi(db: Session, camera: Camera, polygons: List[ROIPolygon]) -> Camera:
    camera.roi_polygons_json = json.dumps([p.model_dump(mode="json") for p in polygons])
    db.add(camera)
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")
    return camera


def delete_camera(db: Session, camera: Camera) -> None:
    db.delete(camera)
    db.commit()
    get_hot_cache().invalidate("cameras")

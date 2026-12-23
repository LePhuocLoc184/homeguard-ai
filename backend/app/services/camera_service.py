"""Camera CRUD service, ROI helpers, and connection metadata (with RBAC masking)."""

import json
import re
import secrets
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Camera
from app.schemas import CameraCreate, CameraResponse, CameraUpdate, ConnectionInfo, ROIPolygon


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip().lower()).strip("_-")
    return slug[:48] or "cam"


def to_storage_url(file_path: Optional[str]) -> Optional[str]:
    if not file_path:
        return None
    normalized = file_path.replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    if not normalized.startswith("/"):
        normalized = "/" + normalized
    return normalized


def build_connection_info(camera: Camera) -> ConnectionInfo:
    settings = get_settings()
    base_url = settings.public_base_url.rstrip("/")
    return ConnectionInfo(
        ftp_host=settings.ftp_public_host,
        ftp_port=settings.ftp_port,
        ftp_username=camera.ftp_username,
        ftp_password=camera.ftp_password,
        ftp_directory="/",
        http_ingest_url=f"{base_url}/api/ingest/{camera.id}",
        ingest_token=camera.ingest_token or "",
    )


def parse_roi_polygons(raw_json: Optional[str]) -> List[ROIPolygon]:
    if not raw_json:
        return []
    try:
        items = json.loads(raw_json)
        return [ROIPolygon(**item) for item in items]
    except (ValueError, TypeError):
        return []


def to_camera_response(camera: Camera, include_secrets: bool = True) -> CameraResponse:
    """Convert a Camera ORM instance to API response (masks credentials for viewers)."""
    return CameraResponse(
        id=camera.id,
        name=camera.name,
        location=camera.location,
        ftp_username=camera.ftp_username if include_secrets else None,
        ftp_password=camera.ftp_password if include_secrets else None,
        is_active=camera.is_active,
        confidence_threshold=camera.confidence_threshold,
        cooldown_seconds=camera.cooldown_seconds,
        heartbeat_enabled=camera.heartbeat_enabled,
        offline_timeout_minutes=camera.offline_timeout_minutes,
        fall_detection_enabled=camera.fall_detection_enabled,
        roi_polygons=parse_roi_polygons(camera.roi_polygons_json),
        last_seen_at=camera.last_seen_at,
        is_offline=camera.is_offline,
        snoozed_until=camera.snoozed_until,
        last_alert_at=camera.last_alert_at,
        last_snapshot_at=camera.last_snapshot_at,
        last_snapshot_url=to_storage_url(camera.last_snapshot_path),
        created_at=camera.created_at,
        updated_at=camera.updated_at,
        connection_info=build_connection_info(camera) if include_secrets else None,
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
    existing_user = (
        db.query(Camera).filter(Camera.ftp_username == ftp_username).first()
    )
    if existing_user is not None:
        raise ValueError(f"FTP username '{ftp_username}' already exists")

    ftp_password = payload.ftp_password or secrets.token_urlsafe(12)
    ingest_token = secrets.token_urlsafe(24)

    camera = Camera(
        id=camera_id,
        name=payload.name,
        location=payload.location,
        ftp_username=ftp_username,
        ftp_password=ftp_password,
        ingest_token=ingest_token,
        is_active=payload.is_active,
        confidence_threshold=payload.confidence_threshold,
        cooldown_seconds=payload.cooldown_seconds,
        heartbeat_enabled=payload.heartbeat_enabled,
        offline_timeout_minutes=payload.offline_timeout_minutes,
        fall_detection_enabled=payload.fall_detection_enabled,
    )
    db.add(camera)
    db.commit()
    db.refresh(camera)

    (settings.ftp_root_dir / camera.id).mkdir(parents=True, exist_ok=True)
    return camera


def update_camera(db: Session, camera: Camera, payload: CameraUpdate) -> Camera:
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(camera, field, value)
    db.add(camera)
    db.commit()
    db.refresh(camera)
    return camera


def rotate_camera_credentials(
    db: Session, camera: Camera, rotate_ftp: bool = True, rotate_token: bool = True
) -> Camera:
    if rotate_ftp:
        camera.ftp_password = secrets.token_urlsafe(12)
    if rotate_token:
        camera.ingest_token = secrets.token_urlsafe(24)
    db.add(camera)
    db.commit()
    db.refresh(camera)
    return camera


def update_camera_roi(db: Session, camera: Camera, polygons: List[ROIPolygon]) -> Camera:
    camera.roi_polygons_json = json.dumps([p.model_dump() for p in polygons])
    db.add(camera)
    db.commit()
    db.refresh(camera)
    return camera


def delete_camera(db: Session, camera: Camera) -> None:
    db.delete(camera)
    db.commit()

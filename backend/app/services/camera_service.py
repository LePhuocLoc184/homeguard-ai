"""Camera CRUD service, Zone Studio helpers, encrypted secrets & Sudo masking."""

import json
import re
import secrets
import shutil
import string
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2
from sqlalchemy.orm import Session

from app.ai_pipeline.tamper_detector import (
    compute_edge_signature,
    compute_sharpness,
    compute_tiny_gray,
)
from app.config import PROJECT_ROOT, get_settings
from app.models import Camera, Event
from app.schemas import (
    CameraCreate,
    CameraDiagnosticsResponse,
    CameraHeatmapResponse,
    CameraResponse,
    CameraScheduleRule,
    CameraUpdate,
    ConnectionInfo,
    ROIPolygon,
)
from app.services.auth_service import sign_media_url
from app.services.cache_service import get_hot_cache
from app.services.crypto_service import decrypt_secret, encrypt_secret
from app.services.rule_engine import evaluate_camera_schedule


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


def generate_friendly_ftp_password(length: int = 14) -> str:
    """Generate an alphanumeric [A-Za-z0-9] password safe for legacy IP camera FTP forms."""
    alphabet = string.ascii_letters + string.digits
    safe_len = max(12, min(16, length))
    return "".join(secrets.choice(alphabet) for _ in range(safe_len))


def build_connection_info(camera: Camera, secrets_unlocked: bool = False) -> ConnectionInfo:
    settings = get_settings()
    base_url = settings.public_base_url.rstrip("/")
    raw_pw = decrypt_secret(camera.ftp_password) if secrets_unlocked else "••••••••••••"
    raw_tok = decrypt_secret(camera.ingest_token) if secrets_unlocked else "••••••••••••"
    ftp_host_clean = (settings.ftp_public_host or "").strip().lower()
    is_local_ftp = ftp_host_clean in {"", "localhost", "127.0.0.1", "0.0.0.0"}
    return ConnectionInfo(
        ftp_host=settings.ftp_public_host,
        ftp_port=settings.ftp_port,
        ftp_passive_ports=f"{settings.ftp_passive_ports_start}-{settings.ftp_passive_ports_end}",
        ftp_public_host_is_local=is_local_ftp,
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


def parse_camera_schedule(raw_json: Optional[str]) -> List[CameraScheduleRule]:
    if not raw_json:
        return []
    try:
        items = json.loads(raw_json)
        return [CameraScheduleRule(**item) for item in items] if isinstance(items, list) else []
    except (ValueError, TypeError):
        return []


def to_camera_response(
    camera: Camera, include_secrets: bool = True, secrets_unlocked: bool = False
) -> CameraResponse:
    snap_path = storage_url_to_path(camera.last_snapshot_path)
    snap_url = (
        sign_media_url(to_storage_url(camera.last_snapshot_path))
        if (snap_path is not None and snap_path.is_file())
        else None
    )
    has_ref = bool(camera.tamper_reference_path and Path(camera.tamper_reference_path).is_file())
    return CameraResponse(
        id=camera.id,
        name=camera.name,
        location=camera.location,
        group_name=camera.group_name or "",
        sort_order=int(camera.sort_order or 0),
        alert_override_note=camera.alert_override_note or "",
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
        frame_diff_enabled=bool(camera.frame_diff_enabled),
        frame_diff_threshold=float(camera.frame_diff_threshold or 0.8),
        min_ingest_interval_ms=int(camera.min_ingest_interval_ms or 300),
        tamper_enabled=bool(camera.tamper_enabled),
        tamper_baseline_sharpness=camera.tamper_baseline_sharpness,
        has_reference_frame=has_ref,
        skipped_static_frames=int(camera.skipped_static_frames or 0),
        skipped_illumination_frames=int(getattr(camera, "skipped_illumination_frames", 0) or 0),
        dropped_rate_limit_count=int(camera.dropped_rate_limit_count or 0),
        package_state=camera.package_state or "none",
        package_since_at=camera.package_since_at,
        roi_polygons=parse_roi_polygons(camera.roi_polygons_json),
        camera_schedule=parse_camera_schedule(camera.camera_schedule_json),
        clock_drift_seconds=camera.clock_drift_seconds,
        last_seen_at=camera.last_seen_at,
        is_offline=camera.is_offline,
        snoozed_until=camera.snoozed_until,
        maintenance_until=camera.maintenance_until,
        maintenance_note=camera.maintenance_note or "",
        last_alert_at=camera.last_alert_at,
        last_snapshot_at=camera.last_snapshot_at,
        last_snapshot_url=snap_url,
        connection_mode=camera.connection_mode or "ftp",
        last_ingest_status=camera.last_ingest_status or "never",
        last_ingest_detail=camera.last_ingest_detail or "",
        last_file_name=camera.last_file_name or "",
        last_connection_test_at=camera.last_connection_test_at,
        ignored_non_image_count=int(camera.ignored_non_image_count or 0),
        rejected_corrupt_count=int(camera.rejected_corrupt_count or 0),
        rejected_bad_token_count=int(camera.rejected_bad_token_count or 0),
        created_at=camera.created_at,
        updated_at=camera.updated_at,
        connection_info=(
            build_connection_info(camera, secrets_unlocked=secrets_unlocked)
            if include_secrets
            else None
        ),
    )


def list_cameras(db: Session) -> List[Camera]:
    return db.query(Camera).order_by(Camera.sort_order.asc(), Camera.created_at.asc()).all()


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

    raw_pw = payload.ftp_password or generate_friendly_ftp_password(14)
    raw_tok = secrets.token_urlsafe(24)

    camera = Camera(
        id=camera_id,
        name=payload.name,
        location=payload.location,
        group_name=payload.group_name.strip(),
        sort_order=payload.sort_order,
        alert_override_note=payload.alert_override_note.strip(),
        connection_mode=payload.connection_mode or "ftp",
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
        frame_diff_enabled=payload.frame_diff_enabled,
        frame_diff_threshold=payload.frame_diff_threshold,
        min_ingest_interval_ms=payload.min_ingest_interval_ms,
        tamper_enabled=payload.tamper_enabled,
        camera_schedule_json=json.dumps(
            [r.model_dump(mode="json") for r in (payload.camera_schedule or [])]
        ),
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
    if "camera_schedule" in update_data and update_data["camera_schedule"] is not None:
        camera.camera_schedule_json = json.dumps(
            [
                r.model_dump(mode="json") if hasattr(r, "model_dump") else r
                for r in update_data.pop("camera_schedule")
            ]
        )
    if "group_name" in update_data and update_data["group_name"] is not None:
        update_data["group_name"] = str(update_data["group_name"]).strip()
    if "alert_override_note" in update_data and update_data["alert_override_note"] is not None:
        update_data["alert_override_note"] = str(update_data["alert_override_note"]).strip()
    for field, value in update_data.items():
        setattr(camera, field, value)
    db.add(camera)
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")
    return camera


def rotate_camera_credentials(
    db: Session,
    camera: Camera,
    rotate_ftp: bool = True,
    rotate_token: bool = True,
    friendly_ftp: bool = True,
) -> Camera:
    if rotate_ftp:
        new_pw = (
            generate_friendly_ftp_password(14)
            if friendly_ftp
            else secrets.token_urlsafe(12)
        )
        camera.ftp_password = encrypt_secret(new_pw)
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


def set_camera_reference_frame(db: Session, camera: Camera) -> Camera:
    """Calibrate baseline sharpness & edge map from the camera's latest raw/annotated snapshot."""
    latest_ev = (
        db.query(Event)
        .filter(Event.camera_id == camera.id, Event.deleted_at.is_(None))
        .order_by(Event.created_at.desc())
        .first()
    )
    src_path: Optional[Path] = None
    if latest_ev and latest_ev.raw_image_path and Path(latest_ev.raw_image_path).is_file():
        src_path = Path(latest_ev.raw_image_path)
    elif camera.last_snapshot_path and Path(camera.last_snapshot_path).is_file():
        src_path = Path(camera.last_snapshot_path)

    if src_path is None:
        raise ValueError("Camera chưa có ảnh chụp gần nhất để đặt làm góc chuẩn.")

    img = cv2.imread(str(src_path))
    if img is None or img.size == 0:
        raise ValueError("Không đọc được ảnh gần nhất của camera.")

    settings = get_settings()
    ref_dir = settings.storage_dir / "references"
    ref_dir.mkdir(parents=True, exist_ok=True)
    ref_path = ref_dir / f"{camera.id}_ref.jpg"
    shutil.copy2(src_path, ref_path)

    sharpness = compute_sharpness(img)
    gray_small = compute_tiny_gray(img)
    edge_sig = compute_edge_signature(gray_small)

    camera.tamper_reference_path = str(ref_path)
    camera.tamper_baseline_sharpness = sharpness
    db.add(camera)
    db.commit()
    db.refresh(camera)

    rt = get_hot_cache().get_camera_runtime(camera.id)
    rt.ref_edge_map = edge_sig
    rt.ref_edge_path = str(ref_path)
    rt.tamper_occluded_streak = 0
    rt.tamper_blur_streak = 0
    get_hot_cache().invalidate("cameras")
    return camera


def get_camera_diagnostics(db: Session, camera: Camera) -> CameraDiagnosticsResponse:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=7)
    events = (
        db.query(Event.is_false_positive)
        .filter(
            Event.camera_id == camera.id,
            Event.deleted_at.is_(None),
            Event.created_at >= cutoff,
        )
        .all()
    )
    total_7d = len(events)
    fp_7d = sum(1 for (fp,) in events if fp)
    fp_rate = round((fp_7d / total_7d) * 100.0, 1) if total_7d > 0 else 0.0

    sched = evaluate_camera_schedule(camera.camera_schedule_json, now, settings.timezone)
    rt = get_hot_cache().get_camera_runtime(camera.id)
    avg_lat = (
        round(sum(rt.ai_latencies_ms) / len(rt.ai_latencies_ms), 1)
        if rt.ai_latencies_ms
        else 0.0
    )
    has_ref = bool(camera.tamper_reference_path and Path(camera.tamper_reference_path).is_file())
    return CameraDiagnosticsResponse(
        camera_id=camera.id,
        camera_name=camera.name,
        last_seen_at=camera.last_seen_at,
        last_ingest_status=camera.last_ingest_status or "never",
        last_ingest_detail=camera.last_ingest_detail or "",
        last_file_name=camera.last_file_name or "",
        last_connection_test_at=camera.last_connection_test_at,
        ignored_non_image_count=int(camera.ignored_non_image_count or 0),
        rejected_corrupt_count=int(camera.rejected_corrupt_count or 0),
        rejected_bad_token_count=int(camera.rejected_bad_token_count or 0),
        skipped_static_frames=int(camera.skipped_static_frames or 0),
        skipped_illumination_frames=int(getattr(camera, "skipped_illumination_frames", 0) or 0),
        dropped_rate_limit_count=int(camera.dropped_rate_limit_count or 0),
        tamper_baseline_sharpness=camera.tamper_baseline_sharpness,
        has_reference_frame=has_ref,
        total_events_7d=total_7d,
        false_positive_rate_7d=fp_rate,
        active_schedule_rule=sched.rule_name,
        avg_ai_latency_ms=avg_lat,
        package_state=camera.package_state or "none",
        package_since_at=camera.package_since_at,
    )


def compute_camera_heatmap(db: Session, camera: Camera, days: int = 7) -> CameraHeatmapResponse:
    cols, rows = 32, 18
    cache = get_hot_cache()
    cached = cache.get_heatmap(camera.id, days, ttl_s=300.0)
    if cached is not None:
        return CameraHeatmapResponse(**cached)

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    ev_rows = (
        db.query(Event.detections_json, Event.raw_image_path)
        .filter(
            Event.camera_id == camera.id,
            Event.deleted_at.is_(None),
            Event.is_false_positive.is_(False),
            Event.created_at >= cutoff,
        )
        .order_by(Event.created_at.desc())
        .limit(1500)
        .all()
    )

    grid: List[List[int]] = [[0] * cols for _ in range(rows)]
    total_points = 0
    img_size_cache: Dict[str, tuple[int, int]] = {}

    for det_raw, raw_path in ev_rows:
        try:
            dets = json.loads(det_raw or "[]")
        except (ValueError, TypeError):
            continue
        if not dets:
            continue

        # Infer frame dimensions safely once per unique path or fallback to 1280x720/640x480
        w, h = 1280, 720
        if raw_path and raw_path in img_size_cache:
            w, h = img_size_cache[raw_path]
        elif raw_path and Path(raw_path).is_file():
            try:
                from PIL import Image
                with Image.open(raw_path) as im:
                    w, h = im.size
                img_size_cache[raw_path] = (w, h)
            except Exception:
                pass
        else:
            # Estimate min bounds from max coordinates when raw file was purged
            max_x = max((float(d.get("bbox", [0, 0, 0, 0])[2]) for d in dets if len(d.get("bbox", [])) == 4), default=640.0)
            max_y = max((float(d.get("bbox", [0, 0, 0, 0])[3]) for d in dets if len(d.get("bbox", [])) == 4), default=480.0)
            w = 1280 if max_x > 640 else 640
            h = 720 if max_y > 480 else 480

        for d in dets:
            bbox = d.get("bbox")
            if not isinstance(bbox, list) or len(bbox) != 4:
                continue
            cx = max(0.0, min(0.999, ((float(bbox[0]) + float(bbox[2])) * 0.5) / max(w, 1)))
            cy = max(0.0, min(0.999, ((float(bbox[1]) + float(bbox[3])) * 0.5) / max(h, 1)))
            col = min(cols - 1, int(cx * cols))
            row = min(rows - 1, int(cy * rows))
            grid[row][col] += 1
            total_points += 1

    max_cell = max((val for r in grid for val in r), default=0)
    norm_grid: List[List[float]] = [
        [round(val / max_cell, 3) if max_cell > 0 else 0.0 for val in r]
        for r in grid
    ]

    payload = {
        "camera_id": camera.id,
        "days": days,
        "cols": cols,
        "rows": rows,
        "total_points": total_points,
        "grid": norm_grid,
    }
    cache.set_heatmap(camera.id, days, payload)
    return CameraHeatmapResponse(**payload)

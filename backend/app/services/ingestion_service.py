"""Unified snapshot ingestion pipeline (Phase 1-5 Pro Edition):
- Filename sanitization, magic-byte & decompression-bomb guards, EXIF Clock Drift check
- Privacy Mask + Adaptive Low-Light CLAHE/Gamma + 2-Pass Multi-Class YOLO + TTA Face ID
- Burst Grouping (best-face selection + Multi-Frame Vision LLM)
- Vehicle crop & License Plate Hint, Package Watch, Dwell-Time Loitering
"""

import io
import json
import logging
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

import cv2
from PIL import Image
from sqlalchemy.orm import Session

from app.ai_pipeline import get_ai_pipeline
from app.ai_pipeline.interfaces import PipelineContext
from app.ai_pipeline.vision_llm import get_vision_llm_service
from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, SystemState
from app.services.camera_service import parse_tracked_classes, to_storage_url
from app.services.rule_engine import evaluate_alert
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
LEVEL_PRIORITY = {"GREEN": 1, "YELLOW": 2, "RED": 3}


def _sanitize_filename(filename: str) -> str:
    cleaned = (filename or "snapshot.jpg").replace("\x00", "")
    cleaned = Path(cleaned).name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", cleaned).strip("._")
    return cleaned or "snapshot.jpg"


def _validate_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported image extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
        )
    return ext


def _validate_image_bytes_and_exif(
    image_bytes: bytes, now_utc: datetime
) -> Tuple[str, Optional[int]]:
    """Verify magic bytes, upload size, pixel limit, and extract EXIF clock drift seconds."""
    settings = get_settings()
    if not image_bytes:
        raise ValueError("Uploaded image file is empty")

    max_bytes = max(settings.max_upload_mb, 1) * 1024 * 1024
    if len(image_bytes) > max_bytes:
        raise ValueError(f"File exceeds maximum size of {settings.max_upload_mb}MB")

    is_jpeg = image_bytes.startswith(b"\xff\xd8\xff")
    is_png = image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    is_webp = (
        len(image_bytes) >= 12
        and image_bytes[:4] == b"RIFF"
        and image_bytes[8:12] == b"WEBP"
    )
    if not (is_jpeg or is_png or is_webp):
        raise ValueError("Invalid image signature (only genuine JPEG, PNG, WEBP allowed)")

    drift_seconds: Optional[int] = None
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            w, h = img.size
            if (w * h) > settings.max_image_pixels:
                raise ValueError("Image pixel dimensions exceed safety limit")
            if is_jpeg:
                try:
                    exif = img.getexif()
                    # Tag 36867 = DateTimeOriginal, 306 = DateTime
                    dt_str = exif.get(36867) or exif.get(306)
                    if dt_str and isinstance(dt_str, str):
                        cam_local = datetime.strptime(
                            dt_str.strip()[:19], "%Y:%m:%d %H:%M:%S"
                        ).replace(tzinfo=ZoneInfo(settings.timezone))
                        drift_seconds = int((cam_local.astimezone(timezone.utc) - now_utc).total_seconds())
                except Exception as exc:
                    logger.debug("Skipped malformed EXIF timestamp: %s", exc)
            img.verify()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Corrupted or unsafe image file: {exc}") from exc

    ext = ".png" if is_png else (".webp" if is_webp else ".jpg")
    return ext, drift_seconds


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _save_vehicle_crop(
    raw_path: Path, camera_id: str, vehicle_boxes: list[list[float]]
) -> Optional[str]:
    if not vehicle_boxes:
        return None
    img = cv2.imread(str(raw_path))
    if img is None or img.size == 0:
        return None
    h, w = img.shape[:2]
    # Pick largest vehicle box
    best = max(vehicle_boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
    bw, bh = best[2] - best[0], best[3] - best[1]
    x1 = max(0, int(round(best[0] - 0.08 * bw)))
    y1 = max(0, int(round(best[1] - 0.08 * bh)))
    x2 = min(w, int(round(best[2] + 0.08 * bw)))
    y2 = min(h, int(round(best[3] + 0.08 * bh)))
    crop = img[y1:y2, x1:x2]
    if crop.size == 0:
        return None

    settings = get_settings()
    veh_dir = settings.vehicles_dir / camera_id
    veh_dir.mkdir(parents=True, exist_ok=True)
    veh_path = veh_dir / f"{raw_path.stem}_veh.jpg"
    cv2.imwrite(str(veh_path), crop)
    return str(veh_path)


def process_snapshot_bytes(
    db: Session,
    camera_id: str,
    image_bytes: bytes,
    original_filename: str,
    source: str = "http",
) -> Tuple[str, str, Optional[Event]]:
    safe_name = _sanitize_filename(original_filename)
    _validate_extension(safe_name)
    now = datetime.now(timezone.utc)
    ext, drift_sec = _validate_image_bytes_and_exif(image_bytes, now)

    settings = get_settings()
    stamp = now.strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]

    raw_dir = settings.snapshots_dir / camera_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{stamp}_{token}{ext}"
    raw_path.write_bytes(image_bytes)

    return _execute_pipeline(
        db=db,
        camera_id=camera_id,
        raw_path=raw_path,
        source=source,
        now=now,
        drift_seconds=drift_sec,
    )


def process_snapshot_file(
    camera_id: str,
    ftp_file_path: Path,
    source: str = "ftp",
) -> Tuple[str, str, Optional[int]]:
    safe_name = _sanitize_filename(ftp_file_path.name)
    _validate_extension(safe_name)
    now = datetime.now(timezone.utc)

    try:
        raw_bytes = ftp_file_path.read_bytes()
        ext, drift_sec = _validate_image_bytes_and_exif(raw_bytes, now)
    except Exception:
        ftp_file_path.unlink(missing_ok=True)
        raise

    settings = get_settings()
    stamp = now.strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]

    raw_dir = settings.snapshots_dir / camera_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{stamp}_{token}{ext}"

    shutil.move(str(ftp_file_path), str(raw_path))

    with db_session() as db:
        status, message, event = _execute_pipeline(
            db=db,
            camera_id=camera_id,
            raw_path=raw_path,
            source=source,
            now=now,
            drift_seconds=drift_sec,
        )
        return status, message, (event.id if event else None)


def _execute_pipeline(
    db: Session,
    camera_id: str,
    raw_path: Path,
    source: str,
    now: datetime,
    drift_seconds: Optional[int] = None,
) -> Tuple[str, str, Optional[Event]]:
    camera = db.query(Camera).filter(Camera.id == camera_id).first()
    if camera is None:
        raw_path.unlink(missing_ok=True)
        raise LookupError(f"Camera '{camera_id}' not found")

    was_offline = camera.is_offline
    camera.last_seen_at = now
    camera.is_offline = False
    camera.offline_alerted_at = None
    if drift_seconds is not None:
        camera.clock_drift_seconds = drift_seconds

    if was_offline:
        get_telegram_service().send_text_sync(
            f"[ONLINE] Camera '{camera.name}' ({camera.id}) đã kết nối lại."
        )

    if not camera.is_active:
        db.add(camera)
        db.commit()
        raw_path.unlink(missing_ok=True)
        get_sse_hub().publish_threadsafe(
            "camera_updated", {"camera_id": camera.id, "is_offline": False}
        )
        return "skipped", f"Camera '{camera.name}' is disabled", None

    settings = get_settings()
    state = db.query(SystemState).filter(SystemState.id == 1).first()
    if state is None:
        state = SystemState(
            id=1,
            house_mode=settings.default_house_mode,
            face_match_threshold=settings.face_match_threshold,
            updated_by="system",
        )
        db.add(state)
        db.flush()

    house_mode = state.house_mode
    try:
        roi_polygons = json.loads(camera.roi_polygons_json or "[]")
    except (ValueError, TypeError):
        roi_polygons = []

    annotated_dir = settings.snapshots_dir / camera_id / "annotated"
    annotated_path = annotated_dir / f"{raw_path.stem}.jpg"
    thumb_dir = settings.snapshots_dir / camera_id / "thumb"
    thumb_placeholder = thumb_dir / f"{raw_path.stem}.webp"

    context = PipelineContext(
        camera_id=camera.id,
        camera_name=camera.name,
        house_mode=house_mode,
        confidence_threshold=camera.confidence_threshold,
        raw_image_path=raw_path,
        annotated_image_path=annotated_path,
        thumbnail_path=thumb_placeholder,
        source=source,
        timestamp=now,
        roi_polygons=roi_polygons,
        face_match_threshold=state.face_match_threshold,
        face_ambiguity_margin=state.face_ambiguity_margin,
        anti_spoof_enabled=bool(state.anti_spoof_enabled),
        auto_enhance_low_light=bool(camera.auto_enhance_low_light),
        yolo_model_variant=state.yolo_model_variant or settings.yolo_model_variant,
        tracked_classes=parse_tracked_classes(camera.tracked_classes_json),
        package_watch_enabled=bool(camera.package_watch_enabled),
    )

    try:
        result = get_ai_pipeline().run(context)
    except ValueError as exc:
        raw_path.unlink(missing_ok=True)
        logger.warning("Corrupted snapshot from %s: %s", camera_id, exc)
        raise

    # Phase 5: Dwell-Time / Loitering tracking
    loitering_detected = False
    loiter_thresh = state.loitering_threshold_seconds or settings.loitering_threshold_seconds
    if result.person_count > 0:
        if (
            camera.last_person_seen_at is not None
            and (now - _ensure_utc(camera.last_person_seen_at)).total_seconds() <= 60.0
        ):
            start_dt = _ensure_utc(camera.last_person_seen_start_at or camera.last_person_seen_at)
            camera.last_person_seen_start_at = start_dt
            dwell_sec = (now - start_dt).total_seconds()
            if house_mode in {"away", "night"} and dwell_sec >= loiter_thresh:
                loitering_detected = True
        else:
            camera.last_person_seen_start_at = now
        camera.last_person_seen_at = now

    alert_level, should_notify, reason = evaluate_alert(
        house_mode=house_mode,
        person_count=result.person_count,
        camera=camera,
        now=now,
        face_trust_level=result.alert_override,
        zone_priority_override=result.zone_priority_override,
        notify_on_green=result.notify_on_green,
        system_maintenance_until=state.maintenance_until,
        system_maintenance_note=state.maintenance_note or "",
    )

    if loitering_detected and alert_level != "GREEN":
        alert_level = "RED"
        reason = f"Cảnh báo lảng vảng > {loiter_thresh}s tại {camera.name}"

    # Burst Grouping check
    burst_cutoff = now - timedelta(seconds=max(settings.burst_window_seconds, 0))
    recent_burst_event: Optional[Event] = None
    if settings.burst_window_seconds > 0:
        recent_burst_event = (
            db.query(Event)
            .filter(
                Event.camera_id == camera.id,
                Event.created_at >= burst_cutoff,
                Event.deleted_at.is_(None),
            )
            .order_by(Event.created_at.desc())
            .first()
        )

    has_vehicle = len(result.vehicle_boxes) > 0
    veh_crop_path = (
        _save_vehicle_crop(raw_path, camera.id, result.vehicle_boxes)
        if (has_vehicle and alert_level in {"RED", "YELLOW"})
        else None
    )

    # Vision LLM (single or Multi-Frame Burst stitching when 2nd frame arrives)
    vision_analysis = None
    event_fall_hit = False
    is_fall_alert = False
    should_call_vision = result.person_count > 0 and (
        camera.fall_detection_enabled
        or alert_level == "RED"
        or (alert_level == "YELLOW" and state.vision_enable_on_yellow)
    )

    extra_frames = None
    bypass_vision_cd = False
    if recent_burst_event is not None:
        first_raw = Path(recent_burst_event.raw_image_path)
        if first_raw.is_file() and first_raw != raw_path:
            extra_frames = [first_raw, raw_path]
        if recent_burst_event.ai_description and "[Multi-Frame]" not in (recent_burst_event.notes or ""):
            if camera.fall_detection_enabled or alert_level == "RED":
                bypass_vision_cd = True
            else:
                should_call_vision = False
        elif recent_burst_event.ai_description:
            should_call_vision = False

    if should_call_vision:
        vision_analysis = get_vision_llm_service().analyze_event_snapshot(
            db=db,
            state=state,
            camera=camera,
            image_path=raw_path,
            person_count=result.person_count,
            house_mode=house_mode,
            now=now,
            extra_frame_paths=extra_frames,
            has_vehicle=has_vehicle,
            bypass_cooldown=bypass_vision_cd,
        )

    if (
        vision_analysis is not None
        and camera.fall_detection_enabled
        and vision_analysis.fall_detected
        and vision_analysis.fall_confidence >= settings.fall_alert_min_confidence
    ):
        event_fall_hit = True
        alert_level = "RED"
        reason = f"CẢNH BÁO NGHI VẤN TÉ NGÃ ({vision_analysis.fall_confidence:.0%})"
        snoozed = (
            camera.snoozed_until is not None
            and now < _ensure_utc(camera.snoozed_until)
        )
        maint_active = (
            (camera.maintenance_until is not None and now < _ensure_utc(camera.maintenance_until))
            or (state.maintenance_until is not None and now < _ensure_utc(state.maintenance_until))
        )
        fall_cd_ok = (
            camera.last_fall_alert_at is None
            or (now - _ensure_utc(camera.last_fall_alert_at)).total_seconds() >= settings.fall_cooldown_seconds
        )
        if not snoozed and not maint_active and fall_cd_ok:
            should_notify = True
            is_fall_alert = True
            camera.last_fall_alert_at = now

    notes_parts = [reason] + result.notes
    if extra_frames and vision_analysis:
        notes_parts.append("[Multi-Frame]")
    notes = "; ".join(part for part in notes_parts if part)

    camera.last_snapshot_at = now
    camera.last_snapshot_path = str(annotated_path)

    # Package Watch friendly notification (even when person is non-threatening)
    if result.package_detected and recent_burst_event is None:
        get_telegram_service().send_text_sync(
            f"📦 [PACKAGE WATCH] Có khả năng giao hàng / mang kiện hàng trước '{camera.name}'."
        )

    # Merge into existing Burst Group
    if recent_burst_event is not None:
        if not recent_burst_event.burst_group_id:
            recent_burst_event.burst_group_id = f"burst_{recent_burst_event.id}"

        try:
            frames = json.loads(recent_burst_event.burst_frames_json or "[]")
        except (ValueError, TypeError):
            frames = []

        if not frames:
            prev_faces = json.loads(recent_burst_event.matched_faces_json or "[]")
            prev_q = max((float(mf.get("quality") or 0.0) for mf in prev_faces), default=0.0)
            frames.append(
                {
                    "created_at": recent_burst_event.created_at.isoformat(),
                    "person_count": recent_burst_event.person_count,
                    "face_quality": prev_q,
                    "raw_image_url": to_storage_url(recent_burst_event.raw_image_path),
                    "annotated_image_url": to_storage_url(recent_burst_event.annotated_image_path),
                    "thumbnail_url": to_storage_url(recent_burst_event.thumbnail_path),
                    "matched_faces": prev_faces,
                }
            )

        frames.append(
            {
                "created_at": now.isoformat(),
                "person_count": result.person_count,
                "face_quality": result.best_face_quality,
                "raw_image_url": to_storage_url(str(raw_path)),
                "annotated_image_url": to_storage_url(str(annotated_path)),
                "thumbnail_url": to_storage_url(str(result.thumbnail_path)) if result.thumbnail_path else None,
                "matched_faces": result.matched_faces,
            }
        )
        recent_burst_event.burst_frames_json = json.dumps(frames)

        # Pick best frame by highest face quality or higher alert priority
        prev_best_q = max((float(f.get("face_quality") or 0.0) for f in frames[:-1]), default=0.0)
        prev_prio = LEVEL_PRIORITY.get(recent_burst_event.alert_level, 1)
        curr_prio = LEVEL_PRIORITY.get(alert_level, 1)

        if curr_prio > prev_prio or result.best_face_quality > prev_best_q:
            recent_burst_event.alert_level = (
                alert_level if curr_prio >= prev_prio else recent_burst_event.alert_level
            )
            recent_burst_event.person_count = max(recent_burst_event.person_count, result.person_count)
            recent_burst_event.raw_image_path = str(raw_path)
            recent_burst_event.annotated_image_path = str(annotated_path)
            if result.thumbnail_path:
                recent_burst_event.thumbnail_path = str(result.thumbnail_path)
            recent_burst_event.detections_json = json.dumps([d.to_dict() for d in result.detections])
            recent_burst_event.matched_faces_json = json.dumps(result.matched_faces)

        if vision_analysis is not None:
            recent_burst_event.ai_description = vision_analysis.summary_vi
            recent_burst_event.risk_hint = vision_analysis.risk_hint
            recent_burst_event.suspicious_flags_json = json.dumps(vision_analysis.suspicious_flags)
            recent_burst_event.vision_provider = vision_analysis.provider
            recent_burst_event.vision_model = vision_analysis.model
            recent_burst_event.vision_latency_ms = vision_analysis.latency_ms
            if vision_analysis.vehicle_info_vi:
                recent_burst_event.vehicle_info_vi = vision_analysis.vehicle_info_vi
            if vision_analysis.plate_hint:
                recent_burst_event.plate_hint = vision_analysis.plate_hint
            if extra_frames and "[Multi-Frame]" not in recent_burst_event.notes:
                recent_burst_event.notes = f"{recent_burst_event.notes}; [Multi-Frame]"

        if veh_crop_path and not recent_burst_event.vehicle_crop_path:
            recent_burst_event.vehicle_crop_path = veh_crop_path
        if loitering_detected:
            recent_burst_event.loitering_detected = True
        if result.package_detected:
            recent_burst_event.package_detected = True
        if event_fall_hit and not recent_burst_event.fall_detected:
            recent_burst_event.fall_detected = True
            recent_burst_event.fall_confidence = vision_analysis.fall_confidence if vision_analysis else None
            recent_burst_event.fall_reason_vi = vision_analysis.fall_reason_vi if vision_analysis else None

        db.add(camera)
        db.add(recent_burst_event)
        db.commit()
        db.refresh(recent_burst_event)

        get_sse_hub().publish_threadsafe(
            "new_event",
            {
                "event_id": recent_burst_event.id,
                "camera_id": camera.id,
                "camera_name": camera.name,
                "alert_level": recent_burst_event.alert_level,
                "person_count": recent_burst_event.person_count,
                "burst_count": len(frames),
                "fall_detected": recent_burst_event.fall_detected,
                "loitering_detected": recent_burst_event.loitering_detected,
            },
        )
        return "processed", f"Gom vào sự kiện #{recent_burst_event.id} (Burst {len(frames)} ảnh)", recent_burst_event

    # New standalone event
    suspicious_flags = list(vision_analysis.suspicious_flags) if vision_analysis else []
    if loitering_detected and "loitering_near_entry" not in suspicious_flags:
        suspicious_flags.append("loitering_near_entry")

    event = Event(
        camera_id=camera.id,
        created_at=now,
        house_mode=house_mode,
        alert_level=alert_level,
        person_count=result.person_count,
        detections_json=json.dumps([d.to_dict() for d in result.detections]),
        matched_faces_json=json.dumps(result.matched_faces),
        raw_image_path=str(raw_path),
        annotated_image_path=str(annotated_path),
        thumbnail_path=str(result.thumbnail_path) if result.thumbnail_path else None,
        telegram_sent=False,
        ai_description=vision_analysis.summary_vi if vision_analysis else "",
        risk_hint=vision_analysis.risk_hint if vision_analysis else None,
        fall_detected=event_fall_hit,
        fall_confidence=(vision_analysis.fall_confidence if vision_analysis and event_fall_hit else (vision_analysis.fall_confidence if vision_analysis else None)),
        fall_reason_vi=vision_analysis.fall_reason_vi if vision_analysis else None,
        vision_provider=vision_analysis.provider if vision_analysis else None,
        vision_model=vision_analysis.model if vision_analysis else None,
        vision_latency_ms=vision_analysis.latency_ms if vision_analysis else None,
        suspicious_flags_json=json.dumps(suspicious_flags),
        enhanced_applied=result.enhanced_applied,
        detected_classes_json=json.dumps(result.detected_classes),
        vehicle_crop_path=veh_crop_path,
        vehicle_info_vi=vision_analysis.vehicle_info_vi if vision_analysis else None,
        plate_hint=vision_analysis.plate_hint if vision_analysis else None,
        loitering_detected=loitering_detected,
        package_detected=result.package_detected,
        source=source,
        notes=notes,
    )
    db.add(camera)
    db.add(event)
    db.flush()

    if should_notify:
        telegram_sent = get_telegram_service().send_alert_sync(
            event_id=event.id,
            camera_name=camera.name,
            camera_id=camera.id,
            alert_level=alert_level,
            person_count=result.person_count,
            house_mode=house_mode,
            timestamp=now,
            annotated_image_path=annotated_path,
            notes=notes,
            ai_description=event.ai_description,
            is_fall_alert=is_fall_alert,
            fall_reason=event.fall_reason_vi or "",
            suspicious_flags=suspicious_flags,
        )
        event.telegram_sent = telegram_sent
        if not is_fall_alert:
            camera.last_alert_at = now

    db.commit()
    db.refresh(event)

    get_sse_hub().publish_threadsafe(
        "new_event",
        {
            "event_id": event.id,
            "camera_id": camera.id,
            "camera_name": camera.name,
            "alert_level": event.alert_level,
            "person_count": event.person_count,
            "fall_detected": event.fall_detected,
            "loitering_detected": event.loitering_detected,
            "package_detected": event.package_detected,
            "suspicious_flags": suspicious_flags,
        },
    )

    return "processed", reason, event

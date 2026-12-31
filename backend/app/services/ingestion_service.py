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
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

import cv2
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from app.ai_pipeline import get_ai_pipeline
from app.ai_pipeline.interfaces import PipelineContext
from app.ai_pipeline.offline_inference import run_smart_offline_inference
from app.ai_pipeline.reid_appearance import extract_appearance_signature
from app.ai_pipeline.image_enhancer import apply_privacy_masks
from app.ai_pipeline.tamper_detector import (
    TamperResult,
    compute_edge_signature,
    compute_tiny_gray,
    detect_tamper,
    evaluate_frame_diff,
    evaluate_illumination_jump,
)
from app.ai_pipeline.vision_llm import get_vision_llm_service
from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, SystemState
from app.services.ai_feedback_service import get_camera_feedback_context
from app.services.cache_service import get_hot_cache
from app.services.presence_service import get_presence_manager
from app.services.camera_service import (
    parse_tracked_classes,
    to_storage_url,
)
from app.services.rule_engine import (
    compute_offline_risk_and_behavior,
    evaluate_alert,
    evaluate_camera_schedule,
    get_mode_profile,
)
from app.services.sse_service import get_sse_hub
from app.services.notification_service import create_notification
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".jfif"}
LEVEL_PRIORITY = {"GREEN": 1, "YELLOW": 2, "RED": 3}


class CorruptImageError(ValueError):
    """Raised when an uploaded image fails signature or pixel decoding."""


def record_camera_connection_event(
    db: Session,
    camera_id: str,
    *,
    status: str,
    detail: str = "",
    file_name: str = "",
    source: str = "http",
    increment_field: Optional[str] = None,
    emit_sse: bool = True,
) -> None:
    """Persist connection/ingest telemetry and broadcast SSE update to Connection Wizard."""
    camera = db.query(Camera).filter(Camera.id == camera_id).first()
    if camera is None:
        return
    now = datetime.now(timezone.utc)
    camera.last_ingest_status = (status or "unknown")[:32]
    camera.last_ingest_detail = (detail or "")[:256]
    if file_name:
        clean_display = Path(str(file_name).replace("\x00", "")).name[:180]
        camera.last_file_name = clean_display
    camera.last_connection_test_at = now
    if status in {"ok", "ftp_test_ok", "non_image_ignored"}:
        camera.last_seen_at = now
        camera.is_offline = False
        camera.offline_alerted_at = None
    if increment_field in {
        "ignored_non_image_count",
        "rejected_corrupt_count",
        "rejected_bad_token_count",
    }:
        current_val = int(getattr(camera, increment_field) or 0)
        setattr(camera, increment_field, current_val + 1)
    db.add(camera)
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")
    if emit_sse:
        get_sse_hub().publish_threadsafe(
            "camera_connection_event",
            {
                "camera_id": camera.id,
                "camera_name": camera.name,
                "status": camera.last_ingest_status,
                "detail": camera.last_ingest_detail,
                "file_name": camera.last_file_name,
                "source": source,
                "timestamp": now.isoformat(),
                "ignored_non_image_count": int(camera.ignored_non_image_count or 0),
                "rejected_corrupt_count": int(camera.rejected_corrupt_count or 0),
                "rejected_bad_token_count": int(camera.rejected_bad_token_count or 0),
            },
        )


def _sanitize_filename(filename: str) -> str:
    cleaned = (filename or "snapshot.jpg").replace("\x00", "")
    cleaned = Path(cleaned).name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", cleaned).strip("._")
    return cleaned or "snapshot.jpg"


def _validate_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext and ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported image extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
        )
    return ext


def _validate_image_bytes_and_exif(
    image_bytes: bytes, now_utc: datetime
) -> Tuple[bytes, str, Optional[int]]:
    """Verify magic bytes, pixel integrity, EXIF orientation & clock drift, and normalize BMP->JPEG."""
    settings = get_settings()
    if not image_bytes:
        raise CorruptImageError("Uploaded image file is empty")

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
    is_bmp = image_bytes.startswith(b"BM")
    if not (is_jpeg or is_png or is_webp or is_bmp):
        raise CorruptImageError(
            "Invalid image signature (only genuine JPEG, PNG, WEBP, BMP allowed)"
        )

    drift_seconds: Optional[int] = None
    out_bytes = image_bytes
    ext = ".png" if is_png else (".webp" if is_webp else ".jpg")
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            w, h = img.size
            if (w * h) > settings.max_image_pixels:
                raise ValueError("Image pixel dimensions exceed safety limit")
            exif_orientation = 1
            try:
                exif = img.getexif()
                if exif:
                    exif_orientation = int(exif.get(274) or 1)
                    if is_jpeg:
                        # Tag 36867 = DateTimeOriginal, 306 = DateTime
                        dt_str = exif.get(36867) or exif.get(306)
                        if dt_str and isinstance(dt_str, str):
                            cam_local = datetime.strptime(
                                dt_str.strip()[:19], "%Y:%m:%d %H:%M:%S"
                            ).replace(tzinfo=ZoneInfo(settings.timezone))
                            drift_seconds = int(
                                (cam_local.astimezone(timezone.utc) - now_utc).total_seconds()
                            )
            except Exception as exc:
                logger.debug("Skipped malformed EXIF metadata: %s", exc)

            # Force full pixel decode so truncated JPEGs/PNGs are caught safely
            img.load()

            if is_bmp or exif_orientation not in (1, 0):
                normalized = ImageOps.exif_transpose(img)
                buf = io.BytesIO()
                if is_bmp or is_jpeg:
                    if normalized.mode not in ("RGB", "L"):
                        normalized = normalized.convert("RGB")
                    normalized.save(buf, format="JPEG", quality=92)
                    ext = ".jpg"
                elif is_png:
                    normalized.save(buf, format="PNG")
                    ext = ".png"
                else:
                    normalized.save(buf, format="WEBP", quality=90)
                    ext = ".webp"
                out_bytes = buf.getvalue()
    except ValueError:
        raise
    except Exception as exc:
        raise CorruptImageError(f"Corrupted or truncated image file: {exc}") from exc

    return out_bytes, ext, drift_seconds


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
    force_analyze: bool = False,
) -> Tuple[str, str, Optional[Event]]:
    safe_name = _sanitize_filename(original_filename)
    now = datetime.now(timezone.utc)
    try:
        _validate_extension(safe_name)
        clean_bytes, ext, drift_sec = _validate_image_bytes_and_exif(image_bytes, now)
    except CorruptImageError as exc:
        record_camera_connection_event(
            db,
            camera_id,
            status="corrupt_image",
            detail=str(exc),
            file_name=original_filename or safe_name,
            source=source,
            increment_field="rejected_corrupt_count",
        )
        raise

    settings = get_settings()
    stamp = now.strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]

    raw_dir = settings.snapshots_dir / camera_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{stamp}_{token}{ext}"
    raw_path.write_bytes(clean_bytes)

    return _execute_pipeline(
        db=db,
        camera_id=camera_id,
        raw_path=raw_path,
        source=source,
        now=now,
        drift_seconds=drift_sec,
        force_analyze=force_analyze,
        original_file_name=original_filename or safe_name,
    )


def process_snapshot_file(
    camera_id: str,
    ftp_file_path: Path,
    source: str = "ftp",
) -> Tuple[str, str, Optional[int]]:
    safe_name = _sanitize_filename(ftp_file_path.name)
    now = datetime.now(timezone.utc)

    try:
        _validate_extension(safe_name)
        raw_bytes = ftp_file_path.read_bytes()
        clean_bytes, ext, drift_sec = _validate_image_bytes_and_exif(raw_bytes, now)
    except CorruptImageError as exc:
        ftp_file_path.unlink(missing_ok=True)
        with db_session() as err_db:
            record_camera_connection_event(
                err_db,
                camera_id,
                status="corrupt_image",
                detail=str(exc),
                file_name=ftp_file_path.name,
                source=source,
                increment_field="rejected_corrupt_count",
            )
        raise
    except Exception:
        ftp_file_path.unlink(missing_ok=True)
        raise

    settings = get_settings()
    stamp = now.strftime("%Y%m%d_%H%M%S")
    token = uuid.uuid4().hex[:8]

    raw_dir = settings.snapshots_dir / camera_id / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    raw_path = raw_dir / f"{stamp}_{token}{ext}"

    raw_path.write_bytes(clean_bytes)
    ftp_file_path.unlink(missing_ok=True)

    with db_session() as db:
        status, message, event = _execute_pipeline(
            db=db,
            camera_id=camera_id,
            raw_path=raw_path,
            source=source,
            now=now,
            drift_seconds=drift_sec,
            original_file_name=ftp_file_path.name,
        )
        return status, message, (event.id if event else None)


def _execute_pipeline(
    db: Session,
    camera_id: str,
    raw_path: Path,
    source: str,
    now: datetime,
    drift_seconds: Optional[int] = None,
    force_analyze: bool = False,
    original_file_name: Optional[str] = None,
) -> Tuple[str, str, Optional[Event]]:
    camera = db.query(Camera).filter(Camera.id == camera_id).first()
    if camera is None:
        raw_path.unlink(missing_ok=True)
        raise LookupError(f"Camera '{camera_id}' not found")

    display_file = Path(str(original_file_name or raw_path.name)).name[:180]
    was_offline = camera.is_offline
    camera.last_seen_at = now
    camera.is_offline = False
    camera.offline_alerted_at = None
    camera.last_ingest_status = "ok"
    camera.last_ingest_detail = f"Nhận ảnh {display_file} qua {source.upper()}"[:256]
    camera.last_file_name = display_file
    camera.last_connection_test_at = now
    if drift_seconds is not None:
        camera.clock_drift_seconds = drift_seconds

    if was_offline:
        get_telegram_service().send_text_sync(
            f"[ONLINE] Camera '{camera.name}' ({camera.id}) đã kết nối lại."
        )
        create_notification(
            db,
            category="offline",
            severity="green",
            title=f"Camera kết nối lại: {camera.name}",
            body=f"Camera '{camera.name}' đã hoạt động bình thường trở lại.",
            camera_id=camera.id,
            deep_link="/?tab=cameras",
            actions=[],
        )

    get_sse_hub().publish_threadsafe(
        "camera_connection_event",
        {
            "camera_id": camera.id,
            "camera_name": camera.name,
            "status": "ok",
            "detail": camera.last_ingest_detail,
            "file_name": camera.last_file_name,
            "source": source,
            "timestamp": now.isoformat(),
            "ignored_non_image_count": int(camera.ignored_non_image_count or 0),
            "rejected_corrupt_count": int(camera.rejected_corrupt_count or 0),
            "rejected_bad_token_count": int(camera.rejected_bad_token_count or 0),
        },
    )

    if not camera.is_active:
        db.add(camera)
        db.commit()
        get_hot_cache().invalidate("cameras")
        raw_path.unlink(missing_ok=True)
        get_sse_hub().publish_threadsafe(
            "camera_updated", {"camera_id": camera.id, "is_offline": False}
        )
        return "skipped", f"Camera '{camera.name}' is disabled", None

    cache = get_hot_cache()
    runtime = cache.get_camera_runtime(camera.id)
    now_mono = time.monotonic()

    # Wave 2: Per-camera ingest storm rate limit
    if (
        not force_analyze
        and camera.min_ingest_interval_ms
        and camera.min_ingest_interval_ms > 0
        and runtime.last_ingest_mono > 0
        and (now_mono - runtime.last_ingest_mono) * 1000.0 < float(camera.min_ingest_interval_ms)
    ):
        camera.dropped_rate_limit_count = (camera.dropped_rate_limit_count or 0) + 1
        db.add(camera)
        db.commit()
        raw_path.unlink(missing_ok=True)
        return (
            "rate_limited",
            f"Bỏ qua ảnh gửi quá nhanh (<{camera.min_ingest_interval_ms}ms)",
            None,
        )
    runtime.last_ingest_mono = now_mono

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

    img_bgr = cv2.imread(str(raw_path))
    if img_bgr is None or img_bgr.size == 0:
        raw_path.unlink(missing_ok=True)
        record_camera_connection_event(
            db,
            camera_id,
            status="corrupt_image",
            detail=f"OpenCV không giải mã được ảnh {display_file}",
            file_name=display_file,
            source=source,
            increment_field="rejected_corrupt_count",
        )
        raise CorruptImageError(f"Unable to decode snapshot image: {raw_path.name}")

    # Apply Privacy Masks immediately before tamper/frame-diff/AI and persist masked raw file
    if roi_polygons:
        img_bgr, masked_zones = apply_privacy_masks(img_bgr, roi_polygons)
        if masked_zones > 0:
            cv2.imwrite(str(raw_path), img_bgr)

    gray_small = compute_tiny_gray(img_bgr)

    # Wave 2: Camera Tamper Detection BEFORE static frame-diff skip
    tamper_res = TamperResult()
    if camera.tamper_enabled:
        ref_path_str = camera.tamper_reference_path or ""
        if ref_path_str:
            if runtime.ref_edge_map is None or runtime.ref_edge_path != ref_path_str:
                ref_p = Path(ref_path_str)
                if ref_p.is_file():
                    ref_bgr = cv2.imread(str(ref_p))
                    if ref_bgr is not None and ref_bgr.size > 0:
                        runtime.ref_edge_map = compute_edge_signature(compute_tiny_gray(ref_bgr))
                        runtime.ref_edge_path = ref_path_str
        else:
            runtime.ref_edge_map = None
            runtime.ref_edge_path = ""

        tamper_res = detect_tamper(
            image_bgr=img_bgr,
            gray_small=gray_small,
            baseline_sharpness=camera.tamper_baseline_sharpness,
            ref_edge_map=runtime.ref_edge_map,
            occluded_streak=runtime.tamper_occluded_streak,
            blur_streak=runtime.tamper_blur_streak,
        )
        runtime.tamper_occluded_streak = tamper_res.occluded_streak
        runtime.tamper_blur_streak = tamper_res.blur_streak
    else:
        runtime.tamper_occluded_streak = 0
        runtime.tamper_blur_streak = 0

    # Phase 8 Tier 1: Illumination Guard (skip global IR switch / floodlight / headlight flash with stable edges)
    if (
        not force_analyze
        and not tamper_res.flags
        and runtime.last_thumb_gray is not None
    ):
        is_illum, illum_reason = evaluate_illumination_jump(
            prev_gray=runtime.last_thumb_gray,
            curr_gray=gray_small,
            roi_polygons=roi_polygons,
        )
        if is_illum:
            runtime.last_thumb_gray = gray_small
            camera.skipped_illumination_frames = int(getattr(camera, "skipped_illumination_frames", 0) or 0) + 1
            db.add(camera)
            db.commit()
            raw_path.unlink(missing_ok=True)
            return ("skipped_illumination", illum_reason, None)

    # Wave 2: Static Scene Frame-Diff Skip (bypassed on force_analyze or active tamper alert)
    if (
        camera.frame_diff_enabled
        and not force_analyze
        and not tamper_res.flags
        and runtime.last_thumb_gray is not None
    ):
        is_static, diff_pct = evaluate_frame_diff(
            prev_gray=runtime.last_thumb_gray,
            curr_gray=gray_small,
            roi_polygons=roi_polygons,
            threshold_pct=float(camera.frame_diff_threshold or 0.8),
        )
        if is_static:
            camera.skipped_static_frames = (camera.skipped_static_frames or 0) + 1
            db.add(camera)
            db.commit()
            raw_path.unlink(missing_ok=True)
            return (
                "skipped_static",
                f"Khung hình tĩnh (thay đổi {diff_pct:.2f}% < {camera.frame_diff_threshold}%)",
                None,
            )

    runtime.last_thumb_gray = gray_small

    # Wave 2: Per-camera time schedule overrides (VN +07:00)
    sched_match = evaluate_camera_schedule(
        camera.camera_schedule_json, now, settings.timezone
    )
    effective_conf = (
        float(sched_match.conf_override)
        if (sched_match.rule_name and sched_match.conf_override is not None)
        else camera.confidence_threshold
    )
    effective_fall_enabled = (
        bool(sched_match.fall_override)
        if (sched_match.rule_name and sched_match.fall_override is not None)
        else bool(camera.fall_detection_enabled)
    )

    annotated_dir = settings.snapshots_dir / camera_id / "annotated"
    annotated_path = annotated_dir / f"{raw_path.stem}.jpg"
    thumb_dir = settings.snapshots_dir / camera_id / "thumb"
    thumb_placeholder = thumb_dir / f"{raw_path.stem}.webp"

    prev_centroids = (
        list(runtime.prev_centroids)
        if (runtime.prev_centroids and (time.monotonic() - runtime.prev_centroids_mono) <= 15.0)
        else []
    )

    context = PipelineContext(
        camera_id=camera.id,
        camera_name=camera.name,
        house_mode=house_mode,
        confidence_threshold=effective_conf,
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
        fall_detection_enabled=effective_fall_enabled,
        prev_centroids=prev_centroids,
    )

    t0 = time.perf_counter()
    try:
        result = get_ai_pipeline().run(context)
    except ValueError as exc:
        raw_path.unlink(missing_ok=True)
        logger.warning("Corrupted snapshot from %s: %s", camera_id, exc)
        raise
    finally:
        ai_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        runtime.ai_latencies_ms.append(ai_ms)
        if len(runtime.ai_latencies_ms) > 50:
            runtime.ai_latencies_ms = runtime.ai_latencies_ms[-50:]
        cache.record_ai_latency(ai_ms)

    runtime.prev_centroids = list(result.curr_centroids)
    runtime.prev_centroids_mono = time.monotonic()

    # Phase 8 Tier 1: Multi-Frame IoU Tracker & Ghost Filter + Multi-Frame Pose Streak
    ih, iw = img_bgr.shape[:2]
    transient_single_frame, track_dwell_s = cache.update_camera_tracks(
        camera_id=camera.id,
        detections=result.detections,
        img_w=iw,
        img_h=ih,
        confidence_threshold=effective_conf,
    )
    if effective_fall_enabled and result.pose_fall_score is not None and result.pose_fall_score >= 0.78:
        runtime.pose_high_streak += 1
    else:
        runtime.pose_high_streak = 0
    pose_fall_confirmed = bool(
        effective_fall_enabled
        and result.pose_fall_score is not None
        and (runtime.pose_high_streak >= 2 or result.pose_fall_score >= 0.88)
    )

    # Wave 2: Stateful Package Watch transitions
    package_missing_alert = False
    package_transition_note = ""
    has_green_face = result.alert_override == "GREEN" or any(
        mf.get("trust_level") == "GREEN" for mf in result.matched_faces
    )
    if camera.package_watch_enabled:
        if result.package_detected:
            if camera.package_state in (None, "", "none", "picked_up", "missing_alert"):
                camera.package_state = "present"
                camera.package_since_at = now
                package_transition_note = "Phát hiện kiện hàng mới trước cửa"
        else:
            if camera.package_state == "present" and camera.package_since_at is not None:
                held_sec = (now - _ensure_utc(camera.package_since_at)).total_seconds()
                if held_sec >= 10.0:
                    if has_green_face:
                        camera.package_state = "picked_up"
                        package_transition_note = "Người nhà đã nhận kiện hàng"
                    else:
                        camera.package_state = "missing_alert"
                        package_missing_alert = True
                        package_transition_note = (
                            "CẢNH BÁO: Kiện hàng biến mất nhưng không khớp người nhà!"
                        )

    # Phase 5 + Wave 3: Dwell-Time / Loitering tracking with Mode Profile
    mode_profile = get_mode_profile(state, house_mode)
    loitering_detected = False
    loiter_thresh = int(
        mode_profile.get("loitering_threshold_seconds")
        or state.loitering_threshold_seconds
        or settings.loitering_threshold_seconds
    )
    if result.person_count > 0:
        if (
            camera.last_person_seen_at is not None
            and (now - _ensure_utc(camera.last_person_seen_at)).total_seconds() <= 60.0
        ):
            start_dt = _ensure_utc(camera.last_person_seen_start_at or camera.last_person_seen_at)
            camera.last_person_seen_start_at = start_dt
            dwell_sec = max((now - start_dt).total_seconds(), track_dwell_s)
            if house_mode in {"away", "night", "vacation"} and dwell_sec >= loiter_thresh:
                loitering_detected = True
        else:
            camera.last_person_seen_start_at = now
            if house_mode in {"away", "night", "vacation"} and track_dwell_s >= loiter_thresh:
                loitering_detected = True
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
        mode_profile=mode_profile,
    )

    if loitering_detected and alert_level != "GREEN":
        alert_level = "RED"
        reason = f"Cảnh báo lảng vảng > {loiter_thresh}s tại {camera.name}"

    if sched_match.rule_name and sched_match.notify_level_min:
        if sched_match.notify_level_min == "NONE":
            should_notify = False
            reason = f"{reason}; Lịch riêng ({sched_match.rule_name}) tắt thông báo"
        elif (
            sched_match.notify_level_min in LEVEL_PRIORITY
            and LEVEL_PRIORITY.get(alert_level, 1) < LEVEL_PRIORITY[sched_match.notify_level_min]
        ):
            should_notify = False
            reason = f"{reason}; Lịch riêng ({sched_match.rule_name}) chỉ báo từ mức {sched_match.notify_level_min}"

    snoozed = (
        camera.snoozed_until is not None
        and now < _ensure_utc(camera.snoozed_until)
    )
    maint_active = (
        (camera.maintenance_until is not None and now < _ensure_utc(camera.maintenance_until))
        or (state.maintenance_until is not None and now < _ensure_utc(state.maintenance_until))
    )

    if package_missing_alert:
        alert_level = "RED"
        reason = package_transition_note
        if not snoozed and not maint_active:
            should_notify = True

    if tamper_res.flags:
        alert_level = "RED"
        reason = f"{tamper_res.reason_vi}; {reason}" if reason else tamper_res.reason_vi
        tamper_cd_sec = max(camera.cooldown_seconds, 0)
        tamper_cd_ok = (
            camera.last_tamper_alert_at is None
            or (now - _ensure_utc(camera.last_tamper_alert_at)).total_seconds() >= tamper_cd_sec
        )
        tamper_notify_allowed = bool(mode_profile.get("tamper_alert_enabled", True))
        if tamper_notify_allowed and not snoozed and not maint_active and tamper_cd_ok:
            should_notify = True
            camera.last_tamper_alert_at = now
        get_sse_hub().publish_threadsafe(
            "tamper_alert",
            {
                "camera_id": camera.id,
                "camera_name": camera.name,
                "flags": tamper_res.flags,
                "reason_vi": tamper_res.reason_vi,
            },
        )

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

    if (
        transient_single_frame
        and alert_level != "GREEN"
        and result.zone_priority_override != "RED"
        and not tamper_res.flags
        and not package_missing_alert
        and not pose_fall_confirmed
    ):
        should_notify = False
        reason = f"{reason}; Lọc bóng ma 1 frame (IoU Tracker)"

    event_fall_hit = False
    is_fall_alert = False
    if pose_fall_confirmed:
        event_fall_hit = True
        alert_level = "RED"
        reason = f"TÉ NGÃ (Offline Pose {result.pose_fall_score:.0%})"
        fall_cd_ok = (
            camera.last_fall_alert_at is None
            or (now - _ensure_utc(camera.last_fall_alert_at)).total_seconds() >= settings.fall_cooldown_seconds
        )
        if not snoozed and not maint_active and fall_cd_ok:
            should_notify = True
            is_fall_alert = True
            camera.last_fall_alert_at = now

    # Active Presence Session & Smart Cooldown (anti-spam during continuous activity + safety bypass)
    known_face_names = [
        str(mf.get("name"))
        for mf in result.matched_faces
        if isinstance(mf, dict) and mf.get("name") and mf.get("trust_level") in {"GREEN", "YELLOW"}
    ]
    has_unknown_face = result.person_count > len(known_face_names)
    presence_decision = get_presence_manager().evaluate(
        camera_id=camera.id,
        now=now,
        house_mode=house_mode,
        person_count=result.person_count,
        known_face_names=known_face_names,
        has_unknown=has_unknown_face,
        roi_zones_hit=result.roi_zones_hit,
        zone_priority_override=result.zone_priority_override,
        fall_detected=event_fall_hit,
        tamper_detected=bool(tamper_res.flags),
        package_missing=package_missing_alert,
        alert_level=alert_level,
        force_analyze=force_analyze,
    )
    presence_context_payload = {
        "state": presence_decision.session_state,
        "action": presence_decision.action,
        "dwell_seconds": round(presence_decision.dwell_seconds, 1),
        "summary_tag_vi": presence_decision.summary_tag_vi,
        "bypass_reasons": list(presence_decision.bypass_reasons),
        "frame_updates": presence_decision.frame_updates,
    }

    if presence_decision.loitering_escalated and alert_level != "GREEN":
        loitering_detected = True
        alert_level = "RED"
        reason = f"Cảnh báo lảng vảng ({presence_decision.summary_tag_vi}) tại {camera.name}"

    if presence_decision.action == "bypass_escalate":
        # Safety bypass breaks out of active cooldown immediately into a fresh alert event
        recent_burst_event = None
        if not snoozed and not maint_active and (
            event_fall_hit
            or bool(tamper_res.flags)
            or package_missing_alert
            or alert_level in {"YELLOW", "RED"}
        ):
            should_notify = True
    elif presence_decision.action in {"merge_suppress", "merge_realert"}:
        if recent_burst_event is None and presence_decision.active_event_id is not None:
            active_ev = (
                db.query(Event)
                .filter(
                    Event.id == presence_decision.active_event_id,
                    Event.camera_id == camera.id,
                    Event.deleted_at.is_(None),
                )
                .first()
            )
            if active_ev is not None:
                recent_burst_event = active_ev
        if presence_decision.is_suppressed:
            should_notify = False
        elif presence_decision.action == "merge_realert" and not snoozed and not maint_active and alert_level in {"YELLOW", "RED"}:
            should_notify = True

    # Pre-resolve Incident ID & Cross-Camera HSV Re-ID (>= 0.72) BEFORE LLM Cascade so Dedup works
    incident_id: Optional[str] = (
        recent_burst_event.incident_id if (recent_burst_event and recent_burst_event.incident_id) else None
    )
    if incident_id is None and (alert_level in {"YELLOW", "RED"} or event_fall_hit or bool(tamper_res.flags)):
        inc_cutoff = now - timedelta(minutes=max(1, settings.incident_window_minutes))
        prev_inc_ev = (
            db.query(Event.incident_id)
            .filter(
                Event.deleted_at.is_(None),
                Event.incident_id.is_not(None),
                Event.created_at >= inc_cutoff,
            )
            .order_by(Event.created_at.desc(), Event.id.desc())
            .first()
        )
        if prev_inc_ev and prev_inc_ev[0]:
            incident_id = prev_inc_ev[0]
        else:
            incident_id = f"inc_{now.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"

    reid_match_score: Optional[float] = None
    reid_matched_camera: Optional[str] = None
    person_boxes = [d.bbox for d in result.detections if d.label == "person" and len(d.bbox) == 4]
    if person_boxes and not has_green_face and img_bgr is not None and img_bgr.size > 0:
        primary_pbox = max(person_boxes, key=lambda b: (b[2] - b[0]) * (b[3] - b[1]))
        app_sig = extract_appearance_signature(img_bgr, primary_pbox)
        if app_sig is not None:
            app_vec, app_hw = app_sig
            if incident_id:
                reid_hit = cache.find_cross_camera_reid_match(
                    camera_id=camera.id,
                    vec=app_vec,
                    aspect_hw=app_hw,
                    incident_id=incident_id,
                    ttl_s=600.0,
                )
                if reid_hit is not None and reid_hit[0] >= 0.72:
                    reid_match_score = round(reid_hit[0], 3)
                    reid_matched_camera = reid_hit[1]
            cache.record_person_appearance(
                camera_id=camera.id,
                camera_name=camera.name,
                incident_id=incident_id,
                vec=app_vec,
                aspect_hw=app_hw,
            )

    # Tier 1 Deterministic Offline Risk Score + Smart Offline Inference Engine (zero-token)
    offline_risk_score, offline_behavior_tag, is_ambiguous = compute_offline_risk_and_behavior(
        house_mode=house_mode,
        alert_level=alert_level,
        person_count=result.person_count,
        now_utc=now,
        tz_name=settings.timezone,
        face_trust_level=result.alert_override,
        matched_faces=result.matched_faces,
        zone_priority_override=result.zone_priority_override,
        pose_fall_score=result.pose_fall_score,
        pose_fall_confirmed=pose_fall_confirmed,
        loitering_detected=loitering_detected,
        crossed_in=result.crossed_in,
        crossed_out=result.crossed_out,
        package_detected=result.package_detected,
        package_missing_alert=package_missing_alert,
        tamper_flags=tamper_res.flags,
        spoof_risk_score=result.spoof_risk_score,
        transient_single_frame=transient_single_frame,
        suggested_face_id=result.suggested_face_id,
    )
    camera_fb = get_camera_feedback_context(db, camera.id, now_utc=now)
    smart_offline = run_smart_offline_inference(
        camera_name=camera.name,
        house_mode=house_mode,
        now_utc=now,
        tz_name=settings.timezone,
        detections=result.detections,
        matched_faces=result.matched_faces,
        roi_zones_hit=result.roi_zones_hit,
        zone_priority_override=result.zone_priority_override,
        fall_detected=event_fall_hit,
        pose_fall_score=result.pose_fall_score,
        pose_label=result.pose_label,
        tamper_flags=tamper_res.flags,
        tamper_reason_vi=tamper_res.reason_vi or "",
        package_detected=result.package_detected,
        package_missing_alert=package_missing_alert,
        frame_quality=result.frame_quality,
        burst_count=max(1, presence_decision.frame_updates),
        transient_single_frame=transient_single_frame,
        presence_state=presence_decision.session_state,
        presence_dwell_sec=presence_decision.dwell_seconds,
        loitering_detected=loitering_detected,
        camera_false_alarm_rate=float(camera_fb.get("false_alarm_rate") or 0.0),
        crossed_in=result.crossed_in,
        crossed_out=result.crossed_out,
    )
    # Use frame-quality & feedback-aware risk dampening on non-critical frames
    if not event_fall_hit and not tamper_res.flags and not package_missing_alert and result.zone_priority_override != "RED":
        offline_risk_score = int(round(0.55 * offline_risk_score + 0.45 * smart_offline.risk_score))
        if smart_offline.is_likely_false_alarm and alert_level == "RED" and not loitering_detected:
            alert_level = "YELLOW"
            should_notify = False
            reason = f"{reason}; Hạ mức do ảnh mờ/nhiễu ({result.frame_quality.get('quality_score', 0):.0f}/100)"

    has_vehicle = len(result.vehicle_boxes) > 0
    veh_crop_path = (
        _save_vehicle_crop(raw_path, camera.id, result.vehicle_boxes)
        if (has_vehicle and alert_level in {"RED", "YELLOW"})
        else None
    )

    # Tier 2 Smart LLM Cascade Router + Burst & Incident Dedup
    vision_svc = get_vision_llm_service()
    vision_analysis = None
    inherited_ai_description = ""
    llm_gate_decision = "skipped_no_person"
    profile_vision_on = bool(mode_profile.get("vision_enabled", True))

    extra_frames = None
    bypass_vision_cd = False
    burst_dedup_skip = False
    if recent_burst_event is not None:
        first_raw = Path(recent_burst_event.raw_image_path)
        if first_raw.is_file() and first_raw != raw_path:
            extra_frames = [first_raw, raw_path]
        if recent_burst_event.ai_description and "[Multi-Frame]" not in (recent_burst_event.notes or ""):
            if effective_fall_enabled or alert_level == "RED":
                bypass_vision_cd = True
            else:
                burst_dedup_skip = True
        elif recent_burst_event.ai_description:
            burst_dedup_skip = True

    # Cross-camera Incident Dedup when same Re-ID person (>=0.72) already has LLM description & no new severe behavior
    has_new_severe_behavior = bool(
        result.zone_priority_override == "RED"
        or event_fall_hit
        or (effective_fall_enabled and (result.pose_fall_score or 0.0) >= 0.45)
        or package_missing_alert
        or tamper_res.flags
    )
    incident_dedup_skip = False
    if (
        not burst_dedup_skip
        and settings.vision_llm_dedup_incident
        and incident_id
        and reid_match_score is not None
        and reid_match_score >= 0.72
        and not has_new_severe_behavior
    ):
        prev_llm_ev = (
            db.query(Event)
            .filter(
                Event.incident_id == incident_id,
                Event.deleted_at.is_(None),
                Event.ai_description != "",
            )
            .order_by(Event.created_at.desc(), Event.id.desc())
            .first()
        )
        if prev_llm_ev is not None and prev_llm_ev.ai_description:
            incident_dedup_skip = True
            inherited_ai_description = (
                f"[Kế thừa Re-ID từ {reid_matched_camera}] {prev_llm_ev.ai_description}"
            )[:380]

    if presence_decision.is_suppressed:
        state.llm_skipped_by_dedup = int(getattr(state, "llm_skipped_by_dedup", 0) or 0) + 1
        db.add(state)
        llm_gate_decision = "skipped_presence_cooldown"
    elif burst_dedup_skip or incident_dedup_skip:
        state.llm_skipped_by_dedup = int(getattr(state, "llm_skipped_by_dedup", 0) or 0) + 1
        db.add(state)
        llm_gate_decision = "skipped_dedup"
    elif result.person_count > 0 or package_missing_alert or (has_vehicle and state.vehicle_plate_hint_enabled):
        if not profile_vision_on and not effective_fall_enabled and not presence_decision.is_bypass:
            state.llm_skipped_by_offline_ai = int(getattr(state, "llm_skipped_by_offline_ai", 0) or 0) + 1
            db.add(state)
            llm_gate_decision = "skipped_offline_ai"
        else:
            gate_ok, gate_reason = vision_svc.evaluate_cascade_gate(
                state=state,
                alert_level=alert_level,
                offline_risk_score=offline_risk_score,
                is_ambiguous=is_ambiguous,
                transient_single_frame=transient_single_frame,
                pose_fall_score=result.pose_fall_score,
                pose_fall_confirmed=pose_fall_confirmed,
                fall_enabled=effective_fall_enabled,
                has_vehicle_plate_req=bool(has_vehicle and state.vehicle_plate_hint_enabled),
                package_event=bool(result.package_detected or package_missing_alert),
            )
            llm_gate_decision = gate_reason
            if not gate_ok and not presence_decision.is_bypass:
                if gate_reason == "skipped_offline_ai":
                    state.llm_skipped_by_offline_ai = int(getattr(state, "llm_skipped_by_offline_ai", 0) or 0) + 1
                    db.add(state)
            else:
                vision_analysis = vision_svc.analyze_event_snapshot(
                    db=db,
                    state=state,
                    camera=camera,
                    image_path=raw_path,
                    person_count=result.person_count,
                    house_mode=house_mode,
                    now=now,
                    extra_frame_paths=extra_frames,
                    has_vehicle=has_vehicle,
                    bypass_cooldown=bypass_vision_cd or presence_decision.is_bypass or presence_decision.action == "merge_realert",
                    alert_level=alert_level,
                    detections=result.detections,
                    crossed_in=result.crossed_in,
                    crossed_out=result.crossed_out,
                    pose_fall_score=result.pose_fall_score,
                    pose_label=result.pose_label,
                    offline_risk_score=offline_risk_score,
                    offline_behavior_tag=offline_behavior_tag,
                    matched_faces=result.matched_faces,
                    roi_zones_hit=result.roi_zones_hit,
                    zone_priority_override=result.zone_priority_override,
                    frame_quality=result.frame_quality,
                    presence_context=presence_context_payload,
                    offline_fallback=smart_offline,
                    pose_fall_confirmed=pose_fall_confirmed,
                )
                if vision_analysis is not None:
                    state.llm_called_ambiguous = int(getattr(state, "llm_called_ambiguous", 0) or 0) + 1
                    db.add(state)
                else:
                    llm_gate_decision = "skipped_quota_or_cooldown"

    fall_min_conf = float(
        mode_profile.get("fall_min_confidence") or settings.fall_alert_min_confidence
    )
    if (
        not event_fall_hit
        and vision_analysis is not None
        and effective_fall_enabled
        and vision_analysis.fall_detected
        and vision_analysis.fall_confidence >= fall_min_conf
    ):
        event_fall_hit = True
        alert_level = "RED"
        reason = f"CẢNH BÁO NGHI VẤN TÉ NGÃ ({vision_analysis.fall_confidence:.0%})"
        fall_cd_ok = (
            camera.last_fall_alert_at is None
            or (now - _ensure_utc(camera.last_fall_alert_at)).total_seconds() >= settings.fall_cooldown_seconds
        )
        if not snoozed and not maint_active and fall_cd_ok:
            should_notify = True
            is_fall_alert = True
            camera.last_fall_alert_at = now

    notes_parts = [reason] + result.notes
    if package_transition_note and package_transition_note != reason:
        notes_parts.append(package_transition_note)
    if camera.alert_override_note:
        notes_parts.append(f"[{camera.alert_override_note}]")
    if extra_frames and vision_analysis:
        notes_parts.append("[Multi-Frame]")
    notes = "; ".join(part for part in notes_parts if part)

    camera.last_snapshot_at = now
    camera.last_snapshot_path = str(annotated_path)

    # Package Watch friendly notification (even when person is non-threatening)
    if result.package_detected and recent_burst_event is None and not package_missing_alert:
        get_telegram_service().send_text_sync(
            f"📦 [PACKAGE WATCH] Có khả năng giao hàng / mang kiện hàng trước '{camera.name}'."
        )
        create_notification(
            db,
            category="package",
            severity="info",
            title=f"Phát hiện kiện hàng: {camera.name}",
            body=f"Có khả năng giao hàng hoặc mang kiện hàng trước '{camera.name}'.",
            camera_id=camera.id,
            thumbnail_url=to_storage_url(str(result.thumbnail_path or annotated_path)),
            deep_link="/?tab=timeline",
            actions=["snooze_15m"],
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
        # Keep burst frame metadata compact (max 8 recent entries) during long presence sessions
        if len(frames) > 8:
            frames = [frames[0]] + frames[-7:]
        recent_burst_event.burst_frames_json = json.dumps(frames)

        # Pick best frame by highest face quality or higher alert priority
        prev_best_q = max((float(f.get("face_quality") or 0.0) for f in frames[:-1]), default=0.0)
        prev_prio = LEVEL_PRIORITY.get(recent_burst_event.alert_level, 1)
        curr_prio = LEVEL_PRIORITY.get(alert_level, 1)
        promoted_frame = False

        if curr_prio > prev_prio or result.best_face_quality > prev_best_q:
            promoted_frame = True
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
        elif presence_decision.is_suppressed:
            # Avoid accumulating unused duplicate images on disk during continuous living-room activity
            raw_path.unlink(missing_ok=True)
            annotated_path.unlink(missing_ok=True)
            if result.thumbnail_path:
                result.thumbnail_path.unlink(missing_ok=True)
            # Point last snapshot to the preserved active event's annotated frame
            camera.last_snapshot_path = recent_burst_event.annotated_image_path

        if presence_decision.dwell_seconds >= 20:
            if not vision_analysis and (
                not recent_burst_event.ai_description
                or recent_burst_event.vision_provider in (None, "", "smart_offline", "mock")
            ):
                recent_burst_event.ai_description = smart_offline.summary_vi
                recent_burst_event.scene_reasoning_vi = smart_offline.scene_reasoning_vi
            if presence_decision.summary_tag_vi and presence_decision.summary_tag_vi not in (recent_burst_event.notes or ""):
                recent_burst_event.notes = f"{presence_decision.summary_tag_vi}; {recent_burst_event.notes or ''}"[:480]

        if incident_id and not recent_burst_event.incident_id:
            recent_burst_event.incident_id = incident_id
        recent_burst_event.llm_gate_decision = llm_gate_decision
        if inherited_ai_description and not recent_burst_event.ai_description:
            recent_burst_event.ai_description = inherited_ai_description
        if vision_analysis is None:
            recent_burst_event.risk_score = max(
                int(recent_burst_event.risk_score or 0), int(offline_risk_score)
            )
            if not recent_burst_event.behavior_tag or recent_burst_event.behavior_tag in {"normal", "clear"}:
                recent_burst_event.behavior_tag = offline_behavior_tag
        if result.pose_label:
            recent_burst_event.pose_label = result.pose_label
        if reid_match_score is not None:
            recent_burst_event.reid_match_score = reid_match_score
            recent_burst_event.reid_matched_camera = reid_matched_camera

        if vision_analysis is not None:
            recent_burst_event.ai_description = vision_analysis.summary_vi
            recent_burst_event.risk_hint = vision_analysis.risk_hint
            recent_burst_event.risk_score = vision_analysis.risk_score
            recent_burst_event.behavior_tag = vision_analysis.behavior_tag
            recent_burst_event.scene_reasoning_vi = vision_analysis.scene_reasoning_vi or None
            recent_burst_event.suspicious_flags_json = json.dumps(vision_analysis.suspicious_flags)
            recent_burst_event.vision_provider = vision_analysis.provider
            recent_burst_event.vision_model = vision_analysis.model
            recent_burst_event.vision_latency_ms = vision_analysis.latency_ms
            if "face_concealed" in vision_analysis.suspicious_flags:
                recent_burst_event.suggested_face_id = None
                recent_burst_event.suggested_face_name = None
            if vision_analysis.vehicle_info_vi:
                recent_burst_event.vehicle_info_vi = vision_analysis.vehicle_info_vi
            if vision_analysis.plate_hint:
                recent_burst_event.plate_hint = vision_analysis.plate_hint
            if extra_frames and "[Multi-Frame]" not in recent_burst_event.notes:
                recent_burst_event.notes = f"{recent_burst_event.notes}; [Multi-Frame]"
        if result.pose_fall_score is not None:
            recent_burst_event.pose_fall_score = max(
                float(recent_burst_event.pose_fall_score or 0.0),
                float(result.pose_fall_score),
            )

        if veh_crop_path and not recent_burst_event.vehicle_crop_path:
            recent_burst_event.vehicle_crop_path = veh_crop_path
        if loitering_detected:
            recent_burst_event.loitering_detected = True
        if result.package_detected:
            recent_burst_event.package_detected = True
        if result.crossed_in > 0:
            recent_burst_event.crossed_in = (recent_burst_event.crossed_in or 0) + result.crossed_in
        if result.crossed_out > 0:
            recent_burst_event.crossed_out = (recent_burst_event.crossed_out or 0) + result.crossed_out
        if tamper_res.flags or package_missing_alert:
            try:
                existing_flags = json.loads(recent_burst_event.suspicious_flags_json or "[]")
            except (ValueError, TypeError):
                existing_flags = []
            for f_item in tamper_res.flags:
                if f_item not in existing_flags:
                    existing_flags.append(f_item)
            if package_missing_alert and "package_missing" not in existing_flags:
                existing_flags.append("package_missing")
            recent_burst_event.suspicious_flags_json = json.dumps(existing_flags)
            if tamper_res.flags or package_missing_alert:
                recent_burst_event.alert_level = "RED"
        if event_fall_hit and not recent_burst_event.fall_detected:
            recent_burst_event.fall_detected = True
            recent_burst_event.fall_confidence = vision_analysis.fall_confidence if vision_analysis else None
            recent_burst_event.fall_reason_vi = vision_analysis.fall_reason_vi if vision_analysis else None

        db.add(camera)
        db.add(recent_burst_event)
        db.commit()
        db.refresh(recent_burst_event)
        cache.invalidate("events")

        if tamper_res.flags and should_notify:
            get_telegram_service().send_text_sync(
                f"🚨 [TAMPER] Camera '{camera.name}': {tamper_res.reason_vi}"
            )
            create_notification(
                db,
                category="tamper",
                severity="red",
                title=f"🚨 Cảnh báo phá hoại: {camera.name}",
                body=tamper_res.reason_vi or "Phát hiện dấu hiệu che ống kính / mờ / xê dịch camera.",
                camera_id=camera.id,
                event_id=recent_burst_event.id,
                incident_id=recent_burst_event.incident_id,
                thumbnail_url=to_storage_url(
                    str(recent_burst_event.thumbnail_path or recent_burst_event.annotated_image_path)
                ),
                deep_link=f"/?tab=timeline&eventId={recent_burst_event.id}",
                actions=["ack", "snooze_15m", "mark_fp", "star"],
            )
        elif presence_decision.action == "merge_realert" and should_notify:
            camera.last_alert_at = now
            db.add(camera)
            db.commit()
            n_title = (
                f"⏳ Lảng vảng kéo dài: {camera.name}"
                if loitering_detected
                else f"[{recent_burst_event.alert_level}] Vẫn còn hoạt động tại {camera.name}"
            )
            n_body = (
                recent_burst_event.ai_description
                or presence_decision.summary_tag_vi
                or f"Chế độ {house_mode.upper()}"
            )[:260]
            create_notification(
                db,
                category="alert",
                severity="red" if recent_burst_event.alert_level == "RED" else "yellow",
                title=n_title,
                body=n_body,
                camera_id=camera.id,
                event_id=recent_burst_event.id,
                incident_id=recent_burst_event.incident_id,
                thumbnail_url=to_storage_url(
                    str(recent_burst_event.thumbnail_path or recent_burst_event.annotated_image_path)
                ),
                deep_link=f"/?tab=timeline&eventId={recent_burst_event.id}",
                actions=["ack", "snooze_15m", "mark_fp", "star"],
            )

        if not presence_decision.is_suppressed:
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
                    "crossed_in": recent_burst_event.crossed_in,
                    "crossed_out": recent_burst_event.crossed_out,
                    "package_state": camera.package_state,
                    "incident_id": recent_burst_event.incident_id,
                },
            )
        merge_msg = (
            f"Gộp vào phiên hiện diện #{recent_burst_event.id} ({presence_decision.summary_tag_vi})"
            if presence_decision.is_suppressed
            else f"Gom vào sự kiện #{recent_burst_event.id} (Burst {len(frames)} ảnh)"
        )
        return "processed", merge_msg, recent_burst_event

    # New standalone event
    suspicious_flags = list(vision_analysis.suspicious_flags) if vision_analysis else []
    if loitering_detected and "loitering_near_entry" not in suspicious_flags:
        suspicious_flags.append("loitering_near_entry")
    for f_item in tamper_res.flags:
        if f_item not in suspicious_flags:
            suspicious_flags.append(f_item)
    if package_missing_alert and "package_missing" not in suspicious_flags:
        suspicious_flags.append("package_missing")

    if reid_matched_camera and reid_match_score is not None:
        reid_note = f"Khả năng cùng đối tượng với {reid_matched_camera} ({round(reid_match_score * 100)}%)"
        notes = f"{notes}; {reid_note}" if notes else reid_note

    # Security invariant: NEVER suggest face enrollment when face is concealed or already GREEN
    sug_face_id = result.suggested_face_id
    sug_face_name = result.suggested_face_name
    sug_face_score = result.suggested_face_score
    if "face_concealed" in suspicious_flags or alert_level == "GREEN":
        sug_face_id = None
        sug_face_name = None
        sug_face_score = None

    # Weighted blend of Tier-1 Offline Risk Score & Tier-2 LLM Refined Score (with security floor)
    final_risk_score = offline_risk_score
    if vision_analysis is not None:
        blended = int(round(0.45 * offline_risk_score + 0.55 * vision_analysis.risk_score))
        if "face_concealed" in suspicious_flags or event_fall_hit or (alert_level == "RED" and offline_risk_score >= 78):
            final_risk_score = max(offline_risk_score, blended)
        else:
            final_risk_score = max(0, min(100, blended))
    if event_fall_hit:
        final_risk_score = max(final_risk_score, 92)

    final_btag = offline_behavior_tag
    if vision_analysis is not None and vision_analysis.behavior_tag not in ("", "unknown"):
        final_btag = vision_analysis.behavior_tag
    if event_fall_hit:
        final_btag = "fall_suspected"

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
        ai_description=(
            vision_analysis.summary_vi
            if vision_analysis
            else (inherited_ai_description or smart_offline.summary_vi)
        ),
        risk_hint=vision_analysis.risk_hint if vision_analysis else ("high" if final_risk_score >= 70 else ("medium" if final_risk_score >= 40 else "low")),
        risk_score=final_risk_score,
        behavior_tag=final_btag,
        scene_reasoning_vi=(
            (vision_analysis.scene_reasoning_vi or None)
            if vision_analysis
            else (smart_offline.scene_reasoning_vi or None)
        ),
        pose_fall_score=result.pose_fall_score,
        pose_label=result.pose_label,
        reid_match_score=reid_match_score,
        reid_matched_camera=reid_matched_camera,
        suggested_face_id=sug_face_id,
        suggested_face_name=sug_face_name,
        suggested_face_score=sug_face_score,
        spoof_risk_score=result.spoof_risk_score,
        transient_single_frame=transient_single_frame,
        llm_gate_decision=llm_gate_decision,
        fall_detected=event_fall_hit,
        fall_confidence=(
            vision_analysis.fall_confidence
            if (vision_analysis and event_fall_hit)
            else (result.pose_fall_score if event_fall_hit else (vision_analysis.fall_confidence if vision_analysis else None))
        ),
        fall_reason_vi=(
            vision_analysis.fall_reason_vi
            if (vision_analysis and vision_analysis.fall_reason_vi)
            else ("Tư thế nghi té ngã từ Pose Offline" if event_fall_hit else None)
        ),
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
        crossed_in=result.crossed_in,
        crossed_out=result.crossed_out,
        incident_id=incident_id,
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
            risk_score=event.risk_score,
            behavior_tag=event.behavior_tag or "",
        )
        event.telegram_sent = telegram_sent
        if not is_fall_alert:
            camera.last_alert_at = now

    db.commit()
    db.refresh(event)
    if not force_analyze and presence_decision.session_state == "ACTIVE":
        get_presence_manager().bind_event_id(camera.id, event.id)
    cache.invalidate("events")

    if should_notify:
        n_cat = (
            "fall"
            if is_fall_alert
            else ("tamper" if tamper_res.flags else ("package" if package_missing_alert else "alert"))
        )
        n_sev = (
            "red"
            if (alert_level == "RED" or is_fall_alert)
            else ("yellow" if alert_level == "YELLOW" else "green")
        )
        n_title = (
            f"⚠️ NGHI VẤN TÉ NGÃ — {camera.name}"
            if is_fall_alert
            else (
                f"🚨 Phá hoại camera: {camera.name}"
                if tamper_res.flags
                else (
                    f"📦 Mất kiện hàng: {camera.name}"
                    if package_missing_alert
                    else f"[{alert_level}] {camera.name} ({result.person_count} người)"
                )
            )
        )
        n_body = (event.ai_description or notes or f"Chế độ {house_mode.upper()}")[:260]
        create_notification(
            db,
            category=n_cat,
            severity=n_sev,
            title=n_title,
            body=n_body,
            camera_id=camera.id,
            event_id=event.id,
            incident_id=event.incident_id,
            thumbnail_url=to_storage_url(str(event.thumbnail_path or event.annotated_image_path)),
            deep_link=f"/?tab=timeline&eventId={event.id}",
            actions=["ack", "snooze_15m", "mark_fp", "star"],
        )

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
            "crossed_in": event.crossed_in,
            "crossed_out": event.crossed_out,
            "package_state": camera.package_state,
            "incident_id": event.incident_id,
            "suspicious_flags": suspicious_flags,
        },
    )

    return "processed", reason, event

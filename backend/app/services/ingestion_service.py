"""Unified snapshot ingestion pipeline shared by HTTP and FTP (Phase 1-4)."""

import io
import json
import logging
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Tuple

from PIL import Image
from sqlalchemy.orm import Session

from app.ai_pipeline import get_ai_pipeline
from app.ai_pipeline.interfaces import PipelineContext
from app.ai_pipeline.vision_llm import get_vision_llm_service
from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, SystemState
from app.services.camera_service import to_storage_url
from app.services.rule_engine import evaluate_alert
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
LEVEL_PRIORITY = {"GREEN": 1, "YELLOW": 2, "RED": 3}


def _sanitize_filename(filename: str) -> str:
    """Strip directory traversal components and null bytes from uploaded filename."""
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


def _validate_image_bytes(image_bytes: bytes) -> str:
    """Verify magic bytes, upload size, and decompression bomb pixel limit."""
    settings = get_settings()
    if not image_bytes:
        raise ValueError("Uploaded image file is empty")

    max_bytes = max(settings.max_upload_mb, 1) * 1024 * 1024
    if len(image_bytes) > max_bytes:
        raise ValueError(f"File exceeds maximum size of {settings.max_upload_mb}MB")

    # Magic bytes verification (JPEG, PNG, WEBP)
    is_jpeg = image_bytes.startswith(b"\xff\xd8\xff")
    is_png = image_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    is_webp = len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP"
    if not (is_jpeg or is_png or is_webp):
        raise ValueError("Invalid image signature (only genuine JPEG, PNG, WEBP allowed)")

    # Decompression bomb protection
    Image.MAX_IMAGE_PIXELS = settings.max_image_pixels
    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            w, h = img.size
            if (w * h) > settings.max_image_pixels:
                raise ValueError("Image pixel dimensions exceed safety limit")
            img.verify()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError(f"Corrupted or unsafe image file: {exc}") from exc

    if is_png:
        return ".png"
    if is_webp:
        return ".webp"
    return ".jpg"


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def process_snapshot_bytes(
    db: Session,
    camera_id: str,
    image_bytes: bytes,
    original_filename: str,
    source: str = "http",
) -> Tuple[str, str, Optional[Event]]:
    """Sanitize, validate, and run the AI + Rule Engine + Vision LLM + Telegram pipeline."""
    safe_name = _sanitize_filename(original_filename)
    _validate_extension(safe_name)
    ext = _validate_image_bytes(image_bytes)

    settings = get_settings()
    now = datetime.now(timezone.utc)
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
    )


def process_snapshot_file(
    camera_id: str,
    ftp_file_path: Path,
    source: str = "ftp",
) -> Tuple[str, str, Optional[int]]:
    """Validate an FTP-uploaded file, move to managed storage, and process it."""
    safe_name = _sanitize_filename(ftp_file_path.name)
    _validate_extension(safe_name)

    try:
        raw_bytes = ftp_file_path.read_bytes()
        ext = _validate_image_bytes(raw_bytes)
    except Exception:
        ftp_file_path.unlink(missing_ok=True)
        raise

    settings = get_settings()
    now = datetime.now(timezone.utc)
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
        )
        return status, message, (event.id if event else None)


def _execute_pipeline(
    db: Session,
    camera_id: str,
    raw_path: Path,
    source: str,
    now: datetime,
) -> Tuple[str, str, Optional[Event]]:
    """Run AI detection, rules, burst grouping, Vision LLM, persist Event, and push SSE/Telegram."""
    camera = db.query(Camera).filter(Camera.id == camera_id).first()
    if camera is None:
        raw_path.unlink(missing_ok=True)
        raise LookupError(f"Camera '{camera_id}' not found")

    # F05: Update heartbeat timestamp on every incoming image
    was_offline = camera.is_offline
    camera.last_seen_at = now
    camera.is_offline = False
    camera.offline_alerted_at = None

    if was_offline:
        get_telegram_service().send_text_sync(
            f"[ONLINE] Camera '{camera.name}' ({camera.id}) da ket noi lai."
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
            schedule_notify_telegram=settings.schedule_notify_telegram,
            vision_provider=settings.vision_llm_provider,
            vision_model=settings.vision_llm_model,
            vision_enable_on_yellow=settings.vision_enable_on_yellow,
            daily_digest_enabled=settings.daily_digest_enabled,
            daily_digest_time=settings.daily_digest_time,
            updated_by="system",
        )
        db.add(state)
        db.flush()

    house_mode = state.house_mode
    face_threshold = state.face_match_threshold

    try:
        roi_polygons = json.loads(camera.roi_polygons_json or "[]")
    except (ValueError, TypeError):
        roi_polygons = []

    annotated_dir = settings.snapshots_dir / camera_id / "annotated"
    annotated_path = annotated_dir / f"{raw_path.stem}.jpg"

    context = PipelineContext(
        camera_id=camera.id,
        camera_name=camera.name,
        house_mode=house_mode,
        confidence_threshold=camera.confidence_threshold,
        raw_image_path=raw_path,
        annotated_image_path=annotated_path,
        source=source,
        timestamp=now,
        roi_polygons=roi_polygons,
        face_match_threshold=face_threshold,
    )

    try:
        result = get_ai_pipeline().run(context)
    except ValueError as exc:
        raw_path.unlink(missing_ok=True)
        logger.warning("Corrupted snapshot from %s: %s", camera_id, exc)
        raise

    alert_level, should_notify, reason = evaluate_alert(
        house_mode=house_mode,
        person_count=result.person_count,
        camera=camera,
        now=now,
        face_trust_level=result.alert_override,
        notify_on_green=result.notify_on_green,
    )

    # Phase 4: Burst Grouping check
    burst_cutoff = now - timedelta(seconds=max(settings.burst_window_seconds, 0))
    recent_burst_event: Optional[Event] = None
    if settings.burst_window_seconds > 0:
        recent_burst_event = (
            db.query(Event)
            .filter(Event.camera_id == camera.id, Event.created_at >= burst_cutoff)
            .order_by(Event.created_at.desc())
            .first()
        )

    # Phase 3 & 4: Vision LLM (skip redundant call inside existing burst unless fall enabled & not yet analyzed)
    vision_analysis = None
    is_fall_alert = False
    should_call_vision = result.person_count > 0 and (
        camera.fall_detection_enabled
        or alert_level == "RED"
        or (alert_level == "YELLOW" and state.vision_enable_on_yellow)
    )
    if recent_burst_event is not None and recent_burst_event.ai_description and not camera.fall_detection_enabled:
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
        )

    if (
        vision_analysis is not None
        and camera.fall_detection_enabled
        and vision_analysis.fall_detected
        and vision_analysis.fall_confidence >= settings.fall_alert_min_confidence
    ):
        alert_level = "RED"
        reason = f"CẢNH BÁO NGHI VẤN TÉ NGÃ ({vision_analysis.fall_confidence:.0%})"
        snoozed = (
            camera.snoozed_until is not None
            and now < _ensure_utc(camera.snoozed_until)
        )
        fall_cd_ok = True
        if camera.last_fall_alert_at is not None:
            elapsed_fall = (now - _ensure_utc(camera.last_fall_alert_at)).total_seconds()
            fall_cd_ok = elapsed_fall >= settings.fall_cooldown_seconds

        if not snoozed and fall_cd_ok:
            should_notify = True
            is_fall_alert = True
            camera.last_fall_alert_at = now

    notes_parts = [reason] + result.notes
    notes = "; ".join(part for part in notes_parts if part)

    camera.last_snapshot_at = now
    camera.last_snapshot_path = str(annotated_path)

    # Merge into existing burst event if within BURST_WINDOW_SECONDS
    if recent_burst_event is not None:
        if not recent_burst_event.burst_group_id:
            recent_burst_event.burst_group_id = f"burst_{recent_burst_event.id}"

        try:
            frames = json.loads(recent_burst_event.burst_frames_json or "[]")
        except (ValueError, TypeError):
            frames = []

        if not frames:
            frames.append(
                {
                    "created_at": recent_burst_event.created_at.isoformat(),
                    "person_count": recent_burst_event.person_count,
                    "raw_image_url": to_storage_url(recent_burst_event.raw_image_path),
                    "annotated_image_url": to_storage_url(recent_burst_event.annotated_image_path),
                    "matched_faces": json.loads(recent_burst_event.matched_faces_json or "[]"),
                }
            )

        frames.append(
            {
                "created_at": now.isoformat(),
                "person_count": result.person_count,
                "raw_image_url": to_storage_url(str(raw_path)),
                "annotated_image_url": to_storage_url(str(annotated_path)),
                "matched_faces": result.matched_faces,
            }
        )
        recent_burst_event.burst_frames_json = json.dumps(frames)

        # Promote primary display image/stats if this frame has higher severity or clearer face match
        prev_prio = LEVEL_PRIORITY.get(recent_burst_event.alert_level, 1)
        curr_prio = LEVEL_PRIORITY.get(alert_level, 1)
        has_named_face = any(mf.get("name") for mf in result.matched_faces)
        if curr_prio > prev_prio or (
            curr_prio == prev_prio and (result.person_count > recent_burst_event.person_count or has_named_face)
        ):
            recent_burst_event.alert_level = alert_level
            recent_burst_event.person_count = max(recent_burst_event.person_count, result.person_count)
            recent_burst_event.raw_image_path = str(raw_path)
            recent_burst_event.annotated_image_path = str(annotated_path)
            recent_burst_event.detections_json = json.dumps([d.to_dict() for d in result.detections])
            recent_burst_event.matched_faces_json = json.dumps(result.matched_faces)

        if vision_analysis is not None and not recent_burst_event.ai_description:
            recent_burst_event.ai_description = vision_analysis.summary_vi
            recent_burst_event.risk_hint = vision_analysis.risk_hint
            recent_burst_event.suspicious_flags_json = json.dumps(vision_analysis.suspicious_flags)
            recent_burst_event.vision_provider = vision_analysis.provider
            recent_burst_event.vision_model = vision_analysis.model
            recent_burst_event.vision_latency_ms = vision_analysis.latency_ms

        if is_fall_alert and not recent_burst_event.fall_detected:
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
            },
        )
        return "processed", f"Gom vào sự kiện #{recent_burst_event.id} (Burst {len(frames)} ảnh)", recent_burst_event

    # Create new event
    suspicious_flags = vision_analysis.suspicious_flags if vision_analysis else []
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
        telegram_sent=False,
        ai_description=vision_analysis.summary_vi if vision_analysis else "",
        risk_hint=vision_analysis.risk_hint if vision_analysis else None,
        fall_detected=vision_analysis.fall_detected if vision_analysis else False,
        fall_confidence=vision_analysis.fall_confidence if vision_analysis else None,
        fall_reason_vi=vision_analysis.fall_reason_vi if vision_analysis else None,
        vision_provider=vision_analysis.provider if vision_analysis else None,
        vision_model=vision_analysis.model if vision_analysis else None,
        vision_latency_ms=vision_analysis.latency_ms if vision_analysis else None,
        suspicious_flags_json=json.dumps(suspicious_flags),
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
            "suspicious_flags": suspicious_flags,
        },
    )

    return "processed", reason, event

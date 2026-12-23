"""Unified snapshot ingestion pipeline shared by HTTP and FTP (Phase 1 + 2 + 3)."""

import json
import logging
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Tuple

from sqlalchemy.orm import Session

from app.ai_pipeline import get_ai_pipeline
from app.ai_pipeline.interfaces import PipelineContext
from app.ai_pipeline.vision_llm import get_vision_llm_service
from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, SystemState
from app.services.rule_engine import evaluate_alert
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def _validate_extension(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError(
            f"Unsupported image extension '{ext}'. Allowed: {sorted(ALLOWED_EXTENSIONS)}"
        )
    return ext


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
    """Save uploaded bytes and run the AI + Rule Engine + Vision LLM + Telegram pipeline."""
    if not image_bytes:
        raise ValueError("Uploaded image file is empty")

    ext = _validate_extension(original_filename)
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
    """Move an FTP-uploaded file into managed storage and process it."""
    ext = _validate_extension(ftp_file_path.name)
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
    """Run AI detection, rules, Vision LLM (F10/F11), persist Event, and notify Telegram."""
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
        logger.info("Camera '%s' is disabled; heartbeat updated, skipping AI.", camera_id)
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

    # Phase 3: F11 (Vietnamese description) & F10 (Fall detection)
    vision_analysis = None
    is_fall_alert = False
    should_call_vision = result.person_count > 0 and (
        camera.fall_detection_enabled
        or alert_level == "RED"
        or (alert_level == "YELLOW" and state.vision_enable_on_yellow)
    )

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
        reason = (
            f"CẢNH BÁO NGHI VẤN TÉ NGÃ ({vision_analysis.fall_confidence:.0%})"
        )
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
        )
        event.telegram_sent = telegram_sent
        if not is_fall_alert:
            camera.last_alert_at = now

    db.commit()
    db.refresh(event)

    logger.info(
        "Processed %s snapshot for camera=%s: persons=%d, level=%s, fall=%s, telegram=%s",
        source,
        camera_id,
        result.person_count,
        alert_level,
        event.fall_detected,
        event.telegram_sent,
    )
    return "processed", reason, event

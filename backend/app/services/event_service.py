"""Event query, signed media URL serialization & Static False-Positive Memory (Phase 1-5)."""

import json
from datetime import datetime, time, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import cv2
from sqlalchemy.orm import Session, joinedload

from app.models import Camera, Event
from app.schemas import AlertLevel, EventResponse, HouseMode
from app.services.auth_service import sign_media_url
from app.services.camera_service import to_storage_url


def _safe_json_list(raw: Optional[str]) -> list:
    try:
        val = json.loads(raw or "[]")
        return val if isinstance(val, list) else []
    except (ValueError, TypeError):
        return []


def _safe_json_dict(raw: Optional[str]) -> Optional[dict]:
    if not raw:
        return None
    try:
        val = json.loads(raw)
        return val if isinstance(val, dict) else None
    except (ValueError, TypeError):
        return None


def compute_iou(box_a: List[float], box_b: List[float]) -> float:
    x_left = max(box_a[0], box_b[0])
    y_top = max(box_a[1], box_b[1])
    x_right = min(box_a[2], box_b[2])
    y_bottom = min(box_a[3], box_b[3])
    if x_right <= x_left or y_bottom <= y_top:
        return 0.0
    inter = (x_right - x_left) * (y_bottom - y_top)
    area_a = max(1.0, (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
    area_b = max(1.0, (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))
    return inter / float(area_a + area_b - inter)


def record_false_positive_memory(db: Session, event: Event) -> None:
    """Track recurring static false-positive bounding boxes per camera; suggest Ignore Mask."""
    dets = _safe_json_list(event.detections_json)
    if not dets or not event.raw_image_path or not Path(event.raw_image_path).is_file():
        return

    cam = db.query(Camera).filter(Camera.id == event.camera_id).first()
    if cam is None:
        return

    img = cv2.imread(event.raw_image_path)
    if img is None or img.size == 0:
        return
    h, w = img.shape[:2]

    history: List[List[float]] = _safe_json_list(cam.static_fp_memory_json)
    first_box = dets[0].get("bbox")
    if not first_box or len(first_box) != 4:
        return

    norm_box = [
        round(max(0.0, min(1.0, first_box[0] / w)), 4),
        round(max(0.0, min(1.0, first_box[1] / h)), 4),
        round(max(0.0, min(1.0, first_box[2] / w)), 4),
        round(max(0.0, min(1.0, first_box[3] / h)), 4),
    ]

    matches = sum(1 for hb in history if len(hb) == 4 and compute_iou(norm_box, hb) >= 0.58)
    history.append(norm_box)
    cam.static_fp_memory_json = json.dumps(history[-25:])
    db.add(cam)

    # Suggest 1-click Ignore Mask once >= 1 prior false positive overlapped at same static spot
    if matches >= 1:
        x1, y1, x2, y2 = norm_box
        pad = 0.015
        poly = {
            "name": "Vùng bỏ qua báo nhầm",
            "zone_type": "ignore",
            "points": [
                [max(0.0, round(x1 - pad, 4)), max(0.0, round(y1 - pad, 4))],
                [min(1.0, round(x2 + pad, 4)), max(0.0, round(y1 - pad, 4))],
                [min(1.0, round(x2 + pad, 4)), min(1.0, round(y2 + pad, 4))],
                [max(0.0, round(x1 - pad, 4)), min(1.0, round(y2 + pad, 4))],
            ],
            "active_modes": ["home", "away", "night"],
            "package_watch": False,
        }
        event.suggested_ignore_zone_json = json.dumps(poly)
        db.add(event)


def to_event_response(event: Event) -> EventResponse:
    """Convert an Event ORM record to an EventResponse schema with Signed Expiring Media URLs."""
    burst_frames = _safe_json_list(event.burst_frames_json)
    signed_burst = []
    for fr in burst_frames:
        signed_burst.append(
            {
                **fr,
                "raw_image_url": sign_media_url(fr.get("raw_image_url")) or "",
                "annotated_image_url": sign_media_url(fr.get("annotated_image_url")) or "",
            }
        )

    return EventResponse(
        id=event.id,
        camera_id=event.camera_id,
        camera_name=event.camera.name if event.camera else event.camera_id,
        created_at=event.created_at,
        house_mode=HouseMode(event.house_mode),
        alert_level=AlertLevel(event.alert_level),
        person_count=event.person_count,
        detections=_safe_json_list(event.detections_json),
        matched_faces=_safe_json_list(event.matched_faces_json),
        raw_image_url=sign_media_url(to_storage_url(event.raw_image_path)) or "",
        annotated_image_url=sign_media_url(to_storage_url(event.annotated_image_path)) or "",
        telegram_sent=event.telegram_sent,
        acknowledged=event.acknowledged,
        acknowledged_at=event.acknowledged_at,
        acknowledged_by=event.acknowledged_by,
        ai_description=event.ai_description or "",
        risk_hint=event.risk_hint,
        fall_detected=bool(event.fall_detected),
        fall_confidence=event.fall_confidence,
        fall_reason_vi=event.fall_reason_vi,
        vision_provider=event.vision_provider,
        vision_model=event.vision_model,
        vision_latency_ms=event.vision_latency_ms,
        is_starred=bool(event.is_starred),
        is_false_positive=bool(event.is_false_positive),
        suspicious_flags=_safe_json_list(event.suspicious_flags_json),
        burst_group_id=event.burst_group_id,
        burst_frames=signed_burst,
        enhanced_applied=bool(event.enhanced_applied),
        detected_classes=_safe_json_list(event.detected_classes_json),
        vehicle_crop_url=sign_media_url(to_storage_url(event.vehicle_crop_path)),
        vehicle_info_vi=event.vehicle_info_vi,
        plate_hint=event.plate_hint,
        loitering_detected=bool(event.loitering_detected),
        package_detected=bool(event.package_detected),
        escalated_at=event.escalated_at,
        suggested_ignore_zone=_safe_json_dict(event.suggested_ignore_zone_json),
        source=event.source,
        notes=event.notes,
    )


def list_events(
    db: Session,
    camera_id: Optional[str] = None,
    alert_level: Optional[str] = None,
    date_str: Optional[str] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    unacknowledged_only: bool = False,
    starred_only: bool = False,
    false_positive_only: bool = False,
    fall_only: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[int, list[Event]]:
    query = db.query(Event).options(joinedload(Event.camera))

    if camera_id:
        query = query.filter(Event.camera_id == camera_id)
    if alert_level:
        query = query.filter(Event.alert_level == alert_level.upper())
    if date_str:
        day = datetime.strptime(date_str, "%Y-%m-%d").date()
        start_dt = datetime.combine(day, time.min, tzinfo=timezone.utc)
        end_dt = datetime.combine(day, time.max, tzinfo=timezone.utc)
        query = query.filter(Event.created_at >= start_dt, Event.created_at <= end_dt)
    else:
        if start_date:
            s_day = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(
                Event.created_at >= datetime.combine(s_day, time.min, tzinfo=timezone.utc)
            )
        if end_date:
            e_day = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(
                Event.created_at <= datetime.combine(e_day, time.max, tzinfo=timezone.utc)
            )

    if unacknowledged_only:
        query = query.filter(Event.acknowledged.is_(False))
    if starred_only:
        query = query.filter(Event.is_starred.is_(True))
    if false_positive_only:
        query = query.filter(Event.is_false_positive.is_(True))
    if fall_only:
        query = query.filter(Event.fall_detected.is_(True))

    total = query.count()
    items = (
        query.order_by(Event.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return total, items

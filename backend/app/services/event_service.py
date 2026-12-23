"""Event query and serialization service (Phase 1-4)."""

import json
from datetime import datetime, time, timezone
from typing import Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from app.models import Event
from app.schemas import AlertLevel, EventResponse, HouseMode
from app.services.camera_service import to_storage_url


def _safe_json_list(raw: Optional[str]) -> list:
    try:
        val = json.loads(raw or "[]")
        return val if isinstance(val, list) else []
    except (ValueError, TypeError):
        return []


def to_event_response(event: Event) -> EventResponse:
    """Convert an Event ORM record to an EventResponse schema."""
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
        raw_image_url=to_storage_url(event.raw_image_path) or "",
        annotated_image_url=to_storage_url(event.annotated_image_path) or "",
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
        burst_frames=_safe_json_list(event.burst_frames_json),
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
    """Query events with Phase 1-4 filters sorted newest first."""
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

"""Event query and serialization service."""

import json
from datetime import datetime, time, timezone
from typing import Optional, Tuple

from sqlalchemy.orm import Session, joinedload

from app.models import Event
from app.schemas import AlertLevel, EventResponse, HouseMode
from app.services.camera_service import to_storage_url


def to_event_response(event: Event) -> EventResponse:
    """Convert an Event ORM record to an EventResponse schema."""
    try:
        detections = json.loads(event.detections_json)
    except (ValueError, TypeError):
        detections = []

    try:
        matched_faces = json.loads(event.matched_faces_json or "[]")
    except (ValueError, TypeError):
        matched_faces = []

    return EventResponse(
        id=event.id,
        camera_id=event.camera_id,
        camera_name=event.camera.name if event.camera else event.camera_id,
        created_at=event.created_at,
        house_mode=HouseMode(event.house_mode),
        alert_level=AlertLevel(event.alert_level),
        person_count=event.person_count,
        detections=detections,
        matched_faces=matched_faces,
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
        source=event.source,
        notes=event.notes,
    )


def list_events(
    db: Session,
    camera_id: Optional[str] = None,
    alert_level: Optional[str] = None,
    date_str: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[int, list[Event]]:
    """Query events with optional filters for camera, alert level, and YYYY-MM-DD date."""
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

    total = query.count()
    items = (
        query.order_by(Event.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )
    return total, items

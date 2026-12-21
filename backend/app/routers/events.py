"""Event timeline query and acknowledgement endpoints."""

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Event
from app.schemas import AlertLevel, EventListResponse, EventResponse
from app.services import event_service

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=EventListResponse)
def list_events(
    camera_id: Optional[str] = Query(default=None),
    alert_level: Optional[AlertLevel] = Query(default=None),
    date: Optional[str] = Query(
        default=None, pattern=r"^\d{4}-\d{2}-\d{2}$", description="Filter by YYYY-MM-DD (UTC)"
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EventListResponse:
    """Return filtered AI detection events sorted newest first."""
    try:
        total, items = event_service.list_events(
            db=db,
            camera_id=camera_id,
            alert_level=alert_level.value if alert_level else None,
            date_str=date,
            limit=limit,
            offset=offset,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    return EventListResponse(
        total=total,
        items=[event_service.to_event_response(ev) for ev in items],
    )


@router.post("/{event_id}/ack", response_model=EventResponse)
def acknowledge_event(
    event_id: int, db: Session = Depends(get_db)
) -> EventResponse:
    """Mark an event as acknowledged/safe from the Web Dashboard."""
    event = db.query(Event).filter(Event.id == event_id).first()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event {event_id} not found",
        )
    event.acknowledged = True
    event.acknowledged_at = datetime.now(timezone.utc)
    event.acknowledged_by = "dashboard"
    db.add(event)
    db.commit()
    db.refresh(event)
    return event_service.to_event_response(event)

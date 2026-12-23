"""Event timeline query, bulk actions, CSV export, and evidence zip download."""

import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models import Event, User
from app.schemas import AlertLevel, EventBulkRequest, EventListResponse, EventResponse
from app.services import event_service
from app.services.auth_service import get_client_ip, record_audit, require_auth

router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=EventListResponse)
def list_events(
    camera_id: Optional[str] = Query(default=None),
    alert_level: Optional[AlertLevel] = Query(default=None),
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    start_date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    unacknowledged_only: bool = Query(default=False),
    starred_only: bool = Query(default=False),
    false_positive_only: bool = Query(default=False),
    fall_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> EventListResponse:
    try:
        total, items = event_service.list_events(
            db=db,
            camera_id=camera_id,
            alert_level=alert_level.value if alert_level else None,
            date_str=date,
            start_date=start_date,
            end_date=end_date,
            unacknowledged_only=unacknowledged_only,
            starred_only=starred_only,
            false_positive_only=false_positive_only,
            fall_only=fall_only,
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
    event_id: int,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> EventResponse:
    event = db.query(Event).filter(Event.id == event_id).first()
    if event is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    event.acknowledged = True
    event.acknowledged_at = datetime.now(timezone.utc)
    event.acknowledged_by = user.username
    db.add(event)
    db.commit()
    db.refresh(event)
    return event_service.to_event_response(event)


@router.post("/bulk")
def bulk_update_events(
    payload: EventBulkRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Apply bulk ack, star/unstar, false_positive/clear_fp, or delete (admin only)."""
    if payload.action == "delete" and user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Chỉ admin mới được xóa sự kiện.",
        )

    events = db.query(Event).filter(Event.id.in_(payload.event_ids)).all()
    now = datetime.now(timezone.utc)
    affected = 0

    for ev in events:
        affected += 1
        if payload.action == "ack":
            ev.acknowledged = True
            ev.acknowledged_at = now
            ev.acknowledged_by = user.username
        elif payload.action == "star":
            ev.is_starred = True
        elif payload.action == "unstar":
            ev.is_starred = False
        elif payload.action == "false_positive":
            ev.is_false_positive = True
            ev.acknowledged = True
            ev.acknowledged_at = now
            ev.acknowledged_by = user.username
        elif payload.action == "clear_fp":
            ev.is_false_positive = False
        elif payload.action == "delete":
            for p_str in (ev.raw_image_path, ev.annotated_image_path):
                if p_str:
                    Path(p_str).unlink(missing_ok=True)
            db.delete(ev)
            continue
        db.add(ev)

    if payload.action == "delete":
        record_audit(
            db,
            action="bulk_delete_events",
            username=user.username,
            role=user.role,
            target=f"{affected} events",
            ip_address=get_client_ip(request),
        )
    db.commit()
    return {"action": payload.action, "affected": affected}


@router.get("/export.csv")
def export_events_csv(
    camera_id: Optional[str] = Query(default=None),
    alert_level: Optional[AlertLevel] = Query(default=None),
    start_date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    """Export filtered events to UTF-8 CSV."""
    _total, items = event_service.list_events(
        db=db,
        camera_id=camera_id,
        alert_level=alert_level.value if alert_level else None,
        start_date=start_date,
        end_date=end_date,
        limit=1000,
        offset=0,
    )

    output = io.StringIO()
    output.write("\ufeff")  # UTF-8 BOM for Excel
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "created_at",
            "camera_id",
            "camera_name",
            "house_mode",
            "alert_level",
            "person_count",
            "fall_detected",
            "is_starred",
            "is_false_positive",
            "acknowledged",
            "ai_description",
            "notes",
        ]
    )
    for ev in items:
        writer.writerow(
            [
                ev.id,
                ev.created_at.isoformat(),
                ev.camera_id,
                ev.camera.name if ev.camera else ev.camera_id,
                ev.house_mode,
                ev.alert_level,
                ev.person_count,
                ev.fall_detected,
                ev.is_starred,
                ev.is_false_positive,
                ev.acknowledged,
                ev.ai_description,
                ev.notes,
            ]
        )

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="homeguard_events.csv"'},
    )


@router.get("/{event_id}/evidence.zip")
def download_event_evidence(
    event_id: int,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    """Package raw image, annotated image, burst frames, and metadata.json into a .zip."""
    ev = db.query(Event).options(joinedload(Event.camera)).filter(Event.id == event_id).first()
    if ev is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")

    resp_obj = event_service.to_event_response(ev)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "metadata.json",
            json.dumps(resp_obj.model_dump(mode="json"), ensure_ascii=False, indent=2),
        )
        if ev.raw_image_path and Path(ev.raw_image_path).is_file():
            zf.write(ev.raw_image_path, arcname=f"raw_{Path(ev.raw_image_path).name}")
        if ev.annotated_image_path and Path(ev.annotated_image_path).is_file():
            zf.write(
                ev.annotated_image_path,
                arcname=f"annotated_{Path(ev.annotated_image_path).name}",
            )
        for idx, frame in enumerate(resp_obj.burst_frames):
            for key, prefix in (("raw_image_url", "burst_raw"), ("annotated_image_url", "burst_ann")):
                u = frame.get(key) or ""
                p = Path(u.lstrip("/")) if u.startswith("/storage/") else None
                if p and p.is_file():
                    zf.write(p, arcname=f"{prefix}_{idx}_{p.name}")

    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="evidence_event_{event_id}.zip"'},
    )

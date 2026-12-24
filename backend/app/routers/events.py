"""Event timeline query, keyset cursor, search, trash/restore, Active Learning, CSV & zip (Phase 6)."""

import asyncio
import csv
import io
import json
import logging
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

import cv2
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_db
from app.models import Event, FaceEmbedding, KnownFace, User
from app.schemas import (
    ActiveEnrollFaceRequest,
    AlertLevel,
    EventBulkRequest,
    EventListResponse,
    EventResponse,
    IncidentGroupResponse,
)
from app.services import event_service
from app.services.auth_service import (
    get_client_ip,
    is_sudo_active,
    record_audit,
    require_admin,
    require_auth,
    resolve_user_and_session,
)
from app.services.cache_service import get_hot_cache
from app.services.camera_service import storage_url_to_path

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/events", tags=["events"])


@router.get("", response_model=EventListResponse)
def list_events(
    camera_id: Optional[str] = Query(default=None),
    alert_level: Optional[AlertLevel] = Query(default=None),
    date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    start_date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    end_date: Optional[str] = Query(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
    q: Optional[str] = Query(default=None, max_length=120),
    hour: Optional[int] = Query(default=None, ge=0, le=23),
    unacknowledged_only: bool = Query(default=False),
    starred_only: bool = Query(default=False),
    false_positive_only: bool = Query(default=False),
    fall_only: bool = Query(default=False),
    only_deleted: bool = Query(default=False),
    include_deleted: bool = Query(default=False),
    cursor: Optional[str] = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> EventListResponse:
    try:
        total, items, next_cursor, has_more = event_service.list_events(
            db=db,
            camera_id=camera_id,
            alert_level=alert_level.value if alert_level else None,
            date_str=date,
            start_date=start_date,
            end_date=end_date,
            q=q,
            hour=hour,
            unacknowledged_only=unacknowledged_only,
            starred_only=starred_only,
            false_positive_only=false_positive_only,
            fall_only=fall_only,
            only_deleted=only_deleted,
            include_deleted=include_deleted,
            cursor=cursor,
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
        next_cursor=next_cursor,
        has_more=has_more,
    )


@router.get("/incidents", response_model=List[IncidentGroupResponse])
def list_incident_groups(
    limit: int = Query(default=20, ge=1, le=50),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[IncidentGroupResponse]:
    """Return correlated multi-camera incidents with chronological VN journey."""
    return event_service.list_incidents(db=db, limit=limit)


@router.post("/incidents/{incident_id}/ack")
def acknowledge_incident_group(
    incident_id: str,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    affected = event_service.acknowledge_incident(db, incident_id, user.username)
    if affected == 0:
        raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
    get_hot_cache().invalidate("events")
    return {"incident_id": incident_id, "acknowledged_count": affected}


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
    get_hot_cache().invalidate("events")
    return event_service.to_event_response(event)


@router.post("/{event_id}/enroll-face")
async def active_enroll_face_from_event(
    event_id: int,
    payload: ActiveEnrollFaceRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Phase 5/6 Active Learning: extract clearest face off-event-loop & invalidate cache."""
    ev = db.query(Event).filter(Event.id == event_id).first()
    if ev is None or not ev.raw_image_path or not Path(ev.raw_image_path).is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh gốc của sự kiện.")

    def _extract_face_sync():
        img = cv2.imread(ev.raw_image_path)
        if img is None or img.size == 0:
            raise ValueError("Không đọc được ảnh sự kiện.")
        crop_target = img
        try:
            dets = json.loads(ev.detections_json or "[]")
            person_dets = [d for d in dets if d.get("label") == "person" and len(d.get("bbox", [])) == 4]
            if person_dets:
                h, w = img.shape[:2]
                x1, y1, x2, y2 = person_dets[0]["bbox"]
                bw, bh = x2 - x1, y2 - y1
                cx1 = max(0, int(round(x1 - 0.15 * bw)))
                cx2 = min(w, int(round(x2 + 0.15 * bw)))
                cy1 = max(0, int(round(y1 - 0.12 * bh)))
                cy2 = min(h, int(round(y1 + 0.72 * bh)))
                sub = img[cy1:cy2, cx1:cx2]
                if sub.size > 0:
                    crop_target = sub
        except (ValueError, TypeError, KeyError) as exc:
            logger.debug("Active enroll bbox parse fallback: %s", exc)

        engine = get_face_engine()
        emb_vec, q_score, q_warns = engine.extract_single_face_with_quality(crop_target)
        return crop_target, emb_vec, q_score, q_warns

    try:
        crop_target, emb_vec, q_score, q_warns = await asyncio.to_thread(_extract_face_sync)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if q_score < 25.0:
        raise HTTPException(
            status_code=400,
            detail=f"Chất lượng khuôn mặt quá thấp ({q_score}/100: {', '.join(q_warns)}). Không nên thêm vào danh bạ.",
        )

    if payload.face_id:
        kf = db.query(KnownFace).filter(KnownFace.id == payload.face_id).first()
        if kf is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy thành viên trong danh bạ.")
    elif payload.new_name and payload.new_name.strip():
        kf = KnownFace(
            name=payload.new_name.strip(),
            trust_level=payload.trust_level.value,
            always_allowed=True,
        )
        db.add(kf)
        db.flush()
    else:
        raise HTTPException(status_code=400, detail="Vui lòng chọn thành viên có sẵn hoặc nhập tên mới.")

    settings = get_settings()
    face_dir = settings.faces_dir / str(kf.id)
    face_dir.mkdir(parents=True, exist_ok=True)
    sample_path = face_dir / f"active_{event_id}_{uuid.uuid4().hex[:6]}.jpg"
    await asyncio.to_thread(cv2.imwrite, str(sample_path), crop_target)

    db.add(
        FaceEmbedding(
            face_id=kf.id,
            embedding_json=json.dumps(emb_vec),
            sample_image_path=str(sample_path),
            quality_score=q_score,
            quality_warnings_json=json.dumps(q_warns),
        )
    )
    ev.acknowledged = True
    ev.acknowledged_at = datetime.now(timezone.utc)
    ev.acknowledged_by = admin.username
    db.add(ev)

    record_audit(
        db,
        action="active_enroll_face",
        username=admin.username,
        role=admin.role,
        target=kf.name,
        ip_address=get_client_ip(request),
        detail=f"from_event=#{event_id} quality={q_score}",
    )
    db.commit()
    get_hot_cache().invalidate("faces")
    return {
        "status": "enrolled",
        "face_id": kf.id,
        "name": kf.name,
        "quality_score": q_score,
        "warnings": q_warns,
    }


@router.post("/{event_id}/restore", response_model=EventResponse)
def restore_trashed_event(
    event_id: int,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> EventResponse:
    ev = db.query(Event).filter(Event.id == event_id).first()
    if ev is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    ev.deleted_at = None
    db.add(ev)
    db.commit()
    db.refresh(ev)
    return event_service.to_event_response(ev)


@router.delete("/{event_id}/permanent", status_code=status.HTTP_204_NO_CONTENT)
def permanent_delete_event(
    event_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _ = is_sudo_active(sess)
    if not sudo_on:
        raise HTTPException(
            status_code=status.HTTP_428_PRECONDITION_REQUIRED,
            detail="SUDO_REQUIRED: Vui lòng xác thực lại để xóa vĩnh viễn sự kiện.",
        )
    ev = db.query(Event).filter(Event.id == event_id).first()
    if ev is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    event_service.unlink_event_files(ev)
    db.delete(ev)
    record_audit(
        db,
        action="permanent_delete_event",
        username=admin.username,
        role=admin.role,
        target=f"event:{event_id}",
        ip_address=get_client_ip(request),
    )
    db.commit()


@router.post("/bulk")
def bulk_update_events(
    payload: EventBulkRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    if payload.action == "delete":
        if user.role != "admin":
            raise HTTPException(status_code=403, detail="Chỉ admin mới được xóa sự kiện.")
        _u, sess = resolve_user_and_session(request, db)
        sudo_on, _ = is_sudo_active(sess)
        if not sudo_on:
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail="SUDO_REQUIRED: Vui lòng xác thực lại để xóa sự kiện hàng loạt.",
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
            event_service.record_false_positive_memory(db, ev)
        elif payload.action == "clear_fp":
            ev.is_false_positive = False
        elif payload.action == "soft_delete":
            ev.deleted_at = now
        elif payload.action == "restore":
            ev.deleted_at = None
        elif payload.action == "delete":
            event_service.unlink_event_files(ev)
            db.delete(ev)
            continue
        db.add(ev)

    if payload.action in {"delete", "soft_delete", "restore"}:
        record_audit(
            db,
            action=f"bulk_{payload.action}_events",
            username=user.username,
            role=user.role,
            target=f"{affected} events",
            ip_address=get_client_ip(request),
        )
    db.commit()
    get_hot_cache().invalidate("events")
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
    _total, items, _nc, _hm = event_service.list_events(
        db=db,
        camera_id=camera_id,
        alert_level=alert_level.value if alert_level else None,
        start_date=start_date,
        end_date=end_date,
        limit=1000,
        offset=0,
    )

    output = io.StringIO()
    output.write("\ufeff")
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
            "loitering_detected",
            "package_detected",
            "plate_hint",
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
                ev.loitering_detected,
                ev.package_detected,
                ev.plate_hint or "",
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
        if ev.vehicle_crop_path and Path(ev.vehicle_crop_path).is_file():
            zf.write(ev.vehicle_crop_path, arcname=f"vehicle_{Path(ev.vehicle_crop_path).name}")

        raw_burst = json.loads(ev.burst_frames_json or "[]")
        for idx, frame in enumerate(raw_burst):
            for key, prefix in (("raw_image_url", "burst_raw"), ("annotated_image_url", "burst_ann")):
                p = storage_url_to_path(frame.get(key))
                if p and p.is_file():
                    zf.write(p, arcname=f"{prefix}_{idx}_{p.name}")

    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="evidence_event_{event_id}.zip"'},
    )

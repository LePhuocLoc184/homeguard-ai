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
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.ai_pipeline.face_recognizer import get_face_engine
from app.ai_pipeline.interfaces import DetectionBox
from app.ai_pipeline.vision_llm import get_vision_llm_service
from app.config import get_settings
from app.database import db_session, get_db
from app.models import Camera, Event, FaceEmbedding, KnownFace, SystemState, User
from app.schemas import (
    ActiveEnrollFaceRequest,
    AlertLevel,
    EventBulkRequest,
    EventListResponse,
    EventPurgeRequest,
    EventPurgeResponse,
    EventResponse,
    EventSummaryResponse,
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
    hour_start: Optional[int] = Query(default=None, ge=0, le=23),
    hour_end: Optional[int] = Query(default=None, ge=0, le=23),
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
            hour_start=hour_start,
            hour_end=hour_end,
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


@router.get("/summary", response_model=EventSummaryResponse)
def get_events_summary_endpoint(
    request: Request,
    camera_id: Optional[str] = Query(default=None),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    """Unified event counters & VN (+07:00) today distribution (ETag + micro-cache)."""
    cache = get_hot_cache()
    cache_key = f"events_summary:{camera_id or 'all'}"
    cached = cache.get_micro_cache(cache_key, ttl_s=15.0)
    if cached is not None:
        etag, payload = cached
    else:
        payload = event_service.get_events_summary(db=db, camera_id=camera_id)
        etag = cache.set_micro_cache(cache_key, payload)

    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={"ETag": etag, "Cache-Control": "no-cache"},
        )
    return JSONResponse(content=payload, headers={"ETag": etag, "Cache-Control": "no-cache"})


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
    from app.services.ai_feedback_service import invalidate_feedback_cache

    invalidate_feedback_cache(event.camera_id)
    return event_service.to_event_response(event)


@router.post("/{event_id}/analyze-ai", response_model=EventResponse)
async def manual_analyze_event_ai(
    event_id: int,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> EventResponse:
    """Phase 8 On-Demand Deep Vision LLM check (uses VISION_LLM_MODEL_DEEP if set, bypasses gate)."""
    from app.services.ai_queue import AIQueueFullError, run_ai_task

    ev = (
        db.query(Event)
        .options(joinedload(Event.camera))
        .filter(Event.id == event_id, Event.deleted_at.is_(None))
        .first()
    )
    if ev is None:
        raise HTTPException(status_code=404, detail=f"Event {event_id} not found")
    img_path_str = ev.raw_image_path or ev.annotated_image_path
    if not img_path_str or not Path(img_path_str).is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy file ảnh của sự kiện.")

    if not get_hot_cache().should_allow_manual_analyze(event_id, cooldown_s=6.0):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Vui lòng đợi vài giây trước khi bấm Phân tích sâu lại trên sự kiện này.",
        )

    def _run_manual():
        with db_session() as wdb:
            w_ev = (
                wdb.query(Event)
                .options(joinedload(Event.camera))
                .filter(Event.id == event_id)
                .first()
            )
            w_state = wdb.query(SystemState).filter(SystemState.id == 1).first()
            w_cam = w_ev.camera or wdb.query(Camera).filter(Camera.id == w_ev.camera_id).first()
            if w_ev is None or w_state is None or w_cam is None:
                raise LookupError("Không tìm thấy dữ liệu sự kiện hoặc camera.")

            raw_dets = json.loads(w_ev.detections_json or "[]")
            det_objs = [
                DetectionBox(
                    label=str(d.get("label") or "person"),
                    confidence=float(d.get("confidence") or 0.5),
                    bbox=[float(x) for x in d.get("bbox", [0, 0, 10, 10])[:4]],
                )
                for d in raw_dets
                if isinstance(d, dict) and len(d.get("bbox", [])) == 4
            ]
            has_veh = any(d.label in {"car", "motorcycle", "truck"} for d in det_objs)

            analysis = get_vision_llm_service().analyze_event_snapshot(
                db=wdb,
                state=w_state,
                camera=w_cam,
                image_path=Path(w_ev.raw_image_path or w_ev.annotated_image_path),
                person_count=w_ev.person_count,
                house_mode=w_ev.house_mode,
                now=datetime.now(timezone.utc),
                has_vehicle=has_veh,
                bypass_cooldown=True,
                alert_level=w_ev.alert_level,
                detections=det_objs,
                crossed_in=int(w_ev.crossed_in or 0),
                crossed_out=int(w_ev.crossed_out or 0),
                pose_fall_score=w_ev.pose_fall_score,
                pose_label=w_ev.pose_label,
                offline_risk_score=w_ev.risk_score,
                offline_behavior_tag=w_ev.behavior_tag,
                is_high_priority=True,
                force_manual=True,
            )
            if analysis is None:
                raise ValueError(
                    "Không thể gọi Vision LLM lúc này (kiểm tra API key hoặc hạn mức ngày)."
                )

            base_risk = int(w_ev.risk_score if w_ev.risk_score is not None else 50)
            blended = int(round(0.45 * base_risk + 0.55 * analysis.risk_score))
            if "face_concealed" in analysis.suspicious_flags or (
                w_ev.alert_level == "RED" and base_risk >= 78
            ):
                w_ev.risk_score = max(base_risk, blended)
            else:
                w_ev.risk_score = max(0, min(100, blended))

            w_ev.ai_description = analysis.summary_vi
            w_ev.risk_hint = analysis.risk_hint
            if analysis.behavior_tag and analysis.behavior_tag != "unknown":
                w_ev.behavior_tag = analysis.behavior_tag
            w_ev.scene_reasoning_vi = analysis.scene_reasoning_vi or w_ev.scene_reasoning_vi
            w_ev.vision_provider = analysis.provider
            w_ev.vision_model = analysis.model
            w_ev.vision_latency_ms = analysis.latency_ms
            w_ev.llm_gate_decision = "called_manual"
            if analysis.vehicle_info_vi:
                w_ev.vehicle_info_vi = analysis.vehicle_info_vi
            if analysis.plate_hint:
                w_ev.plate_hint = analysis.plate_hint
            if analysis.fall_detected and analysis.fall_confidence >= get_settings().fall_alert_min_confidence:
                w_ev.fall_detected = True
                w_ev.fall_confidence = analysis.fall_confidence
                w_ev.fall_reason_vi = analysis.fall_reason_vi
                w_ev.alert_level = "RED"
                w_ev.risk_score = max(int(w_ev.risk_score or 90), 92)

            existing_flags = json.loads(w_ev.suspicious_flags_json or "[]")
            for fl in analysis.suspicious_flags:
                if fl not in existing_flags:
                    existing_flags.append(fl)
            w_ev.suspicious_flags_json = json.dumps(existing_flags)
            if "face_concealed" in existing_flags:
                w_ev.suggested_face_id = None
                w_ev.suggested_face_name = None
                w_ev.suggested_face_score = None

            w_state.llm_called_manual = int(getattr(w_state, "llm_called_manual", 0) or 0) + 1
            wdb.add(w_state)
            wdb.add(w_ev)
            wdb.commit()
            wdb.refresh(w_ev)
            return event_service.to_event_response(w_ev)

    # End read-only DB transaction before awaiting slow Vision LLM worker job
    db.rollback()

    try:
        resp_obj = await run_ai_task(_run_manual)
    except AIQueueFullError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="manual_analyze_event_ai",
        username=user.username,
        role=user.role,
        target=f"event#{event_id}",
        ip_address=get_client_ip(request),
        detail=f"model={resp_obj.vision_model}",
    )
    db.commit()
    get_hot_cache().invalidate("events")
    return resp_obj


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

    ev_raw_path = str(ev.raw_image_path)
    ev_dets_json = str(ev.detections_json or "[]")
    # Release DB transaction before CPU-heavy face extraction
    db.rollback()

    def _extract_face_sync():
        img = cv2.imread(ev_raw_path)
        if img is None or img.size == 0:
            raise ValueError("Không đọc được ảnh sự kiện.")
        crop_target = img
        try:
            dets = json.loads(ev_dets_json)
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
        emb_vec, q_score, q_warns, light_cond = engine.extract_single_face_with_quality_and_lighting(crop_target)
        return crop_target, emb_vec, q_score, q_warns, light_cond

    try:
        crop_target, emb_vec, q_score, q_warns, light_cond = await asyncio.to_thread(_extract_face_sync)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    if q_score < 25.0:
        raise HTTPException(
            status_code=400,
            detail=f"Chất lượng khuôn mặt quá thấp ({q_score}/100: {', '.join(q_warns)}). Không nên thêm vào danh bạ.",
        )

    ev = db.query(Event).filter(Event.id == event_id).first()
    if ev is None:
        raise HTTPException(status_code=404, detail="Sự kiện không còn tồn tại.")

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
            lighting_condition=light_cond,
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
    get_hot_cache().invalidate("events")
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
    get_hot_cache().invalidate("events")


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


@router.post("/purge", response_model=EventPurgeResponse)
def purge_events_endpoint(
    payload: EventPurgeRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> EventPurgeResponse:
    """Preview (dry_run=True) or permanently purge events & disk files (Admin + Sudo 428)."""
    if not payload.dry_run:
        _u, sess = resolve_user_and_session(request, db)
        sudo_on, _ = is_sudo_active(sess)
        if not sudo_on:
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail="SUDO_REQUIRED: Vui lòng xác thực lại để xóa vĩnh viễn lịch sử sự kiện.",
            )

    res = event_service.purge_events(
        db=db,
        mode=payload.mode,
        older_than_days=payload.older_than_days,
        include_starred=payload.include_starred,
        dry_run=payload.dry_run,
    )
    if not payload.dry_run:
        record_audit(
            db,
            action="events_purged",
            username=admin.username,
            role=admin.role,
            target=f"mode={payload.mode}",
            ip_address=get_client_ip(request),
            detail=(
                f"deleted_events={res['deleted_events']} deleted_files={res['deleted_files']} "
                f"freed_mb={res['estimated_freed_mb']} include_starred={payload.include_starred}"
            ),
        )
        db.commit()
    return EventPurgeResponse(**res)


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

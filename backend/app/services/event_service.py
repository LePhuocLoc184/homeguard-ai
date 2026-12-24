"""Event query, keyset cursor pagination, full-text search, soft trash & thumbnail serialization (Phase 6)."""

import base64
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import List, Optional, Tuple
from zoneinfo import ZoneInfo

import cv2
from sqlalchemy import and_, cast, or_, Text as SAText
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.models import Camera, Event
from app.schemas import (
    AlertLevel,
    EventResponse,
    HouseMode,
    IncidentGroupResponse,
    IncidentStepResponse,
)
from app.services.auth_service import sign_media_url
from app.services.camera_service import storage_url_to_path, to_storage_url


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


def ensure_utc_dt(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def encode_cursor(created_at: datetime, event_id: int) -> str:
    dt = created_at if created_at.tzinfo else created_at.replace(tzinfo=timezone.utc)
    raw = f"{dt.isoformat()}|{event_id}".encode("utf-8")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def decode_cursor(cursor: str) -> Optional[Tuple[datetime, int]]:
    try:
        pad = "=" * ((4 - len(cursor) % 4) % 4)
        decoded = base64.urlsafe_b64decode((cursor + pad).encode("ascii")).decode("utf-8")
        ts_str, id_str = decoded.rsplit("|", 1)
        dt = datetime.fromisoformat(ts_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, int(id_str)
    except Exception:
        return None


def unlink_event_files(event: Event) -> None:
    """Safely delete raw, annotated, thumbnail, vehicle crop, and burst frame files for an event."""
    for p_str in (
        event.raw_image_path,
        event.annotated_image_path,
        event.thumbnail_path,
        event.vehicle_crop_path,
    ):
        if p_str:
            p = storage_url_to_path(p_str)
            if p is not None:
                p.unlink(missing_ok=True)
    for fr in _safe_json_list(event.burst_frames_json):
        for key in ("raw_image_url", "annotated_image_url", "thumbnail_url"):
            p = storage_url_to_path(fr.get(key))
            if p is not None:
                p.unlink(missing_ok=True)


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
                "thumbnail_url": sign_media_url(fr.get("thumbnail_url")) or "",
            }
        )

    return EventResponse(
        id=event.id,
        camera_id=event.camera_id,
        camera_name=event.camera.name if event.camera else event.camera_id,
        created_at=ensure_utc_dt(event.created_at),
        house_mode=HouseMode(event.house_mode),
        alert_level=AlertLevel(event.alert_level),
        person_count=event.person_count,
        detections=_safe_json_list(event.detections_json),
        matched_faces=_safe_json_list(event.matched_faces_json),
        raw_image_url=sign_media_url(to_storage_url(event.raw_image_path)) or "",
        annotated_image_url=sign_media_url(to_storage_url(event.annotated_image_path)) or "",
        thumbnail_url=sign_media_url(to_storage_url(event.thumbnail_path))
        if event.thumbnail_path
        else None,
        telegram_sent=event.telegram_sent,
        acknowledged=event.acknowledged,
        acknowledged_at=ensure_utc_dt(event.acknowledged_at),
        acknowledged_by=event.acknowledged_by,
        ai_description=event.ai_description or "",
        risk_hint=event.risk_hint,
        fall_detected=bool(event.fall_detected),
        fall_confidence=event.fall_confidence,
        fall_reason_vi=event.fall_reason_vi,
        vision_provider=event.vision_provider,
        vision_model=event.vision_model,
        vision_latency_ms=event.vision_latency_ms,
        camera_fall_enabled=bool(event.camera.fall_detection_enabled) if event.camera else False,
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
        crossed_in=int(getattr(event, "crossed_in", 0) or 0),
        crossed_out=int(getattr(event, "crossed_out", 0) or 0),
        incident_id=getattr(event, "incident_id", None),
        escalated_at=ensure_utc_dt(event.escalated_at),
        suggested_ignore_zone=_safe_json_dict(event.suggested_ignore_zone_json),
        deleted_at=ensure_utc_dt(event.deleted_at),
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
    q: Optional[str] = None,
    hour: Optional[int] = None,
    unacknowledged_only: bool = False,
    starred_only: bool = False,
    false_positive_only: bool = False,
    fall_only: bool = False,
    only_deleted: bool = False,
    include_deleted: bool = False,
    cursor: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[int, List[Event], Optional[str], bool]:
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)

    query = db.query(Event).outerjoin(Camera, Event.camera_id == Camera.id).options(joinedload(Event.camera))

    if only_deleted:
        query = query.filter(Event.deleted_at.is_not(None))
    elif not include_deleted:
        query = query.filter(Event.deleted_at.is_(None))

    if camera_id:
        query = query.filter(Event.camera_id == camera_id)
    if alert_level:
        query = query.filter(Event.alert_level == alert_level.upper())

    if date_str:
        day = datetime.strptime(date_str, "%Y-%m-%d").date()
        start_dt = datetime.combine(day, time.min, tzinfo=tz).astimezone(timezone.utc)
        end_dt = datetime.combine(day, time.max, tzinfo=tz).astimezone(timezone.utc)
        query = query.filter(Event.created_at >= start_dt, Event.created_at <= end_dt)
    else:
        if start_date:
            s_day = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(
                Event.created_at >= datetime.combine(s_day, time.min, tzinfo=tz).astimezone(timezone.utc)
            )
        if end_date:
            e_day = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(
                Event.created_at <= datetime.combine(e_day, time.max, tzinfo=tz).astimezone(timezone.utc)
            )

    if hour is not None and 0 <= hour <= 23:
        # Filter today's matching local hour (used when clicking Activity 24h mini-bar)
        local_today = datetime.now(timezone.utc).astimezone(tz).date()
        h_start = datetime.combine(local_today, time(hour=hour, minute=0, second=0), tzinfo=tz)
        h_end = h_start + timedelta(hours=1)
        query = query.filter(
            Event.created_at >= h_start.astimezone(timezone.utc),
            Event.created_at < h_end.astimezone(timezone.utc),
        )

    if q and q.strip():
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Event.ai_description.ilike(like),
                Event.notes.ilike(like),
                Event.plate_hint.ilike(like),
                Event.vehicle_info_vi.ilike(like),
                Camera.name.ilike(like),
                cast(Event.matched_faces_json, SAText).ilike(like),
                cast(Event.detected_classes_json, SAText).ilike(like),
            )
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

    # Keyset cursor pagination `(created_at DESC, id DESC)`
    if cursor:
        decoded = decode_cursor(cursor)
        if decoded is not None:
            c_ts, c_id = decoded
            query = query.filter(
                or_(
                    Event.created_at < c_ts,
                    and_(Event.created_at == c_ts, Event.id < c_id),
                )
            )
        rows = (
            query.order_by(Event.created_at.desc(), Event.id.desc())
            .limit(limit + 1)
            .all()
        )
    else:
        rows = (
            query.order_by(Event.created_at.desc(), Event.id.desc())
            .offset(offset)
            .limit(limit + 1)
            .all()
        )

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if (has_more and items) else None
    return total, items, next_cursor, has_more


def list_incidents(db: Session, limit: int = 20) -> List[IncidentGroupResponse]:
    """Group sequential YELLOW/RED/fall/tamper events across cameras by incident_id."""
    prio = {"GREEN": 1, "YELLOW": 2, "RED": 3}
    recent_rows = (
        db.query(Event)
        .options(joinedload(Event.camera))
        .filter(Event.deleted_at.is_(None), Event.incident_id.is_not(None))
        .order_by(Event.created_at.desc(), Event.id.desc())
        .limit(400)
        .all()
    )

    grouped: dict[str, List[Event]] = {}
    ordered_ids: List[str] = []
    for ev in recent_rows:
        inc_id = ev.incident_id
        if not inc_id:
            continue
        if inc_id not in grouped:
            if len(ordered_ids) >= limit:
                continue
            ordered_ids.append(inc_id)
            grouped[inc_id] = []
        grouped[inc_id].append(ev)

    results: List[IncidentGroupResponse] = []
    for inc_id in ordered_ids:
        evs = sorted(grouped[inc_id], key=lambda e: (ensure_utc_dt(e.created_at), e.id))
        max_lvl = "YELLOW"
        for e in evs:
            if prio.get(e.alert_level, 1) > prio.get(max_lvl, 1):
                max_lvl = e.alert_level
        if any(e.fall_detected for e in evs):
            max_lvl = "RED"

        cam_names: List[str] = []
        journey: List[IncidentStepResponse] = []
        for e in evs:
            cname = e.camera.name if e.camera else e.camera_id
            if cname not in cam_names:
                cam_names.append(cname)
            journey.append(
                IncidentStepResponse(
                    event_id=e.id,
                    camera_id=e.camera_id,
                    camera_name=cname,
                    created_at=ensure_utc_dt(e.created_at),
                    alert_level=AlertLevel(e.alert_level),
                    person_count=e.person_count,
                    fall_detected=bool(e.fall_detected),
                    acknowledged=bool(e.acknowledged),
                    thumbnail_url=sign_media_url(to_storage_url(e.thumbnail_path))
                    if e.thumbnail_path
                    else None,
                    annotated_image_url=sign_media_url(to_storage_url(e.annotated_image_path))
                    or "",
                    ai_description=e.ai_description or "",
                    notes=e.notes or "",
                )
            )

        results.append(
            IncidentGroupResponse(
                incident_id=inc_id,
                started_at=ensure_utc_dt(evs[0].created_at),
                ended_at=ensure_utc_dt(evs[-1].created_at),
                max_alert_level=AlertLevel(max_lvl),
                event_count=len(evs),
                acknowledged_all=all(e.acknowledged for e in evs),
                has_fall=any(e.fall_detected for e in evs),
                cameras=cam_names,
                journey=journey,
            )
        )
    return results


def acknowledge_incident(db: Session, incident_id: str, username: str) -> int:
    events = (
        db.query(Event)
        .filter(Event.incident_id == incident_id, Event.deleted_at.is_(None))
        .all()
    )
    if not events:
        return 0
    now = datetime.now(timezone.utc)
    for ev in events:
        ev.acknowledged = True
        ev.acknowledged_at = now
        ev.acknowledged_by = username
        db.add(ev)
    db.commit()
    return len(events)

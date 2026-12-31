"""Event query, keyset cursor pagination, full-text search, soft trash & thumbnail serialization (Phase 6)."""

import base64
import json
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import cv2
from PIL import Image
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
from app.services.cache_service import get_hot_cache
from app.services.camera_service import storage_url_to_path, to_storage_url


def _existing_storage_url(raw_path: Optional[str]) -> Optional[str]:
    if not raw_path:
        return None
    p = storage_url_to_path(raw_path)
    if p is not None and p.is_file():
        return sign_media_url(to_storage_url(raw_path))
    return None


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


def get_vn_day_bounds(
    date_str: Optional[str] = None,
    tz_name: Optional[str] = None,
) -> Tuple[str, datetime, datetime]:
    """Return `(YYYY-MM-DD, start_utc, end_utc)` for a calendar day in `Asia/Ho_Chi_Minh`."""
    settings = get_settings()
    tz = ZoneInfo(tz_name or settings.timezone)
    if date_str:
        local_day = datetime.strptime(date_str, "%Y-%m-%d").date()
    else:
        local_day = datetime.now(timezone.utc).astimezone(tz).date()
    start_utc = datetime.combine(local_day, time.min, tzinfo=tz).astimezone(timezone.utc)
    end_utc = datetime.combine(local_day, time.max, tzinfo=tz).astimezone(timezone.utc)
    return local_day.strftime("%Y-%m-%d"), start_utc, end_utc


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
    area_a = max(1e-6, (box_a[2] - box_a[0]) * (box_a[3] - box_a[1]))
    area_b = max(1e-6, (box_b[2] - box_b[0]) * (box_b[3] - box_b[1]))
    return inter / float(area_a + area_b - inter)


def _extract_normalized_fp_boxes(event: Event) -> List[List[float]]:
    """Extract normalized [0..1] bounding boxes from a false-positive event via fast image header read."""
    dets = _safe_json_list(event.detections_json)
    if not dets:
        return []
    w, h = 0, 0
    for cand_path in (event.raw_image_path, event.annotated_image_path):
        if cand_path and Path(cand_path).is_file():
            try:
                with Image.open(cand_path) as im:
                    w, h = im.size
                break
            except Exception:
                continue
    norm_boxes: List[List[float]] = []
    for d in dets:
        box = d.get("bbox")
        if not box or len(box) != 4:
            continue
        x1, y1, x2, y2 = [float(v) for v in box]
        if max(x2, y2) <= 1.05:
            nb = [
                round(max(0.0, min(1.0, x1)), 4),
                round(max(0.0, min(1.0, y1)), 4),
                round(max(0.0, min(1.0, x2)), 4),
                round(max(0.0, min(1.0, y2)), 4),
            ]
        elif w > 0 and h > 0:
            nb = [
                round(max(0.0, min(1.0, x1 / w)), 4),
                round(max(0.0, min(1.0, y1 / h)), 4),
                round(max(0.0, min(1.0, x2 / w)), 4),
                round(max(0.0, min(1.0, y2 / h)), 4),
            ]
        else:
            continue
        if nb[2] > nb[0] and nb[3] > nb[1]:
            norm_boxes.append(nb)
    return norm_boxes


def cluster_false_positive_zones(
    db: Session,
    camera_id: str,
    days: int = 14,
    iou_threshold: float = 0.50,
    min_occurrences: int = 3,
) -> List[Dict[str, Any]]:
    """Cluster 14-day overlapping false-positive bboxes (IoU >= 0.5, count >= 3) into suggested Ignore Zones."""
    cam = db.query(Camera).filter(Camera.id == camera_id).first()
    if cam is None:
        return []

    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    fp_events = (
        db.query(Event)
        .filter(
            Event.camera_id == camera_id,
            Event.deleted_at.is_(None),
            Event.is_false_positive.is_(True),
            Event.created_at >= cutoff,
        )
        .order_by(Event.created_at.desc())
        .limit(200)
        .all()
    )

    all_boxes: List[List[float]] = []
    for ev in fp_events:
        all_boxes.extend(_extract_normalized_fp_boxes(ev))

    # Also include normalized boxes persisted in static_fp_memory_json if events had trimmed files
    if not all_boxes:
        for hb in _safe_json_list(cam.static_fp_memory_json):
            if isinstance(hb, list) and len(hb) == 4:
                all_boxes.append([float(v) for v in hb])

    clusters: List[List[List[float]]] = []
    for box in all_boxes:
        placed = False
        for cl in clusters:
            mean_box = [
                sum(b[i] for b in cl) / len(cl) for i in range(4)
            ]
            if compute_iou(box, mean_box) >= iou_threshold:
                cl.append(box)
                placed = True
                break
        if not placed:
            clusters.append([box])

    # Check existing ignore polygons so we don't re-suggest zones already configured
    existing_ignore_boxes: List[List[float]] = []
    for poly in _safe_json_list(cam.roi_polygons_json):
        if isinstance(poly, dict) and poly.get("zone_type") == "ignore":
            pts = poly.get("points") or []
            if len(pts) >= 3:
                xs = [float(p[0]) for p in pts]
                ys = [float(p[1]) for p in pts]
                existing_ignore_boxes.append([min(xs), min(ys), max(xs), max(ys)])

    suggestions: List[Dict[str, Any]] = []
    clusters.sort(key=len, reverse=True)
    for idx, cl in enumerate(clusters):
        if len(cl) < min_occurrences:
            continue
        x1 = sum(b[0] for b in cl) / len(cl)
        y1 = sum(b[1] for b in cl) / len(cl)
        x2 = sum(b[2] for b in cl) / len(cl)
        y2 = sum(b[3] for b in cl) / len(cl)
        mean_box = [x1, y1, x2, y2]
        if any(compute_iou(mean_box, ex) >= iou_threshold for ex in existing_ignore_boxes):
            continue
        pad = 0.015
        suggestions.append(
            {
                "name": f"Vùng bỏ qua báo nhầm #{idx + 1} ({len(cl)} lần)",
                "zone_type": "ignore",
                "points": [
                    [max(0.0, round(x1 - pad, 4)), max(0.0, round(y1 - pad, 4))],
                    [min(1.0, round(x2 + pad, 4)), max(0.0, round(y1 - pad, 4))],
                    [min(1.0, round(x2 + pad, 4)), min(1.0, round(y2 + pad, 4))],
                    [max(0.0, round(x1 - pad, 4)), min(1.0, round(y2 + pad, 4))],
                ],
                "active_modes": ["home", "away", "night", "guest", "vacation"],
                "package_watch": False,
                "occurrences": len(cl),
            }
        )
    return suggestions


def record_false_positive_memory(db: Session, event: Event) -> None:
    """Track recurring static false-positive bounding boxes per camera; cluster 14d IoU>=0.5 (>=3 hits)."""
    cam = db.query(Camera).filter(Camera.id == event.camera_id).first()
    if cam is None:
        return

    norm_boxes = _extract_normalized_fp_boxes(event)
    if not norm_boxes:
        return

    norm_box = norm_boxes[0]
    history: List[List[float]] = [
        hb for hb in _safe_json_list(cam.static_fp_memory_json) if isinstance(hb, list) and len(hb) == 4
    ]
    history.append(norm_box)
    cam.static_fp_memory_json = json.dumps(history[-40:])
    db.add(cam)
    db.flush()

    suggestions = cluster_false_positive_zones(
        db=db,
        camera_id=event.camera_id,
        days=14,
        iou_threshold=0.50,
        min_occurrences=3,
    )
    matched_suggestion = None
    for sug in suggestions:
        pts = sug["points"]
        sbox = [pts[0][0], pts[0][1], pts[2][0], pts[2][1]]
        if compute_iou(norm_box, sbox) >= 0.45:
            matched_suggestion = {k: v for k, v in sug.items() if k != "occurrences"}
            break

    if matched_suggestion is None:
        # Check memory buffer if >= 3 overlapping hits accumulated
        overlap_hits = sum(1 for hb in history if compute_iou(norm_box, hb) >= 0.50)
        if overlap_hits >= 3:
            x1, y1, x2, y2 = norm_box
            pad = 0.015
            matched_suggestion = {
                "name": f"Vùng bỏ qua báo nhầm ({overlap_hits} lần)",
                "zone_type": "ignore",
                "points": [
                    [max(0.0, round(x1 - pad, 4)), max(0.0, round(y1 - pad, 4))],
                    [min(1.0, round(x2 + pad, 4)), max(0.0, round(y1 - pad, 4))],
                    [min(1.0, round(x2 + pad, 4)), min(1.0, round(y2 + pad, 4))],
                    [max(0.0, round(x1 - pad, 4)), min(1.0, round(y2 + pad, 4))],
                ],
                "active_modes": ["home", "away", "night", "guest", "vacation"],
                "package_watch": False,
            }

    if matched_suggestion is not None:
        event.suggested_ignore_zone_json = json.dumps(matched_suggestion)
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
        raw_image_url=_existing_storage_url(event.raw_image_path) or "",
        annotated_image_url=_existing_storage_url(event.annotated_image_path) or "",
        thumbnail_url=_existing_storage_url(event.thumbnail_path)
        or _existing_storage_url(event.annotated_image_path),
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
        risk_score=getattr(event, "risk_score", None),
        behavior_tag=getattr(event, "behavior_tag", None),
        scene_reasoning_vi=getattr(event, "scene_reasoning_vi", None),
        pose_fall_score=getattr(event, "pose_fall_score", None),
        pose_label=getattr(event, "pose_label", None),
        reid_match_score=getattr(event, "reid_match_score", None),
        reid_matched_camera=getattr(event, "reid_matched_camera", None),
        reid_match_camera=getattr(event, "reid_matched_camera", None),
        suggested_face_id=getattr(event, "suggested_face_id", None),
        suggested_face_name=getattr(event, "suggested_face_name", None),
        suggested_face_score=getattr(event, "suggested_face_score", None),
        spoof_risk_score=getattr(event, "spoof_risk_score", None),
        transient_single_frame=bool(getattr(event, "transient_single_frame", False)),
        llm_gate_decision=getattr(event, "llm_gate_decision", None),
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
    hour_start: Optional[int] = None,
    hour_end: Optional[int] = None,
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
        _d_lbl, start_dt, end_dt = get_vn_day_bounds(date_str, settings.timezone)
        query = query.filter(Event.created_at >= start_dt, Event.created_at <= end_dt)
    else:
        if start_date:
            _s_lbl, start_dt, _s_end = get_vn_day_bounds(start_date, settings.timezone)
            query = query.filter(Event.created_at >= start_dt)
        if end_date:
            _e_lbl, _e_start, end_dt = get_vn_day_bounds(end_date, settings.timezone)
            query = query.filter(Event.created_at <= end_dt)

    if hour is not None and 0 <= hour <= 23:
        target_day = (
            datetime.strptime(date_str, "%Y-%m-%d").date()
            if date_str
            else datetime.now(timezone.utc).astimezone(tz).date()
        )
        h_start = datetime.combine(target_day, time(hour=hour, minute=0, second=0), tzinfo=tz)
        h_end = h_start + timedelta(hours=1)
        query = query.filter(
            Event.created_at >= h_start.astimezone(timezone.utc),
            Event.created_at < h_end.astimezone(timezone.utc),
        )
    elif hour_start is not None or hour_end is not None:
        h0 = max(0, min(23, int(hour_start if hour_start is not None else 0)))
        h1 = max(h0, min(23, int(hour_end if hour_end is not None else h0)))
        target_day = (
            datetime.strptime(date_str, "%Y-%m-%d").date()
            if date_str
            else datetime.now(timezone.utc).astimezone(tz).date()
        )
        range_start = datetime.combine(target_day, time(hour=h0, minute=0, second=0), tzinfo=tz)
        range_end = datetime.combine(target_day, time(hour=h1, minute=59, second=59, microsecond=999999), tzinfo=tz)
        query = query.filter(
            Event.created_at >= range_start.astimezone(timezone.utc),
            Event.created_at <= range_end.astimezone(timezone.utc),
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


def get_events_summary(
    db: Session,
    camera_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Single-source-of-truth event counters & VN (+07:00) today breakdown matching `list_events`."""
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    today_str, start_utc, end_utc = get_vn_day_bounds(None, settings.timezone)

    active_q = db.query(Event).filter(Event.deleted_at.is_(None))
    trash_q = db.query(Event).filter(Event.deleted_at.is_not(None))
    if camera_id:
        active_q = active_q.filter(Event.camera_id == camera_id)
        trash_q = trash_q.filter(Event.camera_id == camera_id)

    active_total = int(active_q.count())
    trashed_count = int(trash_q.count())
    unhandled_count = int(active_q.filter(Event.acknowledged.is_(False)).count())
    attention_count = int(
        active_q.filter(
            Event.acknowledged.is_(False),
            Event.is_false_positive.is_(False),
            or_(Event.alert_level.in_(["RED", "YELLOW"]), Event.fall_detected.is_(True)),
        ).count()
    )
    family_need_review_count = int(
        active_q.filter(
            or_(
                Event.alert_level.in_(["RED", "YELLOW"]),
                Event.fall_detected.is_(True),
                Event.acknowledged.is_(False),
            )
        ).count()
    )
    starred_count = int(active_q.filter(Event.is_starred.is_(True)).count())
    false_positive_count = int(active_q.filter(Event.is_false_positive.is_(True)).count())
    fall_count = int(active_q.filter(Event.fall_detected.is_(True)).count())

    latest_row = active_q.order_by(Event.created_at.desc(), Event.id.desc()).first()
    latest_created_at = ensure_utc_dt(latest_row.created_at) if latest_row else None

    today_events = (
        active_q.filter(Event.created_at >= start_utc, Event.created_at <= end_utc)
        .order_by(Event.created_at.desc(), Event.id.desc())
        .all()
    )
    today_hourly = [{"hour": h, "count": 0, "red": 0} for h in range(24)]
    matrix_red = [0, 0, 0, 0]
    matrix_yellow = [0, 0, 0, 0]
    matrix_green = [0, 0, 0, 0]

    today_red = 0
    today_red_unhandled = 0
    today_yellow = 0
    today_green = 0
    today_fall = 0

    for ev in today_events:
        dt = ensure_utc_dt(ev.created_at)
        local_dt = dt.astimezone(tz)
        hr = local_dt.hour
        bucket = min(3, hr // 6)

        today_hourly[hr]["count"] += 1
        if ev.alert_level == "RED" or ev.fall_detected:
            today_hourly[hr]["red"] += 1
            matrix_red[bucket] += 1
        elif ev.alert_level == "YELLOW":
            matrix_yellow[bucket] += 1
        else:
            matrix_green[bucket] += 1

        if ev.alert_level == "RED":
            today_red += 1
            if not ev.acknowledged:
                today_red_unhandled += 1
        elif ev.alert_level == "YELLOW":
            today_yellow += 1
        else:
            today_green += 1

        if ev.fall_detected:
            today_fall += 1

    return {
        "today_date": today_str,
        "active_total": active_total,
        "trashed_count": trashed_count,
        "unhandled_count": unhandled_count,
        "attention_count": attention_count,
        "family_need_review_count": family_need_review_count,
        "starred_count": starred_count,
        "false_positive_count": false_positive_count,
        "fall_count": fall_count,
        "today_total": len(today_events),
        "today_red": today_red,
        "today_red_unhandled": today_red_unhandled,
        "today_yellow": today_yellow,
        "today_green": today_green,
        "today_fall": today_fall,
        "today_hourly": today_hourly,
        "risk_matrix": {
            "red": matrix_red,
            "yellow": matrix_yellow,
            "green": matrix_green,
        },
        "latest_event_created_at": latest_created_at.isoformat() if latest_created_at else None,
    }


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
                    risk_score=getattr(e, "risk_score", None),
                    behavior_tag=getattr(e, "behavior_tag", None),
                    reid_match_score=getattr(e, "reid_match_score", None),
                    reid_matched_camera=getattr(e, "reid_matched_camera", None),
                    reid_match_camera=getattr(e, "reid_matched_camera", None),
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


def _collect_event_storage_paths(event: Event) -> List[Path]:
    """Resolve only canonical file paths strictly inside settings.storage_dir."""
    settings = get_settings()
    storage_root = settings.storage_dir.resolve()
    candidates: List[Path] = []
    seen = set()

    def _add(raw_str: Optional[str]) -> None:
        if not raw_str:
            return
        p = storage_url_to_path(raw_str)
        if p is None:
            return
        try:
            resolved = p.resolve()
        except OSError:
            return
        if not resolved.is_relative_to(storage_root):
            return
        if resolved not in seen and resolved.is_file():
            seen.add(resolved)
            candidates.append(resolved)

    for p_str in (
        event.raw_image_path,
        event.annotated_image_path,
        event.thumbnail_path,
        event.vehicle_crop_path,
    ):
        _add(p_str)
    for fr in _safe_json_list(event.burst_frames_json):
        for key in ("raw_image_url", "annotated_image_url", "thumbnail_url"):
            _add(fr.get(key))
    return candidates


def purge_events(
    db: Session,
    mode: str,
    older_than_days: int = 30,
    include_starred: bool = False,
    dry_run: bool = True,
) -> dict:
    """Preview or permanently purge events + storage files while optionally preserving starred events."""
    q = db.query(Event)
    if mode == "trash":
        q = q.filter(Event.deleted_at.is_not(None))
    elif mode == "older_than_days":
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, older_than_days))
        q = q.filter(Event.created_at < cutoff)

    preserved_starred = 0
    if not include_starred:
        preserved_starred = int(q.filter(Event.is_starred.is_(True)).count())
        q = q.filter(Event.is_starred.is_(False))

    targets = q.all()
    unique_paths: set[Path] = set()
    total_bytes = 0
    for ev in targets:
        for p in _collect_event_storage_paths(ev):
            if p not in unique_paths:
                unique_paths.add(p)
                try:
                    total_bytes += p.stat().st_size
                except OSError:
                    pass

    deleted_events = 0
    deleted_files = 0
    if not dry_run:
        for p in unique_paths:
            try:
                p.unlink(missing_ok=True)
                deleted_files += 1
            except OSError:
                pass
        for ev in targets:
            db.delete(ev)
            deleted_events += 1
        db.flush()
        get_hot_cache().invalidate("events")
        get_hot_cache().invalidate("analytics")

    return {
        "dry_run": dry_run,
        "mode": mode,
        "matched_events": len(targets),
        "deleted_events": deleted_events,
        "deleted_files": deleted_files,
        "estimated_freed_mb": round(total_bytes / (1024 * 1024), 2),
        "preserved_starred": preserved_starred,
    }

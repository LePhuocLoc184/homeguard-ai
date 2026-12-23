"""Phase 4 Analytics: Aggregated event metrics for lightweight Dashboard charts."""

from datetime import datetime, timedelta, timezone
from typing import Dict
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Camera, Event, User
from app.services.auth_service import require_auth

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
def get_analytics_summary(
    days: int = Query(default=7, ge=1, le=90),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Return hourly (0-23h), daily severity breakdown, camera false-positive rates, and LLM latency."""
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    local_now = datetime.now(timezone.utc).astimezone(tz)
    start_local = (local_now - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_utc = start_local.astimezone(timezone.utc)

    events = db.query(Event).filter(Event.created_at >= start_utc).all()
    cameras = {c.id: c.name for c in db.query(Camera).all()}

    hourly_counts = [0] * 24
    daily_map: Dict[str, dict] = {}
    for i in range(days):
        d_str = (start_local + timedelta(days=i)).strftime("%Y-%m-%d")
        daily_map[d_str] = {
            "date": d_str,
            "RED": 0,
            "YELLOW": 0,
            "GREEN": 0,
            "fall": 0,
            "total": 0,
        }

    cam_stats: Dict[str, dict] = {}
    latencies = []

    for ev in events:
        dt = ev.created_at
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        local_dt = dt.astimezone(tz)
        hourly_counts[local_dt.hour] += 1

        day_key = local_dt.strftime("%Y-%m-%d")
        if day_key in daily_map:
            daily_map[day_key][ev.alert_level] = daily_map[day_key].get(ev.alert_level, 0) + 1
            if ev.fall_detected:
                daily_map[day_key]["fall"] += 1
            daily_map[day_key]["total"] += 1

        cs = cam_stats.setdefault(
            ev.camera_id,
            {
                "camera_id": ev.camera_id,
                "camera_name": cameras.get(ev.camera_id, ev.camera_id),
                "total": 0,
                "false_positive": 0,
            },
        )
        cs["total"] += 1
        if ev.is_false_positive:
            cs["false_positive"] += 1

        if ev.vision_latency_ms is not None and ev.vision_latency_ms > 0:
            latencies.append(ev.vision_latency_ms)

    camera_fp_rates = []
    for cs in cam_stats.values():
        rate = round((cs["false_positive"] / cs["total"]) * 100, 1) if cs["total"] else 0.0
        camera_fp_rates.append({**cs, "false_positive_rate": rate})

    return {
        "days": days,
        "total_events": len(events),
        "hourly_distribution": [{"hour": h, "count": hourly_counts[h]} for h in range(24)],
        "daily_breakdown": list(daily_map.values()),
        "camera_false_positive_rates": camera_fp_rates,
        "avg_vision_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
        "vision_calls_in_window": len(latencies),
    }

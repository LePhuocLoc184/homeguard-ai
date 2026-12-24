"""Phase 4-6 Analytics: Hourly/Daily breakdown, Camera Reliability Score & Today Activity Strip."""

from datetime import datetime, timedelta, timezone
from typing import Dict
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Camera, Event, User
from app.services.auth_service import require_auth
from app.services.cache_service import get_hot_cache

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/summary")
def get_analytics_summary(
    request: Request,
    days: int = Query(default=7, ge=1, le=90),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    """Return hourly, daily, today 24h activity, camera FP rates, and 7-day Camera Reliability Scores (ETag cached)."""
    cache = get_hot_cache()
    cache_key = f"analytics:{days}"
    cached = cache.get_micro_cache(cache_key, ttl_s=15.0)
    if cached is not None:
        etag, payload = cached
        if request.headers.get("if-none-match") == etag:
            return Response(
                status_code=status.HTTP_304_NOT_MODIFIED,
                headers={"ETag": etag, "Cache-Control": "no-cache"},
            )
        return JSONResponse(content=payload, headers={"ETag": etag, "Cache-Control": "no-cache"})
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    local_now = datetime.now(timezone.utc).astimezone(tz)
    start_local = (local_now - timedelta(days=days - 1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    start_utc = start_local.astimezone(timezone.utc)
    today_str = local_now.strftime("%Y-%m-%d")

    events = (
        db.query(Event)
        .filter(Event.created_at >= start_utc, Event.deleted_at.is_(None))
        .all()
    )
    cameras = db.query(Camera).order_by(Camera.created_at.asc()).all()
    cam_names = {c.id: c.name for c in cameras}

    hourly_counts = [0] * 24
    today_hourly = [{"hour": h, "count": 0, "red": 0} for h in range(24)]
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
        if day_key == today_str:
            today_hourly[local_dt.hour]["count"] += 1
            if ev.alert_level == "RED" or ev.fall_detected:
                today_hourly[local_dt.hour]["red"] += 1

        if day_key in daily_map:
            daily_map[day_key][ev.alert_level] = daily_map[day_key].get(ev.alert_level, 0) + 1
            if ev.fall_detected:
                daily_map[day_key]["fall"] += 1
            daily_map[day_key]["total"] += 1

        cs = cam_stats.setdefault(
            ev.camera_id,
            {
                "camera_id": ev.camera_id,
                "camera_name": cam_names.get(ev.camera_id, ev.camera_id),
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

    # Phase 6: Camera Reliability Score (7-day operational score 0-100 + recommendation)
    camera_reliability = []
    for cam in cameras:
        cs = cam_stats.get(cam.id, {"total": 0, "false_positive": 0})
        fp_rate = round((cs["false_positive"] / cs["total"]) * 100, 1) if cs["total"] else 0.0
        offline_cnt = int(cam.offline_events_count or 0)
        drift_sec = cam.clock_drift_seconds or 0
        drift_bad = abs(drift_sec) > settings.clock_drift_warn_seconds

        score = 100.0
        score -= min(40.0, fp_rate * 0.8)
        score -= min(30.0, offline_cnt * 8.0)
        if cam.is_offline:
            score -= 15.0
        if drift_bad:
            score -= 10.0
        score = round(max(0.0, min(100.0, score)), 1)

        uptime_est = round(max(0.0, 100.0 - offline_cnt * 2.5 - (10.0 if cam.is_offline else 0.0)), 1)
        recs = []
        if fp_rate >= 25.0 and cs["total"] >= 3:
            recs.append(f"Tỉ lệ báo nhầm {fp_rate}% — cân nhắc vẽ vùng Ignore Mask hoặc tăng Confidence")
        if offline_cnt > 0 or cam.is_offline:
            recs.append(f"Mất kết nối {offline_cnt} lần — kiểm tra Wi-Fi/nguồn hoặc đặt timeout lớn hơn")
        if drift_bad:
            recs.append(f"Lệch giờ {drift_sec}s — hãy bật đồng bộ NTP trên camera")
        if not recs:
            recs.append("Hoạt động ổn định, độ tin cậy tốt.")

        camera_reliability.append(
            {
                "camera_id": cam.id,
                "camera_name": cam.name,
                "reliability_score": score,
                "uptime_pct": uptime_est,
                "offline_events": offline_cnt,
                "false_positive_rate": fp_rate,
                "total_events": cs["total"],
                "clock_drift_seconds": cam.clock_drift_seconds,
                "recommendation_vi": " • ".join(recs),
            }
        )

    payload = {
        "days": days,
        "total_events": len(events),
        "hourly_distribution": [{"hour": h, "count": hourly_counts[h]} for h in range(24)],
        "today_hourly": today_hourly,
        "daily_breakdown": list(daily_map.values()),
        "camera_false_positive_rates": camera_fp_rates,
        "camera_reliability": camera_reliability,
        "avg_vision_latency_ms": round(sum(latencies) / len(latencies)) if latencies else 0,
        "vision_calls_in_window": len(latencies),
    }
    etag = cache.set_micro_cache(cache_key, payload)
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={"ETag": etag, "Cache-Control": "no-cache"},
        )
    return JSONResponse(content=payload, headers={"ETag": etag, "Cache-Control": "no-cache"})

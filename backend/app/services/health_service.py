"""F05 + Phase 5-6 Disk Guard, Reliability Counters & Maintenance Auto-Resume."""

import asyncio
import logging
import shutil
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.database import db_session
from app.models import Camera, SystemState
from app.services.cache_service import get_hot_cache
from app.services.notification_service import create_notification
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def check_camera_health_once() -> int:
    """Detect offline cameras, expire Maintenance Mode windows, and check VPS disk space."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    newly_offline = 0
    telegram = get_telegram_service()

    with db_session() as db:
        state = db.query(SystemState).filter(SystemState.id == 1).first()

        # Check whole-house Maintenance Mode expiry
        if state is not None and state.maintenance_until is not None:
            if now >= _ensure_utc(state.maintenance_until):
                prev_note = state.maintenance_note
                state.maintenance_until = None
                state.maintenance_note = ""
                db.add(state)
                telegram.send_text_sync(
                    f"✅ [HẾT BẢO TRÌ TOÀN NHÀ] Hệ thống đã tự bật lại cảnh báo bình thường"
                    + (f" ({prev_note})." if prev_note else ".")
                )
                create_notification(
                    db,
                    category="system",
                    severity="info",
                    title="Hết thời gian bảo trì toàn nhà",
                    body="Hệ thống đã tự động bật lại cảnh báo bình thường"
                    + (f" ({prev_note})." if prev_note else "."),
                    deep_link="/?tab=overview",
                    actions=[],
                )
                get_hot_cache().invalidate("state")
                get_sse_hub().publish_threadsafe("mode_changed", {"maintenance_until": None})

        cameras = db.query(Camera).all()
        for cam in cameras:
            # Check per-camera Maintenance Mode expiry
            if cam.maintenance_until is not None and now >= _ensure_utc(cam.maintenance_until):
                prev_note = cam.maintenance_note
                cam.maintenance_until = None
                cam.maintenance_note = ""
                db.add(cam)
                telegram.send_text_sync(
                    f"✅ [HẾT BẢO TRÌ CAMERA] '{cam.name}' ({cam.id}) đã tự bật lại cảnh báo"
                    + (f" ({prev_note})." if prev_note else ".")
                )
                create_notification(
                    db,
                    category="system",
                    severity="info",
                    title=f"Hết bảo trì: {cam.name}",
                    body="Camera đã tự bật lại cảnh báo bình thường"
                    + (f" ({prev_note})." if prev_note else "."),
                    camera_id=cam.id,
                    deep_link="/?tab=cameras",
                    actions=[],
                )
                get_hot_cache().invalidate("cameras", "state")
                get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": cam.id})

            if not (cam.is_active and cam.heartbeat_enabled):
                continue

            reference_time = cam.last_seen_at or cam.created_at
            if reference_time is None:
                continue
            reference_time = _ensure_utc(reference_time)

            timeout_delta = timedelta(minutes=max(cam.offline_timeout_minutes, 1))
            if (now - reference_time) > timeout_delta and not cam.is_offline:
                cam.is_offline = True
                cam.offline_alerted_at = now
                cam.offline_events_count = int(cam.offline_events_count or 0) + 1
                newly_offline += 1
                msg = (
                    f"[OFFLINE] Camera '{cam.name}' ({cam.id}) mất kết nối!\n"
                    f"Lần cuối nhận ảnh: {reference_time.strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
                    f"Ngưỡng timeout: {cam.offline_timeout_minutes} phút."
                )
                logger.warning(msg.replace("\n", " | "))
                telegram.send_text_sync(msg)
                create_notification(
                    db,
                    category="offline",
                    severity="red",
                    title=f"Camera mất kết nối: {cam.name}",
                    body=f"Không nhận ảnh mới quá {cam.offline_timeout_minutes} phút.",
                    camera_id=cam.id,
                    deep_link="/?tab=cameras",
                    actions=[],
                )
                get_hot_cache().invalidate("cameras", "state")
                get_sse_hub().publish_threadsafe(
                    "camera_updated", {"camera_id": cam.id, "is_offline": True}
                )

        # Low disk (<15%) proactive warning once per day
        disk = shutil.disk_usage(str(settings.storage_dir))
        if disk.total > 0:
            free_pct = (disk.free / disk.total) * 100.0
            today_str = now.astimezone(ZoneInfo(settings.timezone)).strftime("%Y-%m-%d")
            if (
                state is not None
                and free_pct < settings.low_disk_warn_percent
                and state.low_disk_alerted_date != today_str
            ):
                state.low_disk_alerted_date = today_str
                db.add(state)
                telegram.send_text_sync(
                    f"⚠️ [CẢNH BÁO Ổ ĐĨA VPS] Dung lượng trống chỉ còn {free_pct:.1f}% "
                    f"({disk.free / (1024**3):.2f} GB). Hãy kiểm tra hoặc dọn ảnh cũ!"
                )
                create_notification(
                    db,
                    category="system",
                    severity="red",
                    title=f"Ổ đĩa còn thấp ({free_pct:.1f}%)",
                    body=f"Dung lượng trống còn {disk.free / (1024**3):.2f} GB. Nên dọn ảnh cũ trong Quản trị.",
                    deep_link="/?tab=system",
                    actions=[],
                )

    return newly_offline


async def health_check_worker(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    interval = max(settings.health_check_interval_seconds, 15)

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(check_camera_health_once)
        except Exception as exc:
            logger.error("Camera health check worker error: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

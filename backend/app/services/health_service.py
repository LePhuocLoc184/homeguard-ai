"""F05: Background camera heartbeat / offline health-check worker."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import db_session
from app.models import Camera
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)


def check_camera_health_once() -> int:
    """Detect cameras that missed their heartbeat window and send a single offline alert."""
    now = datetime.now(timezone.utc)
    newly_offline = 0
    telegram = get_telegram_service()

    with db_session() as db:
        cameras = (
            db.query(Camera)
            .filter(Camera.is_active.is_(True), Camera.heartbeat_enabled.is_(True))
            .all()
        )
        for cam in cameras:
            reference_time = cam.last_seen_at or cam.created_at
            if reference_time is None:
                continue
            if reference_time.tzinfo is None:
                reference_time = reference_time.replace(tzinfo=timezone.utc)

            timeout_delta = timedelta(minutes=max(cam.offline_timeout_minutes, 1))
            if (now - reference_time) > timeout_delta and not cam.is_offline:
                cam.is_offline = True
                cam.offline_alerted_at = now
                newly_offline += 1
                msg = (
                    f"[OFFLINE] Camera '{cam.name}' ({cam.id}) mat ket noi!\n"
                    f"Lan cuoi nhan anh: {reference_time.strftime('%Y-%m-%d %H:%M:%S UTC')}\n"
                    f"Nguong timeout: {cam.offline_timeout_minutes} phut."
                )
                logger.warning(msg.replace("\n", " | "))
                telegram.send_text_sync(msg)
                get_sse_hub().publish_threadsafe(
                    "camera_updated", {"camera_id": cam.id, "is_offline": True}
                )

    return newly_offline


async def health_check_worker(stop_event: asyncio.Event) -> None:
    settings = get_settings()
    interval = max(settings.health_check_interval_seconds, 15)

    while not stop_event.is_set():
        try:
            check_camera_health_once()
        except Exception as exc:
            logger.error("Camera health check worker error: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

"""Background auto-retention job to prune old snapshots and SQLite records."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.config import get_settings
from app.database import db_session
from app.models import Event

logger = logging.getLogger(__name__)


def cleanup_old_events(retention_days: int) -> int:
    """Delete events and associated image files older than `retention_days`."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=retention_days)
    deleted_count = 0

    with db_session() as db:
        old_events = db.query(Event).filter(Event.created_at < cutoff).all()
        for event in old_events:
            for path_str in (event.raw_image_path, event.annotated_image_path):
                if path_str:
                    Path(path_str).unlink(missing_ok=True)
            db.delete(event)
            deleted_count += 1

    if deleted_count > 0:
        logger.info(
            "Auto-retention cleaned up %d events older than %d days.",
            deleted_count,
            retention_days,
        )
    return deleted_count


async def retention_worker(stop_event: asyncio.Event) -> None:
    """Periodically run cleanup_old_events until stop_event is set."""
    settings = get_settings()
    interval_seconds = max(settings.retention_interval_hours, 1) * 3600

    while not stop_event.is_set():
        try:
            cleanup_old_events(settings.retention_days)
        except Exception as exc:
            logger.error("Auto-retention job failed: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            continue

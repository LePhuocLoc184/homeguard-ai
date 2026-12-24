"""Background auto-retention job to prune expired records & permanently empty soft-deleted trash (Phase 6)."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app.config import get_settings
from app.database import db_session
from app.models import Event
from app.services.event_service import unlink_event_files

logger = logging.getLogger(__name__)


def cleanup_old_events(retention_days: int) -> int:
    """Delete expired non-starred events AND trash items older than TRASH_RETENTION_DAYS."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=retention_days)
    trash_cutoff = now - timedelta(days=max(1, settings.trash_retention_days))
    deleted_count = 0

    with db_session() as db:
        # 1. Expired active events (not starred)
        old_events = (
            db.query(Event)
            .filter(
                Event.created_at < cutoff,
                Event.is_starred.is_(False),
                Event.deleted_at.is_(None),
            )
            .all()
        )
        # 2. Soft-deleted trash items past trash retention window
        expired_trash = (
            db.query(Event)
            .filter(
                Event.deleted_at.is_not(None),
                Event.deleted_at < trash_cutoff,
            )
            .all()
        )

        for event in [*old_events, *expired_trash]:
            unlink_event_files(event)
            db.delete(event)
            deleted_count += 1

    if deleted_count > 0:
        logger.info(
            "Auto-retention cleaned %d events (retention=%dd, trash=%dd).",
            deleted_count,
            retention_days,
            settings.trash_retention_days,
        )
    return deleted_count


async def retention_worker(stop_event: asyncio.Event) -> None:
    """Periodically run cleanup_old_events in a worker thread without blocking the event loop."""
    settings = get_settings()
    interval_seconds = max(settings.retention_interval_hours, 1) * 3600

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(cleanup_old_events, settings.retention_days)
        except Exception as exc:
            logger.error("Auto-retention job failed: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            continue

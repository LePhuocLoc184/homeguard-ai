"""Background auto-retention job to prune expired records & permanently empty soft-deleted trash (Phase 6)."""

import asyncio
import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Set

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, FaceEmbedding
from app.services.cache_service import get_hot_cache
from app.services.camera_service import storage_url_to_path
from app.services.event_service import unlink_event_files
from app.services.notification_service import cleanup_old_notifications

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
        get_hot_cache().invalidate("events", "state")
        logger.info(
            "Auto-retention cleaned %d events (retention=%dd, trash=%dd).",
            deleted_count,
            retention_days,
            settings.trash_retention_days,
        )
    return deleted_count


def cleanup_orphan_storage_files(
    db: Session, dry_run: bool = True, min_age_hours: int = 24
) -> dict:
    """Scan storage_dir for files unreferenced by events/cameras/faces older than min_age_hours."""
    settings = get_settings()
    storage_root = settings.storage_dir.resolve()
    if not storage_root.exists():
        return {
            "dry_run": dry_run,
            "min_age_hours": min_age_hours,
            "scanned_files": 0,
            "orphan_count": 0,
            "orphan_bytes": 0,
            "deleted_count": 0,
            "freed_mb": 0.0,
            "sample_paths": [],
        }

    referenced: Set[Path] = set()

    def _add_ref(p_str: str | None) -> None:
        if not p_str:
            return
        p = storage_url_to_path(p_str)
        if p is None:
            cand = Path(p_str)
            p = cand if cand.is_absolute() else (storage_root.parent / cand)
        try:
            referenced.add(p.resolve())
        except OSError:
            pass

    for raw_p, ann_p, th_p, veh_p, burst_raw in db.query(
        Event.raw_image_path,
        Event.annotated_image_path,
        Event.thumbnail_path,
        Event.vehicle_crop_path,
        Event.burst_frames_json,
    ).all():
        _add_ref(raw_p)
        _add_ref(ann_p)
        _add_ref(th_p)
        _add_ref(veh_p)
        try:
            for fr in json.loads(burst_raw or "[]"):
                if isinstance(fr, dict):
                    _add_ref(fr.get("raw_image_url"))
                    _add_ref(fr.get("annotated_image_url"))
                    _add_ref(fr.get("thumbnail_url"))
        except (ValueError, TypeError):
            pass

    for snap_p, ref_p in db.query(
        Camera.last_snapshot_path, Camera.tamper_reference_path
    ).all():
        _add_ref(snap_p)
        _add_ref(ref_p)

    for (sample_p,) in db.query(FaceEmbedding.sample_image_path).all():
        _add_ref(sample_p)

    cutoff_ts = datetime.now(timezone.utc).timestamp() - max(0, min_age_hours) * 3600.0
    scanned_files = 0
    orphan_paths: list[Path] = []
    orphan_bytes = 0

    for item in storage_root.rglob("*"):
        if not item.is_file():
            continue
        scanned_files += 1
        try:
            resolved = item.resolve()
            if resolved in referenced:
                continue
            st = resolved.stat()
            if min_age_hours > 0 and st.st_mtime > cutoff_ts:
                continue
            orphan_paths.append(resolved)
            orphan_bytes += st.st_size
        except OSError:
            continue

    deleted_count = 0
    if not dry_run:
        for op in orphan_paths:
            try:
                op.unlink(missing_ok=True)
                deleted_count += 1
            except OSError:
                continue

    sample_paths = []
    for op in orphan_paths[:20]:
        try:
            sample_paths.append(op.relative_to(storage_root).as_posix())
        except ValueError:
            sample_paths.append(op.name)

    return {
        "dry_run": dry_run,
        "min_age_hours": min_age_hours,
        "scanned_files": scanned_files,
        "orphan_count": len(orphan_paths),
        "orphan_bytes": orphan_bytes,
        "deleted_count": deleted_count,
        "freed_mb": round(orphan_bytes / (1024 * 1024), 2),
        "sample_paths": sample_paths,
    }


async def retention_worker(stop_event: asyncio.Event) -> None:
    """Periodically run cleanup_old_events in a worker thread without blocking the event loop."""
    settings = get_settings()
    interval_seconds = max(settings.retention_interval_hours, 1) * 3600

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(cleanup_old_events, settings.retention_days)
            await asyncio.to_thread(cleanup_old_notifications, settings.retention_days)
        except Exception as exc:
            logger.error("Auto-retention job failed: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval_seconds)
        except asyncio.TimeoutError:
            continue

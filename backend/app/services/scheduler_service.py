"""F14: Background scheduler for automatic house-mode transitions."""

import asyncio
import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.database import db_session
from app.models import HouseModeSchedule, SystemState
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)


def evaluate_schedules_once() -> int:
    """Check enabled schedules against current local time and switch house mode if due."""
    settings = get_settings()
    local_now = datetime.now(timezone.utc).astimezone(ZoneInfo(settings.timezone))
    current_hhmm = local_now.strftime("%H:%M")
    today_str = local_now.strftime("%Y-%m-%d")
    weekday = local_now.weekday()
    triggered_count = 0

    with db_session() as db:
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if state is None:
            return 0

        schedules = (
            db.query(HouseModeSchedule)
            .filter(HouseModeSchedule.is_enabled.is_(True))
            .order_by(HouseModeSchedule.id.asc())
            .all()
        )

        for sched in schedules:
            if sched.last_triggered_date == today_str:
                continue
            try:
                days = json.loads(sched.days_of_week_json or "[]")
            except (ValueError, TypeError):
                days = [0, 1, 2, 3, 4, 5, 6]

            if weekday not in days:
                continue
            if sched.trigger_time != current_hhmm:
                continue

            sched.last_triggered_date = today_str
            old_mode = state.house_mode
            state.house_mode = sched.target_mode
            state.updated_by = f"schedule:{sched.name}"
            triggered_count += 1

            logger.info(
                "Schedule '%s' switched house mode: %s -> %s (%s)",
                sched.name,
                old_mode,
                sched.target_mode,
                current_hhmm,
            )
            if state.schedule_notify_telegram:
                get_telegram_service().send_text_sync(
                    f"[LICH TU DONG] '{sched.name}' ({current_hhmm}): "
                    f"Da chuyen che do nha sang {sched.target_mode.upper()}."
                )

    return triggered_count


async def schedule_worker(stop_event: asyncio.Event) -> None:
    """Periodically evaluate house-mode schedules until stop_event is set."""
    settings = get_settings()
    interval = max(settings.schedule_check_interval_seconds, 15)

    while not stop_event.is_set():
        try:
            evaluate_schedules_once()
        except Exception as exc:
            logger.error("Schedule worker error: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

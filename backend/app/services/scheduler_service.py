"""F14 + Phase 4 Daily Digest: Background scheduler for house-mode rules and daily summary."""

import asyncio
import json
import logging
import shutil
from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, HouseModeSchedule, SystemState
from app.services.cache_service import get_hot_cache
from app.services.notification_service import create_notification
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)


def build_daily_digest_text(db: Session) -> str:
    """Build concise Vietnamese daily summary for Telegram /digest and 21:00 digest."""
    settings = get_settings()
    tz = ZoneInfo(settings.timezone)
    local_now = datetime.now(timezone.utc).astimezone(tz)
    start_local = datetime.combine(local_now.date(), time.min, tzinfo=tz)
    start_utc = start_local.astimezone(timezone.utc)

    events = (
        db.query(Event)
        .filter(Event.created_at >= start_utc, Event.deleted_at.is_(None))
        .all()
    )
    red_cnt = sum(1 for e in events if e.alert_level == "RED")
    yellow_cnt = sum(1 for e in events if e.alert_level == "YELLOW")
    green_cnt = sum(1 for e in events if e.alert_level == "GREEN")
    fall_cnt = sum(1 for e in events if e.fall_detected)
    fp_cnt = sum(1 for e in events if e.is_false_positive)

    offline_cams = [
        c.name for c in db.query(Camera).filter(Camera.is_active.is_(True), Camera.is_offline.is_(True)).all()
    ]
    state = db.query(SystemState).filter(SystemState.id == 1).first()
    llm_used = state.vision_daily_calls if state else 0
    mode = state.house_mode.upper() if state else "AWAY"

    usage = shutil.disk_usage(".")
    free_pct = round((usage.free / usage.total) * 100, 1) if usage.total > 0 else 0.0

    lines = [
        f"📊 BÁO CÁO NGÀY {local_now.strftime('%d/%m/%Y')} — HomeGuard AI",
        f"• Chế độ hiện tại: {mode}",
        f"• Tổng sự kiện: {len(events)} (RED: {red_cnt} | YELLOW: {yellow_cnt} | GREEN: {green_cnt})",
        f"• Nghi vấn té ngã: {fall_cnt} | Báo nhầm: {fp_cnt}",
        f"• Camera đang offline: {', '.join(offline_cams) if offline_cams else 'Không có'}",
        f"• Quota Vision LLM: {llm_used}/{settings.vision_llm_max_daily_calls}",
        f"• Dung lượng đĩa trống: {free_pct}% ({usage.free / (1024**3):.2f} GB)",
    ]
    return "\n".join(lines)


def _ensure_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def evaluate_schedules_once() -> int:
    """Check exit delay, auto-revert, scheduled rules, vacation/daily digests & night-watch."""
    settings = get_settings()
    now_utc = datetime.now(timezone.utc)
    local_now = now_utc.astimezone(ZoneInfo(settings.timezone))
    current_hhmm = local_now.strftime("%H:%M")
    today_str = local_now.strftime("%Y-%m-%d")
    weekday = local_now.weekday()
    triggered_count = 0

    with db_session() as db:
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if state is None:
            return 0

        # 1. Exit Delay activation
        if state.pending_house_mode and state.pending_mode_at is not None:
            if now_utc >= _ensure_utc(state.pending_mode_at):
                new_mode = state.pending_house_mode
                by_who = state.pending_mode_by or "exit_delay"
                state.house_mode = new_mode
                state.updated_by = f"delay:{by_who}"
                state.pending_house_mode = None
                state.pending_mode_at = None
                state.pending_mode_by = None
                triggered_count += 1
                get_hot_cache().invalidate("state")
                get_sse_hub().publish_threadsafe(
                    "mode_changed",
                    {"house_mode": new_mode, "updated_by": state.updated_by},
                )
                if state.schedule_notify_telegram:
                    get_telegram_service().send_text_sync(
                        f"⏱️ [HẾT ĐẾM NGƯỢC] Nhà đã chính thức chuyển sang chế độ {new_mode.upper()}."
                    )
                    create_notification(
                        db,
                        category="mode",
                        severity="info",
                        title=f"Hết đếm ngược → {new_mode.upper()}",
                        body=f"Hệ thống đã chính thức chuyển sang chế độ {new_mode.upper()}.",
                        deep_link="/?tab=overview",
                        actions=[],
                    )

        # 2. Temporary Mode Auto-Revert
        if state.revert_to_mode and state.revert_at is not None:
            if now_utc >= _ensure_utc(state.revert_at):
                rev_mode = state.revert_to_mode
                state.house_mode = rev_mode
                state.updated_by = "auto_revert"
                state.revert_to_mode = None
                state.revert_at = None
                triggered_count += 1
                get_hot_cache().invalidate("state")
                get_sse_hub().publish_threadsafe(
                    "mode_changed",
                    {"house_mode": rev_mode, "updated_by": "auto_revert"},
                )
                if state.schedule_notify_telegram:
                    get_telegram_service().send_text_sync(
                        f"🔄 [TỰ HOÀN NGUYÊN] Đã chuyển chế độ nhà trở lại {rev_mode.upper()}."
                    )
                    create_notification(
                        db,
                        category="mode",
                        severity="info",
                        title=f"Tự hoàn nguyên → {rev_mode.upper()}",
                        body=f"Đã kết thúc chế độ tạm thời và trở về {rev_mode.upper()}.",
                        deep_link="/?tab=overview",
                        actions=[],
                    )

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

            if weekday not in days or sched.trigger_time != current_hhmm:
                continue

            sched.last_triggered_date = today_str
            state.house_mode = sched.target_mode
            state.pending_house_mode = None
            state.pending_mode_at = None
            state.pending_mode_by = None
            state.updated_by = f"schedule:{sched.name}"
            triggered_count += 1
            get_hot_cache().invalidate("state")

            get_sse_hub().publish_threadsafe(
                "mode_changed",
                {"house_mode": sched.target_mode, "updated_by": state.updated_by},
            )
            if state.schedule_notify_telegram:
                get_telegram_service().send_text_sync(
                    f"[LICH TU DONG] '{sched.name}' ({current_hhmm}): "
                    f"Da chuyen che do nha sang {sched.target_mode.upper()}."
                )
                create_notification(
                    db,
                    category="mode",
                    severity="info",
                    title=f"Lịch tự động: {sched.name}",
                    body=f"Lúc {current_hhmm} đã chuyển nhà sang chế độ {sched.target_mode.upper()}.",
                    deep_link="/?tab=schedules",
                    actions=[],
                )

        # 3. Daily Digest (evening, e.g. 21:00 VN)
        if (
            state.daily_digest_enabled
            and state.daily_digest_time == current_hhmm
            and state.last_digest_date != today_str
        ):
            state.last_digest_date = today_str
            digest_text = build_daily_digest_text(db)
            get_telegram_service().send_text_sync(digest_text)
            create_notification(
                db,
                category="digest",
                severity="info",
                title=f"Báo cáo ngày {local_now.strftime('%d/%m/%Y')}",
                body=digest_text,
                deep_link="/?tab=analytics",
                actions=[],
            )

        # 4. Vacation mode morning digest (07:30 VN)
        if (
            state.house_mode == "vacation"
            and current_hhmm == "07:30"
            and state.last_vacation_morning_date != today_str
        ):
            state.last_vacation_morning_date = today_str
            digest_text = build_daily_digest_text(db)
            get_telegram_service().send_text_sync(
                f"✈️ [VACATION 07:30]\n{digest_text}"
            )
            create_notification(
                db,
                category="digest",
                severity="info",
                title=f"Báo cáo sáng Du lịch ({local_now.strftime('%d/%m')})",
                body=digest_text,
                deep_link="/?tab=analytics",
                actions=[],
            )

        # 5. Night-Watch Check (if still 'home' at configured night_watch_time VN)
        if (
            state.night_watch_enabled
            and state.house_mode == "home"
            and (state.night_watch_time or "23:00") == current_hhmm
            and state.last_night_watch_date != today_str
        ):
            state.last_night_watch_date = today_str
            get_telegram_service().send_night_watch_prompt_sync(current_hhmm)
            create_notification(
                db,
                category="night_watch",
                severity="yellow",
                title=f"Nhắc Night-Watch ({current_hhmm})",
                body="Nhà vẫn đang ở chế độ Ở NHÀ. Bật Ngủ đêm để giám sát sân và cổng?",
                deep_link="/?open=notifications",
                actions=["nw_night", "nw_skip"],
            )

    return triggered_count


async def schedule_worker(stop_event: asyncio.Event) -> None:
    """Periodically evaluate house-mode delays, schedules, and digests."""
    interval = 5

    while not stop_event.is_set():
        try:
            await asyncio.to_thread(evaluate_schedules_once)
        except Exception as exc:
            logger.error("Schedule worker error: %s", exc)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue

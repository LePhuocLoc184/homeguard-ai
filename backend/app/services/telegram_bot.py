"""Telegram Bot ('Quản gia AI') with Phase 2-4 buttons, /digest, suspicious flags, and feedback."""

import asyncio
import html
import logging
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, SystemState
from app.services.assistant_service import get_assistant_service

logger = logging.getLogger(__name__)


class TelegramBotService:
    """Manages Telegram bot lifecycle, commands, interactive callbacks, and F20 chat."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._app: Optional[Application] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._started = False

    @property
    def is_configured(self) -> bool:
        return bool(
            self._settings.telegram_enabled
            and self._settings.telegram_bot_token.strip()
        )

    def _is_authorized(self, update: Update) -> bool:
        allowed = self._settings.allowed_chat_id_list
        if not allowed:
            logger.warning("Rejected Telegram interaction because ALLOWED_CHAT_IDS is empty.")
            return False

        chat_id = update.effective_chat.id if update.effective_chat else None
        user_id = update.effective_user.id if update.effective_user else None
        if chat_id in allowed or user_id in allowed:
            return True

        logger.warning(
            "Unauthorized Telegram access attempt: chat_id=%s user_id=%s",
            chat_id,
            user_id,
        )
        return False

    def _fmt_local(self, dt: datetime) -> str:
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(ZoneInfo(self._settings.timezone)).strftime("%H:%M %d/%m")

    async def _cmd_help(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or update.message is None:
            return
        await update.message.reply_text(
            "HomeGuard AI - Quản gia AI\n"
            "/status - Xem chế độ nhà & trạng thái camera\n"
            "/home - Chuyển chế độ Ở nhà (tắt báo động)\n"
            "/away - Chuyển chế độ Vắng nhà\n"
            "/night - Chuyển chế độ Ngủ đêm\n"
            "/guest - Chuyển chế độ Có khách (hạ báo cổng xuống YELLOW)\n"
            "/vacation - Chuyển chế độ Vắng nhà dài ngày (giám sát tối đa)\n"
            "/check - Gửi ảnh chụp gần nhất của các camera\n"
            "/digest - Xem báo cáo tổng hợp trong ngày ngay\n"
            "/help - Hiển thị hướng dẫn này\n\n"
            "Nhắn tin tiếng Việt tự nhiên để hỏi tình hình nhà (vd: 'Cổng có ai không?', 'Hôm nay có gì lạ không?')."
        )

    async def _cmd_digest(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or update.message is None:
            return
        from app.services.scheduler_service import build_daily_digest_text

        with db_session() as db:
            text = build_daily_digest_text(db)
        await update.message.reply_text(text)

    async def _cmd_status(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or update.message is None:
            return

        now = datetime.now(timezone.utc)
        buttons: List[List[InlineKeyboardButton]] = []

        with db_session() as db:
            state = db.query(SystemState).filter(SystemState.id == 1).first()
            mode = state.house_mode if state else "unknown"
            cameras = db.query(Camera).order_by(Camera.created_at.asc()).all()
            lines = [f"Chế độ nhà hiện tại: {mode.upper()}", f"Tổng số camera: {len(cameras)}"]
            if state and state.maintenance_until is not None:
                mt = (
                    state.maintenance_until.replace(tzinfo=timezone.utc)
                    if state.maintenance_until.tzinfo is None
                    else state.maintenance_until
                )
                if mt > now:
                    lines.append(
                        f"🔧 BẢO TRÌ TOÀN NHÀ đến {self._fmt_local(mt)}"
                        + (f" ({state.maintenance_note})" if state.maintenance_note else "")
                    )

            for cam in cameras:
                active_lbl = "BẬT" if cam.is_active else "TẮT"
                conn_lbl = "OFFLINE" if cam.is_offline else "ONLINE"
                snooze_lbl = ""
                if cam.snoozed_until is not None:
                    sz = (
                        cam.snoozed_until.replace(tzinfo=timezone.utc)
                        if cam.snoozed_until.tzinfo is None
                        else cam.snoozed_until
                    )
                    if sz > now:
                        snooze_lbl = f" | SNOOZE đến {self._fmt_local(sz)}"
                        buttons.append(
                            [
                                InlineKeyboardButton(
                                    f"Bật lại cam: {cam.name}",
                                    callback_data=f"unsnooze:{cam.id}",
                                )
                            ]
                        )

                maint_lbl = ""
                if cam.maintenance_until is not None:
                    cmt = (
                        cam.maintenance_until.replace(tzinfo=timezone.utc)
                        if cam.maintenance_until.tzinfo is None
                        else cam.maintenance_until
                    )
                    if cmt > now:
                        maint_lbl = f" | BẢO TRÌ đến {self._fmt_local(cmt)}"

                last_snap = (
                    self._fmt_local(cam.last_snapshot_at)
                    if cam.last_snapshot_at
                    else "Chưa có ảnh"
                )
                lines.append(
                    f"- {cam.name} ({cam.id}): {active_lbl} | {conn_lbl}{snooze_lbl}{maint_lbl} | {last_snap}"
                )

        reply_markup = InlineKeyboardMarkup(buttons) if buttons else None
        await update.message.reply_text("\n".join(lines), reply_markup=reply_markup)

    async def _set_mode(self, update: Update, mode: str) -> None:
        if not self._is_authorized(update) or update.message is None:
            return

        with db_session() as db:
            state = db.query(SystemState).filter(SystemState.id == 1).first()
            if state is None:
                state = SystemState(id=1, house_mode=mode, updated_by="telegram")
                db.add(state)
            else:
                state.house_mode = mode
                state.updated_by = "telegram"

        await update.message.reply_text(f"Đã chuyển chế độ nhà sang: {mode.upper()}")

    async def _cmd_home(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._set_mode(update, "home")

    async def _cmd_away(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._set_mode(update, "away")

    async def _cmd_night(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._set_mode(update, "night")

    async def _cmd_guest(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._set_mode(update, "guest")

    async def _cmd_vacation(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        await self._set_mode(update, "vacation")

    async def _cmd_check(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        if not self._is_authorized(update) or update.message is None:
            return

        with db_session() as db:
            cameras = db.query(Camera).order_by(Camera.created_at.asc()).all()
            snapshots = [
                (cam.name, cam.id, cam.last_snapshot_path, cam.last_snapshot_at)
                for cam in cameras
            ]

        if not snapshots:
            await update.message.reply_text("Chưa có camera nào được đăng ký.")
            return

        for name, cam_id, snap_path, snap_at in snapshots:
            if snap_path and Path(snap_path).exists():
                caption = (
                    f"{name} ({cam_id})\n"
                    f"Thời gian: {self._fmt_local(snap_at) if snap_at else 'N/A'}"
                )
                with open(snap_path, "rb") as photo_file:
                    await update.message.reply_photo(photo=photo_file, caption=caption)
            else:
                await update.message.reply_text(f"{name} ({cam_id}): Chưa có ảnh chụp nào.")

    async def _handle_text_question(
        self, update: Update, _context: ContextTypes.DEFAULT_TYPE
    ) -> None:
        if not self._is_authorized(update) or update.message is None or not update.message.text:
            return

        question = update.message.text.strip()
        chat_key = f"tg:{update.effective_chat.id}" if update.effective_chat else "tg:default"

        def _ask():
            with db_session() as db:
                return get_assistant_service().answer_question(
                    db=db, question=question, session_key=chat_key
                )

        reply = await asyncio.to_thread(_ask)

        keyboard = None
        if reply.pending_action and reply.pending_action.get("type") == "set_mode":
            target_mode = reply.pending_action.get("target_mode", "home")
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton(
                            f"Xác nhận chuyển {target_mode.upper()}",
                            callback_data=f"setmode:{target_mode}",
                        ),
                        InlineKeyboardButton("Hủy", callback_data="cancel_action"),
                    ]
                ]
            )

        if reply.snapshot_paths and reply.snapshot_paths[0].exists():
            caption = reply.answer_vi[:1000]
            with open(reply.snapshot_paths[0], "rb") as photo_file:
                await update.message.reply_photo(
                    photo=photo_file, caption=caption, reply_markup=keyboard
                )
            for extra_path in reply.snapshot_paths[1:]:
                if extra_path.exists():
                    with open(extra_path, "rb") as extra_file:
                        await update.message.reply_photo(photo=extra_file)
        else:
            await update.message.reply_text(reply.answer_vi, reply_markup=keyboard)

    async def _handle_callback(self, update: Update, _context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if query is None:
            return

        if not self._is_authorized(update):
            await query.answer("Bạn không có quyền thực hiện thao tác này.", show_alert=True)
            return

        data = query.data or ""
        parts = data.split(":")
        action = parts[0] if parts else ""
        now = datetime.now(timezone.utc)
        user_id = str(query.from_user.id) if query.from_user else "telegram"

        if action == "snooze" and len(parts) >= 3:
            camera_id = parts[1]
            snooze_until = now + timedelta(minutes=15)
            with db_session() as db:
                cam = db.query(Camera).filter(Camera.id == camera_id).first()
                if cam is not None:
                    cam.snoozed_until = snooze_until
            until_str = self._fmt_local(snooze_until)
            await query.answer(f"Đã tạm tắt cảnh báo cam đến {until_str}")
            orig_caption = query.message.caption or ""
            new_caption = f"{orig_caption}\n\n[TẠM TẮT] Đến {until_str}"
            await query.edit_message_caption(
                caption=new_caption[:1024],
                reply_markup=InlineKeyboardMarkup(
                    [[InlineKeyboardButton("Bật lại cam ngay", callback_data=f"unsnooze:{camera_id}")]]
                ),
            )
            return

        if action == "ack" and len(parts) >= 2:
            try:
                event_id = int(parts[1])
            except ValueError:
                await query.answer("Event ID không hợp lệ.")
                return
            with db_session() as db:
                ev = db.query(Event).filter(Event.id == event_id).first()
                if ev is not None:
                    ev.acknowledged = True
                    ev.acknowledged_at = now
                    ev.acknowledged_by = f"telegram:{user_id}"
            await query.answer("Đã xác nhận an toàn!")
            orig_caption = query.message.caption or ""
            new_caption = f"{orig_caption}\n\n[ĐÃ XEM] Lúc {self._fmt_local(now)}"
            await query.edit_message_caption(caption=new_caption[:1024], reply_markup=None)
            return

        if action == "fp" and len(parts) >= 2:
            try:
                event_id = int(parts[1])
            except ValueError:
                await query.answer("Event ID không hợp lệ.")
                return
            with db_session() as db:
                ev = db.query(Event).filter(Event.id == event_id).first()
                if ev is not None:
                    ev.is_false_positive = True
                    ev.acknowledged = True
                    ev.acknowledged_at = now
                    ev.acknowledged_by = f"telegram:{user_id}"
                    from app.services.event_service import record_false_positive_memory

                    record_false_positive_memory(db, ev)
            await query.answer("Đã đánh dấu Báo nhầm!")
            orig_caption = query.message.caption or ""
            new_caption = f"{orig_caption}\n\n[BÁO NHẦM] Đã ghi nhận phản hồi lúc {self._fmt_local(now)}"
            await query.edit_message_caption(caption=new_caption[:1024], reply_markup=None)
            return

        if action == "star" and len(parts) >= 2:
            try:
                event_id = int(parts[1])
            except ValueError:
                await query.answer("Event ID không hợp lệ.")
                return
            with db_session() as db:
                ev = db.query(Event).filter(Event.id == event_id).first()
                if ev is not None:
                    ev.is_starred = True
            await query.answer("Đã lưu bằng chứng quan trọng (miễn tự xóa)!")
            orig_caption = query.message.caption or ""
            new_caption = f"{orig_caption}\n\n[⭐ ĐÃ LƯU BẰNG CHỨNG]"
            await query.edit_message_caption(
                caption=new_caption[:1024],
                reply_markup=query.message.reply_markup,
            )
            return

        if action == "unsnooze" and len(parts) >= 2:
            camera_id = parts[1]
            with db_session() as db:
                cam = db.query(Camera).filter(Camera.id == camera_id).first()
                if cam is not None:
                    cam.snoozed_until = None
            await query.answer("Đã bật lại cảnh báo camera!")
            if query.message and query.message.caption:
                await query.edit_message_caption(
                    caption=f"{query.message.caption}\n[ĐÃ BẬT LẠI CẢNH BÁO]"[:1024],
                    reply_markup=None,
                )
            elif query.message and query.message.text:
                await query.edit_message_text(
                    text=f"{query.message.text}\n\n[ĐÃ BẬT LẠI CAM {camera_id}]",
                    reply_markup=None,
                )
            return

        if action == "setmode" and len(parts) >= 2 and parts[1] in {"home", "away", "night", "guest", "vacation"}:
            target_mode = parts[1]
            with db_session() as db:
                state = db.query(SystemState).filter(SystemState.id == 1).first()
                if state is not None:
                    state.house_mode = target_mode
                    state.pending_house_mode = None
                    state.pending_mode_at = None
                    state.updated_by = f"telegram:{user_id}"
            from app.services.cache_service import get_hot_cache
            from app.services.sse_service import get_sse_hub

            get_hot_cache().invalidate("state")
            get_sse_hub().publish_threadsafe(
                "mode_changed", {"house_mode": target_mode, "updated_by": f"telegram:{user_id}"}
            )
            await query.answer(f"Đã chuyển chế độ sang {target_mode.upper()}")
            if query.message and query.message.text:
                await query.edit_message_text(
                    text=f"Đã xác nhận: chuyển chế độ nhà sang {target_mode.upper()}.",
                    reply_markup=None,
                )
            return

        if action == "nw_night":
            with db_session() as db:
                state = db.query(SystemState).filter(SystemState.id == 1).first()
                if state is not None:
                    state.house_mode = "night"
                    state.pending_house_mode = None
                    state.pending_mode_at = None
                    state.updated_by = f"telegram:{user_id}"
            from app.services.cache_service import get_hot_cache
            from app.services.sse_service import get_sse_hub

            get_hot_cache().invalidate("state")
            get_sse_hub().publish_threadsafe(
                "mode_changed", {"house_mode": "night", "updated_by": f"telegram:{user_id}"}
            )
            await query.answer("Đã bật chế độ Ngủ đêm (NIGHT)!")
            if query.message and query.message.text:
                await query.edit_message_text(
                    text=f"{query.message.text}\n\n🌙 Đã bật chế độ NGỦ ĐÊM lúc {self._fmt_local(now)}.",
                    reply_markup=None,
                )
            return

        if action == "nw_skip":
            await query.answer("Đã bỏ qua nhắc nhở tối nay.")
            if query.message and query.message.text:
                await query.edit_message_text(
                    text=f"{query.message.text}\n\n👌 Đã giữ nguyên chế độ HOME tối nay.",
                    reply_markup=None,
                )
            return

        if action == "cancel_action":
            await query.answer("Đã hủy thao tác.")
            if query.message and query.message.text:
                await query.edit_message_text(text="Đã hủy thao tác.", reply_markup=None)
            return

        await query.answer("Lệnh không được hỗ trợ.")

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        if not self._settings.telegram_enabled:
            logger.info(
                "Telegram bot disabled (TELEGRAM_ENABLED=false). Web-First Notification Center active."
            )
            return
        if not self.is_configured:
            logger.info(
                "TELEGRAM_BOT_TOKEN is empty. Running without Telegram; alerts will be logged to console."
            )
            return

        try:
            app = Application.builder().token(self._settings.telegram_bot_token).build()
            app.add_handler(CommandHandler("start", self._cmd_help))
            app.add_handler(CommandHandler("help", self._cmd_help))
            app.add_handler(CommandHandler("status", self._cmd_status))
            app.add_handler(CommandHandler("home", self._cmd_home))
            app.add_handler(CommandHandler("away", self._cmd_away))
            app.add_handler(CommandHandler("night", self._cmd_night))
            app.add_handler(CommandHandler("guest", self._cmd_guest))
            app.add_handler(CommandHandler("vacation", self._cmd_vacation))
            app.add_handler(CommandHandler("check", self._cmd_check))
            app.add_handler(CommandHandler("digest", self._cmd_digest))
            app.add_handler(CallbackQueryHandler(self._handle_callback))
            app.add_handler(
                MessageHandler(filters.TEXT & ~filters.COMMAND, self._handle_text_question)
            )

            await app.initialize()
            await app.start()
            if app.updater is not None:
                await app.updater.start_polling(drop_pending_updates=True)

            self._app = app
            self._started = True
            logger.info("Telegram bot started successfully.")
        except Exception as exc:
            logger.error("Failed to start Telegram bot (continuing without it): %s", exc)
            self._app = None
            self._started = False

    async def stop(self) -> None:
        if not self._started or self._app is None:
            return
        try:
            if self._app.updater is not None:
                await self._app.updater.stop()
            await self._app.stop()
            await self._app.shutdown()
            logger.info("Telegram bot stopped.")
        except Exception as exc:
            logger.warning("Error stopping Telegram bot: %s", exc)
        finally:
            self._started = False
            self._app = None

    async def send_text(self, text: str) -> bool:
        if not self._settings.telegram_enabled or not self._started or self._app is None:
            logger.info("[CONSOLE NOTIFY] %s", text.replace("\n", " | "))
            return False

        chat_ids = self._settings.allowed_chat_id_list
        if not chat_ids:
            return False

        sent_any = False
        for chat_id in chat_ids:
            try:
                await self._app.bot.send_message(chat_id=chat_id, text=text)
                sent_any = True
            except Exception as exc:
                logger.error("Failed to send Telegram text to chat_id=%s: %s", chat_id, exc)
        return sent_any

    def send_text_sync(self, text: str) -> bool:
        if not self._settings.telegram_enabled or self._loop is None or not self._started:
            logger.info("[CONSOLE NOTIFY] %s", text.replace("\n", " | "))
            return False
        future = asyncio.run_coroutine_threadsafe(self.send_text(text), self._loop)
        try:
            return bool(future.result(timeout=10))
        except Exception as exc:
            logger.error("Failed delivering Telegram text: %s", exc)
            return False

    def send_night_watch_prompt_sync(self, hhmm: str) -> bool:
        msg = (
            f"🌙 [NIGHT-WATCH CHECK {hhmm}] Nhà vẫn đang ở chế độ Ở NHÀ (HOME).\n"
            "Bạn có muốn chuyển sang chế độ NGỦ ĐÊM (NIGHT) để giám sát sân/cổng không?"
        )
        if not self._settings.telegram_enabled or self._loop is None or not self._started or self._app is None:
            logger.info("[CONSOLE NIGHT-WATCH] %s", msg.replace("\n", " | "))
            return False

        chat_ids = self._settings.allowed_chat_id_list
        if not chat_ids:
            return False
        keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("🌙 Bật Ban đêm", callback_data="nw_night"),
                    InlineKeyboardButton("Bỏ qua hôm nay", callback_data="nw_skip"),
                ]
            ]
        )

        async def _dispatch() -> bool:
            ok = False
            for cid in chat_ids:
                try:
                    await self._app.bot.send_message(chat_id=cid, text=msg, reply_markup=keyboard)
                    ok = True
                except Exception as exc:
                    logger.error("Failed Night-Watch message to %s: %s", cid, exc)
            return ok

        future = asyncio.run_coroutine_threadsafe(_dispatch(), self._loop)
        try:
            return bool(future.result(timeout=10))
        except Exception:
            return False

    async def send_alert(
        self,
        event_id: int,
        camera_name: str,
        camera_id: str,
        alert_level: str,
        person_count: int,
        house_mode: str,
        timestamp: datetime,
        annotated_image_path: Path,
        notes: str = "",
        ai_description: str = "",
        is_fall_alert: bool = False,
        fall_reason: str = "",
        suspicious_flags: Optional[List[str]] = None,
        risk_score: Optional[int] = None,
        behavior_tag: str = "",
    ) -> bool:
        flags = suspicious_flags or []
        lines: List[str] = []

        if house_mode in {"away", "night"} and "face_concealed" in flags:
            lines.append("⚠️ <b>PHÁT HIỆN CHE KÍN MẶT / KHẢ NGHI</b>")

        header = (
            f"<b>⚠️ CẢNH BÁO NGHI VẤN TÉ NGÃ (#{event_id})</b>"
            if is_fall_alert
            else f"<b>[{html.escape(alert_level)}] HomeGuard AI Alert (#{event_id})</b>"
        )
        lines.extend(
            [
                header,
                f"Camera: <b>{html.escape(camera_name)}</b> (<code>{html.escape(camera_id)}</code>)",
                f"Chế độ nhà: {html.escape(house_mode.upper())} | Số người: {person_count}",
                f"Thời gian: {html.escape(self._fmt_local(timestamp))}",
            ]
        )
        if risk_score is not None:
            btag_part = f" | Hành vi: <code>{html.escape(behavior_tag)}</code>" if behavior_tag and behavior_tag != "unknown" else ""
            lines.append(f"Điểm rủi ro: <b>{risk_score}/100</b>{btag_part}")
        if flags:
            lines.append(f"Cờ nghi vấn: {html.escape(', '.join(flags))}")
        if is_fall_alert and fall_reason:
            lines.append(f"Lý do té ngã: {html.escape(fall_reason)}")
        if ai_description:
            lines.append(f"Mô tả AI: {html.escape(ai_description)}")
        elif notes:
            lines.append(f"Chi tiết: {html.escape(notes[:220])}")

        caption = "\n".join(lines)[:1024]

        if not self._settings.telegram_enabled or not self._started or self._app is None:
            logger.info("[CONSOLE ALERT] %s | image=%s", caption.replace("\n", " | "), annotated_image_path)
            return False

        chat_ids = self._settings.allowed_chat_id_list
        if not chat_ids:
            logger.warning("Alert triggered but ALLOWED_CHAT_IDS is empty; skipping Telegram send.")
            return False

        keyboard = None
        if alert_level in {"YELLOW", "RED"} or is_fall_alert:
            keyboard = InlineKeyboardMarkup(
                [
                    [
                        InlineKeyboardButton("Đã xem", callback_data=f"ack:{event_id}"),
                        InlineKeyboardButton(
                            "Tạm tắt 15p", callback_data=f"snooze:{camera_id}:{event_id}"
                        ),
                    ],
                    [
                        InlineKeyboardButton("Báo nhầm", callback_data=f"fp:{event_id}"),
                        InlineKeyboardButton("Lưu bằng chứng", callback_data=f"star:{event_id}"),
                    ],
                ]
            )

        sent_any = False
        for chat_id in chat_ids:
            try:
                with open(annotated_image_path, "rb") as photo_file:
                    await self._app.bot.send_photo(
                        chat_id=chat_id,
                        photo=photo_file,
                        caption=caption,
                        parse_mode=ParseMode.HTML,
                        reply_markup=keyboard,
                    )
                sent_any = True
            except Exception as exc:
                logger.error("Failed to send Telegram alert to chat_id=%s: %s", chat_id, exc)
        return sent_any

    def send_alert_sync(
        self,
        event_id: int,
        camera_name: str,
        camera_id: str,
        alert_level: str,
        person_count: int,
        house_mode: str,
        timestamp: datetime,
        annotated_image_path: Path,
        notes: str = "",
        ai_description: str = "",
        is_fall_alert: bool = False,
        fall_reason: str = "",
        suspicious_flags: Optional[List[str]] = None,
        risk_score: Optional[int] = None,
        behavior_tag: str = "",
    ) -> bool:
        if not self._settings.telegram_enabled or self._loop is None or not self._started:
            logger.info(
                "[CONSOLE ALERT] [%s] event=#%d camera=%s (%s) persons=%d risk=%s fall=%s flags=%s ai=%s",
                alert_level,
                event_id,
                camera_name,
                camera_id,
                person_count,
                risk_score,
                is_fall_alert,
                suspicious_flags or [],
                ai_description or notes,
            )
            return False

        future = asyncio.run_coroutine_threadsafe(
            self.send_alert(
                event_id=event_id,
                camera_name=camera_name,
                camera_id=camera_id,
                alert_level=alert_level,
                person_count=person_count,
                house_mode=house_mode,
                timestamp=timestamp,
                annotated_image_path=annotated_image_path,
                notes=notes,
                ai_description=ai_description,
                is_fall_alert=is_fall_alert,
                fall_reason=fall_reason,
                suspicious_flags=suspicious_flags,
                risk_score=risk_score,
                behavior_tag=behavior_tag,
            ),
            self._loop,
        )
        try:
            return bool(future.result(timeout=15))
        except Exception as exc:
            logger.error("Timed out or failed delivering Telegram alert: %s", exc)
            return False


@lru_cache
def get_telegram_service() -> TelegramBotService:
    return TelegramBotService()

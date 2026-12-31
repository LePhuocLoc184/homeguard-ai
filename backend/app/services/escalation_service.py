"""Phase 5: Multi-Channel Alert Escalation (Telegram reminder + Discord/Webhook + SMTP Email)."""

import asyncio
import logging
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Optional
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session, joinedload

from app.config import get_settings
from app.database import db_session
from app.models import Event, SystemState
from app.services.crypto_service import decrypt_secret
from app.services.notification_service import (
    create_notification,
    dispatch_web_push_sync,
    get_unread_count,
)
from app.services.rule_engine import get_mode_profile
from app.services.security_utils import validate_outbound_url
from app.services.telegram_bot import get_telegram_service

logger = logging.getLogger(__name__)


def resolve_webhook_url(state: Optional[SystemState]) -> str:
    settings = get_settings()
    if state and state.webhook_escalation_url_enc:
        dec = decrypt_secret(state.webhook_escalation_url_enc).strip()
        if dec:
            return dec
    return settings.webhook_escalation_url.strip()


def _send_webhook(webhook_url: str, message: str, event_id: Optional[int] = None) -> bool:
    if not webhook_url:
        return False
    payload = {
        "content": message,
        "text": message,
        "source": "HomeGuard AI",
        "event_id": event_id,
    }
    try:
        validate_outbound_url(webhook_url, allow_local_http=False)
        with httpx.Client(timeout=8.0) as client:
            resp = client.post(webhook_url, json=payload)
        return resp.status_code < 400
    except Exception as exc:
        logger.warning("Escalation webhook delivery failed: %s", exc)
        return False


def _send_smtp_email(subject: str, body: str) -> bool:
    settings = get_settings()
    if not settings.smtp_host.strip() or not settings.smtp_to.strip():
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from.strip() or settings.smtp_user.strip() or "homeguard@localhost"
    msg["To"] = settings.smtp_to.strip()
    msg.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host.strip(), settings.smtp_port, timeout=10) as server:
            server.ehlo()
            if settings.smtp_port in (587, 2525):
                server.starttls()
            if settings.smtp_user.strip() and settings.smtp_password.strip():
                server.login(settings.smtp_user.strip(), settings.smtp_password.strip())
            server.send_message(msg)
        return True
    except Exception as exc:
        logger.warning("Escalation SMTP email failed: %s", exc)
        return False


def dispatch_multichannel_escalation(
    state: Optional[SystemState],
    subject: str,
    message: str,
    event_id: Optional[int] = None,
) -> dict:
    tg_ok = get_telegram_service().send_text_sync(message)
    wh_url = resolve_webhook_url(state)
    wh_ok = _send_webhook(wh_url, message, event_id=event_id) if wh_url else False
    smtp_ok = _send_smtp_email(subject, message)
    push_count = 0
    if event_id is not None:
        with db_session() as ndb:
            notif = create_notification(
                ndb,
                category="alert",
                severity="critical",
                title=subject[:180],
                body=message[:500],
                event_id=event_id,
                deep_link=f"/?tab=timeline&eventId={event_id}",
                actions=["ack", "mark_fp", "star"],
                send_push=False,
            )
            push_count = dispatch_web_push_sync(
                notification_id=notif.id,
                title=notif.title,
                body=notif.body,
                category="sos",
                severity="critical",
                deep_link=notif.deep_link,
                unread_count=get_unread_count(ndb),
                event_id=event_id,
            )
    return {
        "telegram": tg_ok,
        "web_push": push_count > 0,
        "webhook": wh_ok,
        "smtp": smtp_ok,
    }


def check_escalations_once() -> int:
    """Find unacknowledged RED/Fall events older than ESCALATION_DELAY_MINUTES and escalate once."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    escalated_count = 0

    with db_session() as db:
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        active_profile = get_mode_profile(state, state.house_mode if state else "away")
        base_delay = (
            state.escalation_delay_minutes
            if state and state.escalation_delay_minutes
            else settings.escalation_delay_minutes
        )
        delay_mins = int(active_profile.get("escalation_delay_minutes") or base_delay)
        cutoff = now - timedelta(minutes=max(1, delay_mins))
        recent_floor = now - timedelta(hours=2)

        pending = (
            db.query(Event)
            .options(joinedload(Event.camera))
            .filter(
                Event.created_at <= cutoff,
                Event.created_at >= recent_floor,
                Event.deleted_at.is_(None),
                Event.acknowledged.is_(False),
                Event.is_false_positive.is_(False),
                Event.escalated_at.is_(None),
                (Event.alert_level == "RED") | (Event.fall_detected.is_(True)),
            )
            .all()
        )

        tz = ZoneInfo(settings.timezone)
        for ev in pending:
            ev.escalated_at = now
            db.add(ev)
            cam_name = ev.camera.name if ev.camera else ev.camera_id
            dt_utc = ev.created_at if ev.created_at.tzinfo else ev.created_at.replace(tzinfo=timezone.utc)
            local_str = dt_utc.astimezone(tz).strftime("%H:%M:%S %d/%m")
            kind = "NGHI VẤN TÉ NGÃ" if ev.fall_detected else "CẢNH BÁO ĐỎ (RED)"
            msg = (
                f"🚨 [LEO THANG KHẨN CẤP] Sự kiện #{ev.id} ({kind}) chưa được xác nhận sau {delay_mins} phút!\n"
                f"• Camera: {cam_name}\n"
                f"• Thời điểm: {local_str}\n"
                f"• Mô tả: {ev.ai_description or ev.notes}"
            )
            dispatch_multichannel_escalation(
                state=state,
                subject=f"[HomeGuard AI] KHẨN CẤP: {kind} tại {cam_name}",
                message=msg,
                event_id=ev.id,
            )
            escalated_count += 1

    return escalated_count


async def escalation_worker(stop_event: asyncio.Event) -> None:
    while not stop_event.is_set():
        try:
            await asyncio.to_thread(check_escalations_once)
        except Exception as exc:
            logger.error("Escalation worker error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=30.0)
        except asyncio.TimeoutError:
            continue

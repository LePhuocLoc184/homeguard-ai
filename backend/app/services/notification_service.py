"""Unified Web Notification Center & W3C Web Push (VAPID) delivery service."""

from __future__ import annotations

import base64
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import db_session
from app.models import Camera, Event, Notification, PushSubscription, SystemState
from app.schemas import NotificationResponse, PushDeviceResponse, PushPrefsModel
from app.services.auth_service import record_audit, sign_media_url
from app.services.cache_service import get_hot_cache
from app.services.crypto_service import decrypt_secret, encrypt_secret
from app.services.event_service import record_false_positive_memory
from app.services.security_utils import (
    _is_public_global_ip,
    mask_push_endpoint,
    validate_push_endpoint,
    validate_vapid_subject,
    validate_web_push_keys,
)
from app.services.sse_service import get_sse_hub

logger = logging.getLogger(__name__)

_PUSH_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="webpush")


def _b64u_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def generate_vapid_keypair() -> Tuple[str, str]:
    """Generate W3C-compatible ECDSA P-256 VAPID (public_key, private_key) strings."""
    priv_obj = ec.generate_private_key(ec.SECP256R1())
    priv_bytes = priv_obj.private_numbers().private_value.to_bytes(32, "big")
    pub_bytes = priv_obj.public_key().public_bytes(
        serialization.Encoding.X962,
        serialization.PublicFormat.UncompressedPoint,
    )
    return _b64u_encode(pub_bytes), _b64u_encode(priv_bytes)


def ensure_vapid_keys(db: Session) -> Tuple[str, str]:
    """Resolve VAPID (public, private) from .env or encrypted SystemState (auto-generate once if empty)."""
    settings = get_settings()
    env_pub = settings.vapid_public_key.strip()
    env_priv = settings.vapid_private_key.strip()
    if env_pub and env_priv:
        return env_pub, env_priv

    state = db.query(SystemState).filter(SystemState.id == 1).first()
    if state is None:
        state = SystemState(id=1, house_mode=settings.default_house_mode, updated_by="system")
        db.add(state)
        db.flush()

    db_pub = (state.vapid_public_key or "").strip()
    db_priv = decrypt_secret(state.vapid_private_key_enc).strip() if state.vapid_private_key_enc else ""
    if db_pub and db_priv:
        return db_pub, db_priv

    new_pub, new_priv = generate_vapid_keypair()
    state.vapid_public_key = new_pub
    state.vapid_private_key_enc = encrypt_secret(new_priv)
    db.add(state)
    db.commit()
    logger.info("Generated encrypted VAPID keypair in SystemState for Web Push.")
    return new_pub, new_priv


def get_vapid_public_key(db: Session) -> str:
    pub, _priv = ensure_vapid_keys(db)
    return pub


def is_vapid_configured(db: Session) -> bool:
    settings = get_settings()
    if settings.vapid_public_key.strip() and settings.vapid_private_key.strip():
        return True
    state = db.query(SystemState).filter(SystemState.id == 1).first()
    return bool(state and (state.vapid_public_key or "").strip() and (state.vapid_private_key_enc or "").strip())


def get_unread_count(db: Session) -> int:
    return int(db.query(Notification).filter(Notification.is_read.is_(False)).count())


def notification_to_response(n: Notification) -> NotificationResponse:
    try:
        actions = json.loads(n.action_payload_json or "[]")
        if not isinstance(actions, list):
            actions = []
    except (ValueError, TypeError):
        actions = []
    try:
        taken = json.loads(n.actions_taken_json or "{}")
        if not isinstance(taken, dict):
            taken = {}
    except (ValueError, TypeError):
        taken = {}

    signed_thumb = sign_media_url(n.thumbnail_url) if n.thumbnail_url else None
    return NotificationResponse(
        id=n.id,
        created_at=n.created_at,
        category=n.category,
        severity=n.severity,
        title=n.title,
        body=n.body,
        camera_id=n.camera_id,
        event_id=n.event_id,
        incident_id=n.incident_id,
        thumbnail_url=signed_thumb,
        deep_link=n.deep_link or "/?open=notifications",
        actions=[str(a) for a in actions],
        actions_taken=taken,
        is_read=bool(n.is_read),
        read_at=n.read_at,
    )


def subscription_to_response(sub: PushSubscription) -> PushDeviceResponse:
    try:
        raw_prefs = json.loads(sub.prefs_json or "{}")
        prefs = PushPrefsModel(**(raw_prefs if isinstance(raw_prefs, dict) else {}))
    except Exception:
        prefs = PushPrefsModel()

    ep = sub.endpoint or ""
    preview = ep[:36] + "..." + ep[-12:] if len(ep) > 54 else ep
    return PushDeviceResponse(
        id=sub.id,
        user_id=sub.user_id,
        device_label=sub.device_label or "Thiết bị Web",
        platform=sub.platform or "desktop",
        endpoint_preview=preview,
        prefs=prefs,
        is_active=bool(sub.is_active),
        fail_count=int(sub.fail_count or 0),
        last_success_at=sub.last_success_at,
        created_at=sub.created_at,
        updated_at=sub.updated_at,
    )


def should_deliver_to_device(prefs: Dict[str, Any], category: str, severity: str) -> bool:
    """Filter push notifications based on per-device preferences."""
    cat = (category or "").lower()
    sev = (severity or "").lower()
    if cat == "sos":
        return bool(prefs.get("sos", True))
    if cat == "fall":
        return bool(prefs.get("fall", True))
    if cat in {"tamper", "offline", "package"}:
        return bool(prefs.get("tamper_offline", True))
    if cat == "night_watch":
        return bool(prefs.get("night_watch", True))
    if cat in {"digest", "mode"}:
        return bool(prefs.get("digest", True))
    if sev in {"red", "critical"}:
        return bool(prefs.get("red", True))
    if sev in {"yellow", "green"}:
        return bool(prefs.get("yellow", True))
    return True


def _build_push_payload_bytes(
    *,
    notification_id: int,
    title: str,
    body: str,
    category: str,
    severity: str,
    deep_link: str,
    unread_count: int,
    event_id: Optional[int] = None,
    sound_enabled: bool = False,
) -> bytes:
    """Build compact APNs-safe (< 3.5 KB) Web Push JSON payload without secrets or unauthenticated image URLs."""
    payload = {
        "title": title[:96],
        "body": body[:220],
        "category": category,
        "severity": severity,
        "notification_id": notification_id,
        "event_id": event_id,
        "deep_link": deep_link or "/?open=notifications",
        "unread_count": max(0, int(unread_count)),
        "tag": f"hg_{category}_{event_id or notification_id}",
        "renotify": severity in {"red", "critical"} or category in {"fall", "sos"},
        "sound_enabled": bool(sound_enabled),
    }
    raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if len(raw) > 3400:
        payload["body"] = payload["body"][:110]
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    return raw


def _build_safe_push_session():
    """Create an isolated requests.Session that disables HTTP redirects and checks peer IP."""
    import ipaddress
    import requests

    sess = requests.Session()
    sess.max_redirects = 0

    def _reject_redirect_or_private_peer(resp, *args, **kwargs):
        if resp.is_redirect or (300 <= getattr(resp, "status_code", 0) < 400):
            raise requests.TooManyRedirects(
                f"HTTP redirect ({resp.status_code}) bị chặn trên Web Push endpoint."
            )
        try:
            sock = getattr(getattr(getattr(resp, "raw", None), "_connection", None), "sock", None)
            if sock is not None:
                peer_ip = str(sock.getpeername()[0]).split("%", 1)[0]
                if not _is_public_global_ip(ipaddress.ip_address(peer_ip)):
                    raise ValueError(f"Kết nối thực tế tới IP nội bộ ({peer_ip}) bị chặn.")
        except ValueError:
            raise
        except Exception:
            pass

    sess.hooks["response"].append(_reject_redirect_or_private_peer)
    return sess


def send_push_to_subscription(
    *,
    endpoint: str,
    p256dh: str,
    auth: str,
    payload_bytes: bytes,
    vapid_private_key: str,
    vapid_subject: str,
) -> Tuple[bool, int, str]:
    """Send one W3C Web Push message using pywebpush with SSRF/redirect & key guards."""
    from pywebpush import WebPushException, webpush  # lazy import

    try:
        clean_endpoint = validate_push_endpoint(endpoint, resolve_dns=True)
        clean_p256dh, clean_auth = validate_web_push_keys(p256dh, auth)
    except ValueError as exc:
        return False, 422, f"Subscription không hợp lệ/bị chặn: {exc}"

    sub_info = {
        "endpoint": clean_endpoint,
        "keys": {"p256dh": clean_p256dh, "auth": clean_auth},
    }
    subj = (vapid_subject or "").strip() or "mailto:admin@homeguard.local"
    try:
        validate_vapid_subject(subj)
    except ValueError as exc:
        logger.warning("VAPID_SUBJECT không chuẩn (%s) — Apple APNs có thể trả 403 BadJwtToken.", exc)
    claims = {"sub": subj}

    sess = _build_safe_push_session()
    try:
        for attempt in range(2):
            try:
                resp = webpush(
                    subscription_info=sub_info,
                    data=payload_bytes,
                    vapid_private_key=vapid_private_key,
                    vapid_claims=claims,
                    ttl=3600,
                    timeout=8,
                    requests_session=sess,
                )
                code = int(getattr(resp, "status_code", 201) or 201)
                return True, code, ""
            except WebPushException as exc:
                status_code = int(getattr(getattr(exc, "response", None), "status_code", 0) or 0)
                if status_code in (404, 410):
                    return False, status_code, "Subscription expired (404/410 Gone)"
                if 300 <= status_code < 400:
                    return False, status_code, "HTTP redirect blocked by SSRF guard"
                if attempt == 0 and (status_code == 0 or status_code >= 500):
                    time.sleep(0.6)
                    continue
                return False, status_code, str(exc)[:160]
            except Exception as exc:
                msg = str(exc)[:160]
                if "redirect" in msg.lower() or "IP nội bộ" in msg:
                    return False, 400, msg
                if attempt == 0:
                    time.sleep(0.6)
                    continue
                return False, 0, msg
    finally:
        try:
            sess.close()
        except Exception:
            pass
    return False, 0, "Unknown push failure"


def dispatch_web_push_sync(
    *,
    notification_id: int,
    title: str,
    body: str,
    category: str,
    severity: str,
    deep_link: str,
    unread_count: int,
    event_id: Optional[int] = None,
    only_device_id: Optional[int] = None,
) -> int:
    """Deliver Web Push synchronously across matching active subscriptions (intended for background thread)."""
    settings = get_settings()
    delivered = 0

    with db_session() as db:
        _, vapid_priv = ensure_vapid_keys(db)
        q = db.query(PushSubscription).filter(PushSubscription.is_active.is_(True))
        if only_device_id is not None:
            q = q.filter(PushSubscription.id == only_device_id)
        subs = q.all()
        if not subs:
            return 0

        now = datetime.now(timezone.utc)
        for sub in subs:
            try:
                try:
                    prefs = json.loads(sub.prefs_json or "{}")
                    if not isinstance(prefs, dict):
                        prefs = {}
                except (ValueError, TypeError):
                    prefs = {}

                if only_device_id is None and not should_deliver_to_device(prefs, category, severity):
                    continue

                # Pre-validate keys & endpoint before dispatch (protects against corrupt legacy DB rows)
                try:
                    validate_web_push_keys(sub.p256dh, sub.auth)
                    validate_push_endpoint(sub.endpoint, resolve_dns=True)
                except ValueError as val_exc:
                    sub.fail_count = int(sub.fail_count or 0) + 1
                    sub.is_active = False
                    db.add(sub)
                    logger.warning(
                        "Deactivated invalid push subscription #%d (%s, %s): %s",
                        sub.id,
                        sub.device_label,
                        mask_push_endpoint(sub.endpoint),
                        val_exc,
                    )
                    continue

                payload_bytes = _build_push_payload_bytes(
                    notification_id=notification_id,
                    title=title,
                    body=body,
                    category=category,
                    severity=severity,
                    deep_link=deep_link,
                    unread_count=unread_count,
                    event_id=event_id,
                    sound_enabled=bool(prefs.get("sound_enabled", False)),
                )
                ok, status_code, err_msg = send_push_to_subscription(
                    endpoint=sub.endpoint,
                    p256dh=sub.p256dh,
                    auth=sub.auth,
                    payload_bytes=payload_bytes,
                    vapid_private_key=vapid_priv,
                    vapid_subject=settings.vapid_subject,
                )
                if ok:
                    delivered += 1
                    sub.fail_count = 0
                    sub.last_success_at = now
                else:
                    sub.fail_count = int(sub.fail_count or 0) + 1
                    if status_code in (404, 410, 422) or sub.fail_count >= 12:
                        sub.is_active = False
                        logger.info(
                            "Deactivated stale/invalid push subscription #%d (%s, %s): %s",
                            sub.id,
                            sub.device_label,
                            mask_push_endpoint(sub.endpoint),
                            err_msg,
                        )
                    else:
                        logger.warning(
                            "Push delivery failed for device #%d (%s): %s",
                            sub.id,
                            mask_push_endpoint(sub.endpoint),
                            err_msg,
                        )
                db.add(sub)
            except Exception as sub_exc:
                sub.fail_count = int(sub.fail_count or 0) + 1
                db.add(sub)
                logger.exception(
                    "Isolated Web Push error for device #%d (%s): %s",
                    sub.id,
                    mask_push_endpoint(sub.endpoint),
                    sub_exc,
                )
        db.commit()
    return delivered


def _submit_push_async(**kwargs: Any) -> None:
    try:
        _PUSH_EXECUTOR.submit(dispatch_web_push_sync, **kwargs)
    except Exception as exc:
        logger.debug("Web Push executor submit skipped: %s", exc)


def create_notification(
    db: Session,
    *,
    category: str,
    severity: str,
    title: str,
    body: str,
    camera_id: Optional[str] = None,
    event_id: Optional[int] = None,
    incident_id: Optional[str] = None,
    thumbnail_url: Optional[str] = None,
    deep_link: Optional[str] = None,
    actions: Optional[List[str]] = None,
    expires_hours: Optional[int] = None,
    send_push: bool = True,
) -> Notification:
    """Persist a unified web notification, publish SSE (`new_notification`) and queue Web Push."""
    now = datetime.now(timezone.utc)
    if deep_link is None:
        deep_link = (
            f"/?tab=timeline&eventId={event_id}"
            if event_id is not None
            else "/?open=notifications"
        )

    notif = Notification(
        created_at=now,
        category=category[:24],
        severity=severity[:16],
        title=title[:200],
        body=body[:1200],
        camera_id=camera_id,
        event_id=event_id,
        incident_id=incident_id,
        thumbnail_url=thumbnail_url,
        deep_link=deep_link[:256],
        action_payload_json=json.dumps(actions or []),
        actions_taken_json="{}",
        is_read=False,
        expires_at=(now + timedelta(hours=expires_hours)) if expires_hours else None,
    )
    db.add(notif)
    db.commit()
    db.refresh(notif)
    get_hot_cache().invalidate("state")

    unread = get_unread_count(db)
    resp_dict = notification_to_response(notif).model_dump(mode="json")

    get_sse_hub().publish_threadsafe(
        "new_notification",
        {
            "notification": resp_dict,
            "unread_count": unread,
        },
    )

    if send_push:
        _submit_push_async(
            notification_id=notif.id,
            title=notif.title,
            body=notif.body,
            category=notif.category,
            severity=notif.severity,
            deep_link=notif.deep_link,
            unread_count=unread,
            event_id=notif.event_id,
        )

    return notif


def execute_notification_action(
    db: Session,
    notif: Notification,
    action: str,
    actor: str,
    ip_address: str,
) -> Tuple[NotificationResponse, int, str]:
    """Execute inline notification button action cleanly (syncs Events, Cameras, SystemState & Audit)."""
    now = datetime.now(timezone.utc)
    try:
        taken = json.loads(notif.actions_taken_json or "{}")
        if not isinstance(taken, dict):
            taken = {}
    except (ValueError, TypeError):
        taken = {}

    msg_vi = "Đã xử lý thao tác."
    cache = get_hot_cache()

    if action == "ack":
        if notif.event_id:
            ev = db.query(Event).filter(Event.id == notif.event_id).first()
            if ev is not None:
                ev.acknowledged = True
                ev.acknowledged_at = now
                ev.acknowledged_by = actor
                db.add(ev)
                cache.invalidate("events")
        msg_vi = "Đã đánh dấu Đã xem."

    elif action == "mark_fp":
        if notif.event_id:
            ev = db.query(Event).filter(Event.id == notif.event_id).first()
            if ev is not None:
                ev.acknowledged = True
                ev.acknowledged_at = now
                ev.acknowledged_by = actor
                ev.is_false_positive = True
                record_false_positive_memory(db, ev)
                db.add(ev)
                cache.invalidate("events", "cameras")
        record_audit(
            db,
            action="notif_mark_fp",
            username=actor,
            role="user",
            target=f"event:{notif.event_id or notif.id}",
            ip_address=ip_address,
        )
        msg_vi = "Đã đánh dấu Báo nhầm."

    elif action == "star":
        if notif.event_id:
            ev = db.query(Event).filter(Event.id == notif.event_id).first()
            if ev is not None:
                ev.is_starred = True
                db.add(ev)
                cache.invalidate("events")
        msg_vi = "Đã lưu bằng chứng (Gắn sao)."

    elif action == "snooze_15m":
        cam_id = notif.camera_id
        if not cam_id and notif.event_id:
            ev = db.query(Event).filter(Event.id == notif.event_id).first()
            if ev is not None:
                cam_id = ev.camera_id
        if cam_id:
            cam = db.query(Camera).filter(Camera.id == cam_id).first()
            if cam is not None:
                cam.snoozed_until = now + timedelta(minutes=15)
                db.add(cam)
                cache.invalidate("cameras")
                get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": cam.id})
        msg_vi = "Đã tạm tắt thông báo camera 15 phút."

    elif action == "nw_night":
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if state is not None:
            state.house_mode = "night"
            state.pending_house_mode = None
            state.pending_mode_at = None
            state.pending_mode_by = None
            state.updated_by = actor
            db.add(state)
            record_audit(
                db,
                action="night_watch_enable_night",
                username=actor,
                role="user",
                target="night",
                ip_address=ip_address,
                detail="via Notification Center",
            )
            cache.invalidate("state")
            get_sse_hub().publish_threadsafe(
                "mode_changed", {"house_mode": "night", "updated_by": actor}
            )
        msg_vi = "Đã chuyển chế độ nhà sang NGỦ ĐÊM."

    elif action == "nw_skip":
        msg_vi = "Đã bỏ qua nhắc Night-Watch hôm nay."

    elif action == "dismiss_sos":
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if state is not None:
            state.panic_active_until = None
            db.add(state)
        record_audit(
            db,
            action="panic_clear",
            username=actor,
            role="user",
            target="panic",
            ip_address=ip_address,
            detail="via Notification Center",
        )
        cache.invalidate("state")
        get_sse_hub().publish_threadsafe("panic_cleared", {"cleared_by": actor})
        msg_vi = "Đã tắt trạng thái khẩn cấp SOS."

    taken[action] = now.isoformat()
    notif.actions_taken_json = json.dumps(taken)
    notif.is_read = True
    notif.read_at = notif.read_at or now
    db.add(notif)
    db.commit()
    db.refresh(notif)
    cache.invalidate("state")

    unread = get_unread_count(db)
    get_sse_hub().publish_threadsafe("notification_badge", {"unread_count": unread})
    return notification_to_response(notif), unread, msg_vi


def cleanup_old_notifications(retention_days: int) -> int:
    """Prune expired or old read notifications along with retention cycle."""
    now = datetime.now(timezone.utc)
    cutoff_read = now - timedelta(days=max(1, retention_days))
    cutoff_unread = now - timedelta(days=max(30, retention_days * 2))
    deleted = 0
    with db_session() as db:
        rows = (
            db.query(Notification)
            .filter(
                (Notification.expires_at.is_not(None) & (Notification.expires_at < now))
                | (Notification.is_read.is_(True) & (Notification.created_at < cutoff_read))
                | (Notification.created_at < cutoff_unread)
            )
            .all()
        )
        for row in rows:
            db.delete(row)
            deleted += 1
    if deleted > 0:
        logger.info("Cleaned %d expired/old web notifications.", deleted)
    return deleted

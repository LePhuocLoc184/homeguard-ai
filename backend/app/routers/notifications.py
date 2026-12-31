"""Unified Web Notification Center & W3C Web Push (VAPID) API Router."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Notification, PushSubscription, User
from app.schemas import (
    NotificationActionRequest,
    NotificationActionResponse,
    NotificationClearRequest,
    NotificationClearResponse,
    NotificationListResponse,
    NotificationResponse,
    PushDeviceResponse,
    PushDeviceUpdateRequest,
    PushPublicKeyResponse,
    PushSubscribeRequest,
    PushTestRequest,
)
from app.services.auth_service import (
    enforce_ip_allowlist,
    get_client_ip,
    is_sudo_active,
    record_audit,
    require_admin,
    require_auth,
    require_sudo,
    resolve_user_and_session,
)
from app.services.cache_service import get_hot_cache
from app.services.notification_service import (
    create_notification,
    dispatch_web_push_sync,
    execute_notification_action,
    get_unread_count,
    get_vapid_public_key,
    notification_to_response,
    subscription_to_response,
)
from app.services.security_utils import validate_push_endpoint, validate_web_push_keys
from app.services.sse_service import get_sse_hub

router = APIRouter(prefix="/api/notifications", tags=["notifications"])


def _encode_cursor(dt: datetime, row_id: int) -> str:
    payload = f"{dt.isoformat()}|{row_id}".encode("utf-8")
    return base64.urlsafe_b64encode(payload).decode("ascii")


def _decode_cursor(cursor: str) -> Optional[tuple[datetime, int]]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        iso_s, id_s = raw.split("|", 1)
        dt = datetime.fromisoformat(iso_s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt, int(id_s)
    except Exception:
        return None


@router.get("", response_model=NotificationListResponse)
def list_notifications(
    tab: str = Query(default="all", pattern=r"^(all|unread|critical|reports)$"),
    limit: int = Query(default=40, ge=1, le=100),
    cursor: Optional[str] = Query(default=None),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> NotificationListResponse:
    q = db.query(Notification)
    if tab == "unread":
        q = q.filter(Notification.is_read.is_(False))
    elif tab == "critical":
        q = q.filter(
            Notification.severity.in_(["red", "critical"])
            | Notification.category.in_(["fall", "sos", "tamper", "offline"])
        )
    elif tab == "reports":
        q = q.filter(Notification.category.in_(["digest", "night_watch", "mode", "system"]))

    total = q.count()
    unread_count = get_unread_count(db)

    if cursor:
        parsed = _decode_cursor(cursor)
        if parsed:
            c_dt, c_id = parsed
            q = q.filter(
                (Notification.created_at < c_dt)
                | ((Notification.created_at == c_dt) & (Notification.id < c_id))
            )

    rows = (
        q.order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit + 1)
        .all()
    )
    has_more = len(rows) > limit
    items = rows[:limit]
    next_cur = (
        _encode_cursor(items[-1].created_at, items[-1].id)
        if has_more and items
        else None
    )
    return NotificationListResponse(
        total=total,
        unread_count=unread_count,
        items=[notification_to_response(n) for n in items],
        next_cursor=next_cur,
    )


@router.post("/{notif_id}/read")
def mark_notification_read(
    notif_id: int,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if notif is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    if not notif.is_read:
        notif.is_read = True
        notif.read_at = datetime.now(timezone.utc)
        db.add(notif)
        db.commit()
    get_hot_cache().invalidate("state")
    unread = get_unread_count(db)
    get_sse_hub().publish_threadsafe("notification_badge", {"unread_count": unread})
    return {"status": "ok", "unread_count": unread}


@router.post("/read-all")
def mark_all_notifications_read(
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    now = datetime.now(timezone.utc)
    updated = (
        db.query(Notification)
        .filter(Notification.is_read.is_(False))
        .update({"is_read": True, "read_at": now}, synchronize_session=False)
    )
    db.commit()
    get_hot_cache().invalidate("state")
    get_sse_hub().publish_threadsafe("notification_badge", {"unread_count": 0})
    return {"status": "ok", "marked_count": int(updated), "unread_count": 0}


@router.post("/clear", response_model=NotificationClearResponse)
def clear_notifications_bulk(
    payload: NotificationClearRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> NotificationClearResponse:
    """Preview or bulk-delete notifications (Admin; `mode='all'` requires Sudo 428)."""
    if payload.mode == "all" and not payload.dry_run:
        _u, sess = resolve_user_and_session(request, db)
        sudo_on, _ = is_sudo_active(sess)
        if not sudo_on:
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail="SUDO_REQUIRED: Vui lòng xác thực lại để xóa toàn bộ thông báo.",
            )

    q = db.query(Notification)
    if payload.mode == "read":
        q = q.filter(Notification.is_read.is_(True))
    elif payload.mode == "older_than_days":
        cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, payload.older_than_days))
        q = q.filter(Notification.created_at < cutoff)

    matched_count = int(q.count())
    deleted_count = 0
    if not payload.dry_run:
        deleted_count = int(q.delete(synchronize_session=False))
        record_audit(
            db,
            action="notifications_cleared",
            username=admin.username,
            role=admin.role,
            target=f"mode={payload.mode}",
            ip_address=get_client_ip(request),
            detail=f"deleted_count={deleted_count}",
        )
        db.commit()

    unread = get_unread_count(db)
    if not payload.dry_run:
        get_hot_cache().invalidate("state")
        get_sse_hub().publish_threadsafe("notification_badge", {"unread_count": unread})

    return NotificationClearResponse(
        dry_run=payload.dry_run,
        mode=payload.mode,
        matched_count=matched_count,
        deleted_count=deleted_count,
        unread_count=unread,
    )


@router.delete("/{notif_id}")
def delete_single_notification(
    notif_id: int,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if notif is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")
    db.delete(notif)
    db.commit()
    get_hot_cache().invalidate("state")
    unread = get_unread_count(db)
    get_sse_hub().publish_threadsafe("notification_badge", {"unread_count": unread})
    return {"status": "ok", "unread_count": unread}


@router.post("/{notif_id}/action", response_model=NotificationActionResponse)
def act_on_notification(
    notif_id: int,
    payload: NotificationActionRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> NotificationActionResponse:
    enforce_ip_allowlist(request)
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if notif is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thông báo.")

    n_resp, unread, msg_vi = execute_notification_action(
        db=db,
        notif=notif,
        action=payload.action,
        actor=user.username,
        ip_address=get_client_ip(request),
    )
    return NotificationActionResponse(
        status="ok",
        message_vi=msg_vi,
        notification=n_resp,
        unread_count=unread,
    )


@router.get("/push/public-key", response_model=PushPublicKeyResponse)
def fetch_push_public_key(
    request: Request,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> PushPublicKeyResponse:
    settings = get_settings()
    pub_key = get_vapid_public_key(db)
    xf_proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    https_ok = request.url.scheme == "https" or xf_proto == "https"
    return PushPublicKeyResponse(
        vapid_public_key=pub_key,
        telegram_enabled=bool(settings.telegram_enabled),
        telegram_ui_hidden=bool(settings.telegram_ui_hidden),
        https_detected=https_ok,
    )


@router.get("/push/devices", response_model=list[PushDeviceResponse])
def list_push_devices(
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> list[PushDeviceResponse]:
    q = db.query(PushSubscription)
    if user.role != "admin":
        q = q.filter(PushSubscription.user_id == user.id)
    rows = q.order_by(PushSubscription.updated_at.desc(), PushSubscription.id.desc()).all()
    return [subscription_to_response(s) for s in rows]


@router.post("/push/subscribe", response_model=PushDeviceResponse, status_code=status.HTTP_201_CREATED)
def subscribe_push_device(
    payload: PushSubscribeRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> PushDeviceResponse:
    try:
        clean_endpoint = validate_push_endpoint(payload.endpoint, resolve_dns=True)
        clean_p256dh, clean_auth = validate_web_push_keys(payload.p256dh, payload.auth)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    existing = (
        db.query(PushSubscription)
        .filter(PushSubscription.endpoint == clean_endpoint)
        .first()
    )
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.user_id = user.id
        existing.p256dh = clean_p256dh
        existing.auth = clean_auth
        if payload.device_label.strip():
            existing.device_label = payload.device_label.strip()
        existing.platform = payload.platform
        existing.prefs_json = json.dumps(payload.prefs.model_dump())
        existing.is_active = True
        existing.fail_count = 0
        existing.updated_at = now
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return subscription_to_response(existing)

    sub = PushSubscription(
        user_id=user.id,
        endpoint=clean_endpoint,
        p256dh=clean_p256dh,
        auth=clean_auth,
        device_label=payload.device_label.strip() or f"{user.username} ({payload.platform})",
        platform=payload.platform,
        prefs_json=json.dumps(payload.prefs.model_dump()),
        is_active=True,
    )
    db.add(sub)
    record_audit(
        db,
        action="push_subscribe",
        username=user.username,
        role=user.role,
        target=sub.platform,
        ip_address=get_client_ip(request),
        detail=sub.device_label,
    )
    db.commit()
    db.refresh(sub)
    return subscription_to_response(sub)


@router.patch("/push/devices/{device_id}", response_model=PushDeviceResponse)
def update_push_device(
    device_id: int,
    payload: PushDeviceUpdateRequest,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> PushDeviceResponse:
    sub = db.query(PushSubscription).filter(PushSubscription.id == device_id).first()
    if sub is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị push.")
    if user.role != "admin" and sub.user_id != user.id:
        raise HTTPException(status_code=403, detail="Không có quyền sửa thiết bị của người khác.")

    if payload.device_label is not None:
        sub.device_label = payload.device_label.strip() or sub.device_label
    if payload.is_active is not None:
        sub.is_active = bool(payload.is_active)
        if sub.is_active:
            sub.fail_count = 0
    if payload.prefs is not None:
        sub.prefs_json = json.dumps(payload.prefs.model_dump())

    db.add(sub)
    db.commit()
    db.refresh(sub)
    return subscription_to_response(sub)


@router.delete("/push/devices/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_push_device(
    device_id: int,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
):
    sub = db.query(PushSubscription).filter(PushSubscription.id == device_id).first()
    if sub is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị push.")
    if user.role != "admin" and sub.user_id != user.id:
        raise HTTPException(status_code=403, detail="Không có quyền xóa thiết bị của người khác.")

    record_audit(
        db,
        action="push_unsubscribe",
        username=user.username,
        role=user.role,
        target=f"device:{device_id}",
        ip_address=get_client_ip(request),
        detail=sub.device_label,
    )
    db.delete(sub)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/push/test")
def test_web_push(
    payload: PushTestRequest,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Send a rate-limited test notification to Notification Center and Web Push device(s)."""
    cache = get_hot_cache()
    if not cache.should_allow_manual_analyze(event_id=900000 + user.id, cooldown_s=8.0):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Vui lòng đợi vài giây trước khi gửi thông báo thử tiếp.",
        )

    if payload.device_id is not None:
        sub = db.query(PushSubscription).filter(PushSubscription.id == payload.device_id).first()
        if sub is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị push.")
        if user.role != "admin" and sub.user_id != user.id:
            raise HTTPException(status_code=403, detail="Không có quyền test thiết bị này.")

    notif = create_notification(
        db,
        category="system",
        severity="info",
        title="Thử nghiệm Thông báo HomeGuard AI",
        body=f"Kết nối thông báo đẩy Web Push hoạt động tốt ({user.username}).",
        deep_link="/?open=notifications",
        actions=[],
        send_push=False,
    )
    unread = get_unread_count(db)
    delivered = dispatch_web_push_sync(
        notification_id=notif.id,
        title=notif.title,
        body=notif.body,
        category=notif.category,
        severity=notif.severity,
        deep_link=notif.deep_link,
        unread_count=unread,
        only_device_id=payload.device_id,
    )
    return {
        "status": "ok",
        "notification_id": notif.id,
        "delivered_devices": delivered,
        "unread_count": unread,
    }


@router.post("/push/rotate-vapid")
def rotate_vapid_keys(
    request: Request,
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> dict:
    """Rotate DB-stored VAPID keys (Admin + Sudo; invalidates old browser subscriptions)."""
    from app.models import SystemState
    from app.services.crypto_service import encrypt_secret
    from app.services.notification_service import generate_vapid_keypair

    state = db.query(SystemState).filter(SystemState.id == 1).first()
    if state is None:
        raise HTTPException(status_code=404, detail="SystemState not initialized")
    pub, priv = generate_vapid_keypair()
    state.vapid_public_key = pub
    state.vapid_private_key_enc = encrypt_secret(priv)
    db.query(PushSubscription).update({"is_active": False}, synchronize_session=False)
    record_audit(
        db,
        action="rotate_vapid_keys",
        username=admin.username,
        role=admin.role,
        target="vapid",
        ip_address=get_client_ip(request),
    )
    db.commit()
    return {"status": "rotated", "vapid_public_key": pub}

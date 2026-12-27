"""Phase 5-7 Automation Webhooks: House Mode & Multi-Member Presence."""

from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import MemberPresence, SystemState
from app.schemas import HookModeRequest, MemberPresenceRequest
from app.services.auth_service import (
    get_client_ip,
    record_audit,
    verify_scoped_api_token,
)
from app.services.cache_service import get_hot_cache
from app.services.notification_service import create_notification
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

router = APIRouter(prefix="/api/hooks", tags=["hooks"])


@router.post("/mode")
def webhook_set_house_mode(
    payload: HookModeRequest,
    request: Request,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Switch house mode securely via scoped automation token (`mode:write`)."""
    token_rec = verify_scoped_api_token(db, authorization, required_scope="mode:write")

    state = db.query(SystemState).filter(SystemState.id == 1).first()
    old_mode = state.house_mode if state else "away"
    actor = f"hook:{token_rec.name}:{payload.source_label}"

    if state is None:
        state = SystemState(id=1, house_mode=payload.house_mode.value, updated_by=actor)
        db.add(state)
    else:
        state.house_mode = payload.house_mode.value
        state.pending_house_mode = None
        state.pending_mode_at = None
        state.pending_mode_by = None
        state.updated_by = actor

    record_audit(
        db,
        action="hook_change_mode",
        username=actor,
        role="automation",
        target=payload.house_mode.value,
        ip_address=get_client_ip(request),
        detail=f"{old_mode} -> {payload.house_mode.value}",
    )
    db.commit()
    get_hot_cache().invalidate("state")

    get_sse_hub().publish_threadsafe(
        "mode_changed", {"house_mode": payload.house_mode.value, "updated_by": actor}
    )
    if state.schedule_notify_telegram and old_mode != payload.house_mode.value:
        get_telegram_service().send_text_sync(
            f"📱 [TỰ ĐỘNG HÓA '{token_rec.name}'] Đã chuyển chế độ nhà sang {payload.house_mode.value.upper()}."
        )
    if state.schedule_notify_telegram and old_mode != payload.house_mode.value:
        create_notification(
            db,
            category="mode",
            severity="info",
            title=f"Đổi chế độ → {payload.house_mode.value.upper()}",
            body=f"Tự động hóa '{token_rec.name}' đã chuyển nhà từ {old_mode.upper()} sang {payload.house_mode.value.upper()}.",
            deep_link="/?tab=overview",
            actions=[],
        )

    return {
        "status": "ok",
        "previous_mode": old_mode,
        "house_mode": payload.house_mode.value,
        "token_name": token_rec.name,
    }


@router.post("/presence")
def webhook_update_member_presence(
    payload: MemberPresenceRequest,
    request: Request,
    authorization: Optional[str] = Header(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Update a family member's presence; auto-switch to AWAY when all out or HOME on first return."""
    token_rec = verify_scoped_api_token(db, authorization, required_scope="mode:write")
    actor = f"presence:{token_rec.name}:{payload.member_key}"

    member = (
        db.query(MemberPresence)
        .filter(MemberPresence.member_key == payload.member_key)
        .first()
    )
    if member is None:
        member = MemberPresence(
            member_key=payload.member_key,
            display_name=payload.display_name.strip(),
            is_home=payload.is_home,
        )
        db.add(member)
    else:
        member.display_name = payload.display_name.strip()
        member.is_home = payload.is_home
        db.add(member)
    db.flush()

    state = db.query(SystemState).filter(SystemState.id == 1).first()
    if state is None:
        state = SystemState(id=1, house_mode="away", updated_by=actor)
        db.add(state)
        db.flush()

    old_mode = state.house_mode
    new_mode = old_mode
    members = db.query(MemberPresence).all()
    any_home = any(m.is_home for m in members)
    all_away = len(members) > 0 and not any_home

    if state.presence_auto_switch:
        if payload.is_home and old_mode in {"away", "vacation"}:
            new_mode = "home"
        elif all_away and old_mode in {"home", "guest"}:
            new_mode = "away"

    switched = new_mode != old_mode
    if switched:
        state.house_mode = new_mode
        state.pending_house_mode = None
        state.pending_mode_at = None
        state.pending_mode_by = None
        state.updated_by = actor

    record_audit(
        db,
        action="presence_update",
        username=actor,
        role="automation",
        target=payload.member_key,
        ip_address=get_client_ip(request),
        detail=f"is_home={payload.is_home}" + (f" ({old_mode}->{new_mode})" if switched else ""),
    )
    db.commit()
    get_hot_cache().invalidate("state")

    get_sse_hub().publish_threadsafe(
        "presence_updated",
        {"member_key": payload.member_key, "is_home": payload.is_home},
    )
    if switched:
        get_sse_hub().publish_threadsafe(
            "mode_changed", {"house_mode": new_mode, "updated_by": actor}
        )
        reason_vi = (
            f"{member.display_name} vừa về nhà"
            if new_mode == "home"
            else f"Tất cả {len(members)} thành viên đã rời nhà"
        )
        if state.schedule_notify_telegram:
            get_telegram_service().send_text_sync(
                f"🏠 [HIỆN DIỆN GIA ĐÌNH] {reason_vi} → Chế độ tự chuyển sang {new_mode.upper()}."
            )
            create_notification(
                db,
                category="mode",
                severity="info",
                title=f"Hiện diện → {new_mode.upper()}",
                body=f"{reason_vi}. Chế độ nhà tự chuyển sang {new_mode.upper()}.",
                deep_link="/?tab=overview",
                actions=[],
            )

    return {
        "status": "ok",
        "member_key": member.member_key,
        "display_name": member.display_name,
        "is_home": member.is_home,
        "members_home": sum(1 for m in members if m.is_home),
        "members_total": len(members),
        "mode_switched": switched,
        "house_mode": new_mode,
    }

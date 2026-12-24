"""Phase 5 Automation Webhook: GPS / iPhone Shortcuts / Home Assistant (`POST /api/hooks/mode`)."""

from typing import Optional

from fastapi import APIRouter, Depends, Header, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import SystemState
from app.schemas import HookModeRequest
from app.services.auth_service import (
    get_client_ip,
    record_audit,
    verify_scoped_api_token,
)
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

    get_sse_hub().publish_threadsafe(
        "mode_changed", {"house_mode": payload.house_mode.value, "updated_by": actor}
    )
    if state.schedule_notify_telegram and old_mode != payload.house_mode.value:
        get_telegram_service().send_text_sync(
            f"📱 [TỰ ĐỘNG HÓA '{token_rec.name}'] Đã chuyển chế độ nhà sang {payload.house_mode.value.upper()}."
        )

    return {
        "status": "ok",
        "previous_mode": old_mode,
        "house_mode": payload.house_mode.value,
        "token_name": token_rec.name,
    }

"""Phase 3 (F20): 'Quản gia AI' natural-language Q&A endpoint (authenticated)."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import AssistantQueryRequest, AssistantQueryResponse
from app.services.assistant_service import get_assistant_service
from app.services.auth_service import require_auth
from app.services.cache_service import get_hot_cache

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.post("/ask", response_model=AssistantQueryResponse)
def ask_assistant(
    payload: AssistantQueryRequest,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AssistantQueryResponse:
    sess_key = f"web:{user.id}:{(payload.session_id or 'default').strip()[:48]}"
    reply = get_assistant_service().answer_question(
        db=db,
        question=payload.question,
        explicit_camera_id=payload.camera_id,
        session_key=sess_key,
        ui_profile=(payload.ui_profile or "admin").strip().lower(),
    )
    return AssistantQueryResponse(
        answer_vi=reply.answer_vi,
        intent=reply.intent,
        snapshot_urls=reply.snapshot_urls,
        pending_action=reply.pending_action,
        tools_used=reply.tools_used,
        cards=reply.cards,
    )


@router.post("/clear")
def clear_assistant_history(
    session_id: str = Query(default="default", max_length=64),
    user: User = Depends(require_auth),
) -> dict:
    sess_key = f"web:{user.id}:{(session_id or 'default').strip()[:48]}"
    cleared = get_hot_cache().clear_assistant_session(sess_key)
    return {"status": "ok", "cleared": cleared}

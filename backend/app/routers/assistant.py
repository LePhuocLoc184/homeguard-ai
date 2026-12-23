"""Phase 3 (F20): 'Quản gia AI' natural-language Q&A endpoint (authenticated)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import AssistantQueryRequest, AssistantQueryResponse
from app.services.assistant_service import get_assistant_service
from app.services.auth_service import require_auth

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.post("/ask", response_model=AssistantQueryResponse)
def ask_assistant(
    payload: AssistantQueryRequest,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> AssistantQueryResponse:
    reply = get_assistant_service().answer_question(
        db=db,
        question=payload.question,
        explicit_camera_id=payload.camera_id,
    )
    return AssistantQueryResponse(
        answer_vi=reply.answer_vi,
        intent=reply.intent,
        snapshot_urls=reply.snapshot_urls,
        pending_action=reply.pending_action,
    )

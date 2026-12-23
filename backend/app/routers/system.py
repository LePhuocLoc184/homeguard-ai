"""System status, house-mode, and Phase 2/3 global settings endpoints."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_db
from app.models import Camera, SystemState
from app.schemas import (
    HouseMode,
    SystemModeUpdate,
    SystemSettingsUpdate,
    SystemStatusResponse,
)
from app.services.telegram_bot import get_telegram_service

router = APIRouter(prefix="/api/system", tags=["system"])


def _get_or_create_state(db: Session) -> SystemState:
    settings = get_settings()
    state = db.query(SystemState).filter(SystemState.id == 1).first()
    if state is None:
        state = SystemState(
            id=1,
            house_mode=settings.default_house_mode,
            face_match_threshold=settings.face_match_threshold,
            schedule_notify_telegram=settings.schedule_notify_telegram,
            vision_provider=settings.vision_llm_provider,
            vision_model=settings.vision_llm_model,
            vision_enable_on_yellow=settings.vision_enable_on_yellow,
            updated_by="system",
        )
        db.add(state)
        db.commit()
        db.refresh(state)
    return state


def _build_status(db: Session) -> SystemStatusResponse:
    settings = get_settings()
    state = _get_or_create_state(db)

    total_cameras = db.query(Camera).count()
    active_cameras = db.query(Camera).filter(Camera.is_active.is_(True)).count()
    offline_cameras = (
        db.query(Camera)
        .filter(Camera.is_active.is_(True), Camera.is_offline.is_(True))
        .count()
    )

    return SystemStatusResponse(
        house_mode=HouseMode(state.house_mode),
        updated_at=state.updated_at,
        updated_by=state.updated_by,
        total_cameras=total_cameras,
        active_cameras=active_cameras,
        offline_cameras=offline_cameras,
        telegram_configured=get_telegram_service().is_configured,
        ftp_enabled=settings.ftp_enabled,
        ftp_port=settings.ftp_port,
        retention_days=settings.retention_days,
        face_models_ready=get_face_engine().is_ready,
        face_match_threshold=state.face_match_threshold,
        schedule_notify_telegram=state.schedule_notify_telegram,
        vision_provider=state.vision_provider or settings.vision_llm_provider,
        vision_model=state.vision_model or settings.vision_llm_model,
        vision_api_key_configured=bool(settings.vision_llm_api_key.strip()),
        vision_api_key_masked=settings.masked_vision_api_key,
        vision_enable_on_yellow=bool(state.vision_enable_on_yellow),
        vision_daily_calls=state.vision_daily_calls,
        vision_max_daily_calls=settings.vision_llm_max_daily_calls,
    )


@router.get("/status", response_model=SystemStatusResponse)
def get_system_status(db: Session = Depends(get_db)) -> SystemStatusResponse:
    """Return current house mode and system health metadata."""
    return _build_status(db)


@router.put("/mode", response_model=SystemStatusResponse)
def set_house_mode(
    payload: SystemModeUpdate, db: Session = Depends(get_db)
) -> SystemStatusResponse:
    """Switch the global house mode (home | away | night)."""
    state = _get_or_create_state(db)
    state.house_mode = payload.house_mode.value
    state.updated_by = payload.updated_by
    db.commit()
    return _build_status(db)


@router.put("/settings", response_model=SystemStatusResponse)
def update_system_settings(
    payload: SystemSettingsUpdate, db: Session = Depends(get_db)
) -> SystemStatusResponse:
    """Update Phase 2 & Phase 3 global settings."""
    state = _get_or_create_state(db)
    if payload.face_match_threshold is not None:
        state.face_match_threshold = payload.face_match_threshold
    if payload.schedule_notify_telegram is not None:
        state.schedule_notify_telegram = payload.schedule_notify_telegram
    if payload.vision_provider is not None:
        state.vision_provider = payload.vision_provider
    if payload.vision_model is not None:
        state.vision_model = payload.vision_model
    if payload.vision_enable_on_yellow is not None:
        state.vision_enable_on_yellow = payload.vision_enable_on_yellow
    db.commit()
    return _build_status(db)

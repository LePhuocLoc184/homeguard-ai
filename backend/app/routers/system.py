"""System status, house-mode, and Phase 2-4 global settings endpoints."""

import os
import shutil
from pathlib import Path

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_db
from app.models import Camera, SystemState, User
from app.schemas import (
    HouseMode,
    SystemModeUpdate,
    SystemSettingsUpdate,
    SystemStatusResponse,
)
from app.services.auth_service import (
    get_client_ip,
    record_audit,
    require_admin,
    require_auth,
)
from app.services.sse_service import get_sse_hub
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
            daily_digest_enabled=settings.daily_digest_enabled,
            daily_digest_time=settings.daily_digest_time,
            updated_by="system",
        )
        db.add(state)
        db.commit()
        db.refresh(state)
    return state


def _storage_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = 0
    for root, _dirs, files in os.walk(path):
        for fname in files:
            try:
                total += (Path(root) / fname).stat().st_size
            except OSError:
                continue
    return round(total / (1024 * 1024), 2)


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
    disk = shutil.disk_usage(".")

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
        daily_digest_enabled=bool(state.daily_digest_enabled),
        daily_digest_time=state.daily_digest_time or settings.daily_digest_time,
        require_camera_token=settings.require_camera_token,
        storage_used_mb=_storage_size_mb(settings.storage_dir),
        disk_free_gb=round(disk.free / (1024**3), 2),
    )


@router.get("/status", response_model=SystemStatusResponse)
def get_system_status(
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    return _build_status(db)


@router.put("/mode", response_model=SystemStatusResponse)
def set_house_mode(
    payload: SystemModeUpdate,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    """Switch the global house mode (allowed for both admin and viewer)."""
    state = _get_or_create_state(db)
    old_mode = state.house_mode
    state.house_mode = payload.house_mode.value
    state.updated_by = user.username
    record_audit(
        db,
        action="change_house_mode",
        username=user.username,
        role=user.role,
        target=state.house_mode,
        ip_address=get_client_ip(request),
        detail=f"{old_mode} -> {state.house_mode}",
    )
    db.commit()
    get_sse_hub().publish_threadsafe(
        "mode_changed", {"house_mode": state.house_mode, "updated_by": user.username}
    )
    return _build_status(db)


@router.put("/settings", response_model=SystemStatusResponse)
def update_system_settings(
    payload: SystemSettingsUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    """Update Phase 2/3/4 global settings (admin only)."""
    state = _get_or_create_state(db)
    changed = []
    if payload.face_match_threshold is not None:
        state.face_match_threshold = payload.face_match_threshold
        changed.append("face_match_threshold")
    if payload.schedule_notify_telegram is not None:
        state.schedule_notify_telegram = payload.schedule_notify_telegram
        changed.append("schedule_notify_telegram")
    if payload.vision_provider is not None:
        state.vision_provider = payload.vision_provider
        changed.append("vision_provider")
    if payload.vision_model is not None:
        state.vision_model = payload.vision_model
        changed.append("vision_model")
    if payload.vision_enable_on_yellow is not None:
        state.vision_enable_on_yellow = payload.vision_enable_on_yellow
        changed.append("vision_enable_on_yellow")
    if payload.daily_digest_enabled is not None:
        state.daily_digest_enabled = payload.daily_digest_enabled
        changed.append("daily_digest_enabled")
    if payload.daily_digest_time is not None:
        state.daily_digest_time = payload.daily_digest_time
        changed.append("daily_digest_time")

    record_audit(
        db,
        action="update_settings",
        username=admin.username,
        role=admin.role,
        target="system_state",
        ip_address=get_client_ip(request),
        detail=", ".join(changed),
    )
    db.commit()
    return _build_status(db)

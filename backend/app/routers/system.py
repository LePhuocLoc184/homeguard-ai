"""System status, house-mode, and Phase 2-5 global settings endpoints."""

import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_avg_query_latency_ms, get_db
from app.models import Camera, SystemState, User
from app.schemas import (
    HouseMode,
    MaintenanceRequest,
    SystemModeUpdate,
    SystemSettingsUpdate,
    SystemStatusResponse,
)
from app.services.ai_queue import get_ai_worker_pool
from app.services.auth_service import (
    enforce_ip_allowlist,
    get_client_ip,
    is_sudo_active,
    record_audit,
    require_admin,
    require_auth,
    resolve_user_and_session,
)
from app.services.crypto_service import decrypt_secret, encrypt_secret, is_encryption_ready
from app.services.escalation_service import resolve_webhook_url
from app.services.security_utils import validate_outbound_url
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
            face_ambiguity_margin=settings.face_ambiguity_margin,
            anti_spoof_enabled=settings.anti_spoof_enabled,
            yolo_model_variant=settings.yolo_model_variant,
            vehicle_plate_hint_enabled=settings.vehicle_plate_hint_enabled,
            schedule_notify_telegram=settings.schedule_notify_telegram,
            vision_provider=settings.vision_llm_provider,
            vision_model=settings.vision_llm_model,
            vision_enable_on_yellow=settings.vision_enable_on_yellow,
            daily_digest_enabled=settings.daily_digest_enabled,
            daily_digest_time=settings.daily_digest_time,
            session_idle_timeout_minutes=settings.session_idle_timeout_minutes,
            escalation_delay_minutes=settings.escalation_delay_minutes,
            loitering_threshold_seconds=settings.loitering_threshold_seconds,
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


def _mask_key(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    if len(val) <= 8:
        return "*" * len(val)
    return f"{val[:4]}...{val[-4:]}"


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
    disk = shutil.disk_usage(str(settings.storage_dir))
    free_pct = round((disk.free / disk.total) * 100.0, 1) if disk.total else 100.0

    from app.routers.admin import _get_memory_stats

    mem = _get_memory_stats()
    q_stats = get_ai_worker_pool().stats()

    db_vision_key = decrypt_secret(state.vision_api_key_enc) if state.vision_api_key_enc else ""
    eff_vision_key = db_vision_key or settings.vision_llm_api_key.strip()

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
        ftps_enabled=settings.ftps_configured,
        retention_days=settings.retention_days,
        face_models_ready=get_face_engine().is_ready,
        face_match_threshold=state.face_match_threshold,
        face_ambiguity_margin=state.face_ambiguity_margin,
        anti_spoof_enabled=bool(state.anti_spoof_enabled),
        yolo_model_variant=state.yolo_model_variant or settings.yolo_model_variant,
        vehicle_plate_hint_enabled=bool(state.vehicle_plate_hint_enabled),
        schedule_notify_telegram=state.schedule_notify_telegram,
        vision_provider=state.vision_provider or settings.vision_llm_provider,
        vision_model=state.vision_model or settings.vision_llm_model,
        vision_api_key_configured=bool(eff_vision_key),
        vision_api_key_masked=_mask_key(eff_vision_key),
        vision_enable_on_yellow=bool(state.vision_enable_on_yellow),
        vision_daily_calls=state.vision_daily_calls,
        vision_max_daily_calls=settings.vision_llm_max_daily_calls,
        daily_digest_enabled=bool(state.daily_digest_enabled),
        daily_digest_time=state.daily_digest_time or settings.daily_digest_time,
        session_idle_timeout_minutes=state.session_idle_timeout_minutes or 60,
        escalation_delay_minutes=state.escalation_delay_minutes or 3,
        loitering_threshold_seconds=state.loitering_threshold_seconds or 90,
        webhook_configured=bool(resolve_webhook_url(state)),
        smtp_configured=bool(settings.smtp_host.strip() and settings.smtp_to.strip()),
        encryption_ready=is_encryption_ready(),
        require_camera_token=settings.require_camera_token,
        storage_used_mb=_storage_size_mb(settings.storage_dir),
        disk_free_gb=round(disk.free / (1024**3), 2),
        disk_free_percent=free_pct,
        maintenance_until=state.maintenance_until,
        maintenance_note=state.maintenance_note or "",
        db_backend="postgresql" if settings.is_postgres else "sqlite",
        avg_query_ms=get_avg_query_latency_ms(),
        ai_queue_active=q_stats["pending"],
        ai_queue_max=q_stats["max_size"],
        ram_used_mb=mem["ram_used_mb"],
        ram_total_mb=mem["ram_total_mb"],
    )


@router.get("/status", response_model=SystemStatusResponse)
def get_system_status(
    request: Request,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    enforce_ip_allowlist(request)
    return _build_status(db)


@router.put("/mode", response_model=SystemStatusResponse)
def set_house_mode(
    payload: SystemModeUpdate,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    enforce_ip_allowlist(request)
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


@router.post("/maintenance", response_model=SystemStatusResponse)
def set_system_maintenance(
    payload: MaintenanceRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    """Enable or cancel whole-house Maintenance Mode (suppresses Telegram alerts, keeps logging)."""
    enforce_ip_allowlist(request)
    state = _get_or_create_state(db)
    now = datetime.now(timezone.utc)
    if payload.minutes > 0:
        state.maintenance_until = now + timedelta(minutes=payload.minutes)
        state.maintenance_note = payload.note.strip()
        detail = f"on {payload.minutes}m ({state.maintenance_note})"
        tg_msg = f"🔧 [BẢO TRÌ TOÀN NHÀ] {user.username} đã bật chế độ Bảo trì {payload.minutes} phút." + (
            f" Ghi chú: {state.maintenance_note}" if state.maintenance_note else ""
        )
    else:
        state.maintenance_until = None
        state.maintenance_note = ""
        detail = "cancelled"
        tg_msg = f"✅ [BẢO TRÌ TOÀN NHÀ] {user.username} đã tắt chế độ Bảo trì sớm."

    state.updated_by = user.username
    record_audit(
        db,
        action="system_maintenance",
        username=user.username,
        role=user.role,
        target="system_state",
        ip_address=get_client_ip(request),
        detail=detail,
    )
    db.commit()
    get_telegram_service().send_text_sync(tg_msg)
    get_sse_hub().publish_threadsafe("mode_changed", {"house_mode": state.house_mode})
    return _build_status(db)


@router.put("/settings", response_model=SystemStatusResponse)
def update_system_settings(
    payload: SystemSettingsUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    state = _get_or_create_state(db)
    data = payload.model_dump(exclude_unset=True)

    # Require Sudo Re-Auth if updating secret URLs or API keys
    if "vision_api_key" in data or "webhook_escalation_url" in data:
        _u, sess = resolve_user_and_session(request, db)
        sudo_on, _ = is_sudo_active(sess)
        if not sudo_on:
            raise HTTPException(
                status_code=status.HTTP_428_PRECONDITION_REQUIRED,
                detail="SUDO_REQUIRED: Cần xác thực lại mật khẩu/2FA trước khi sửa API Key hoặc Webhook URL.",
            )

    changed = []
    if "vision_api_key" in data and data["vision_api_key"] is not None:
        raw_k = data.pop("vision_api_key").strip()
        state.vision_api_key_enc = encrypt_secret(raw_k) if raw_k else ""
        changed.append("vision_api_key")

    if "webhook_escalation_url" in data and data["webhook_escalation_url"] is not None:
        raw_wh = data.pop("webhook_escalation_url").strip()
        if raw_wh:
            try:
                raw_wh = validate_outbound_url(raw_wh, allow_local_http=False)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.webhook_escalation_url_enc = encrypt_secret(raw_wh) if raw_wh else ""
        changed.append("webhook_escalation_url")

    for field, val in data.items():
        if val is not None:
            setattr(state, field, val)
            changed.append(field)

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

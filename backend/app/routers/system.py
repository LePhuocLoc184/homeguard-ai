"""System status, house-mode, and Phase 2-5 global settings endpoints."""

import os
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_avg_query_latency_ms, get_db
from app.models import Camera, Event, MemberPresence, SystemState, User
from app.schemas import (
    HouseMode,
    MaintenanceRequest,
    MemberPresenceResponse,
    ModeProfilesUpdate,
    PanicRequest,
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
    require_sudo,
    resolve_user_and_session,
    sign_media_url,
)
from app.services.cache_service import get_hot_cache
from app.services.camera_service import to_storage_url
from app.services.crypto_service import decrypt_secret, encrypt_secret, is_encryption_ready
from app.services.escalation_service import dispatch_multichannel_escalation, resolve_webhook_url
from app.services.notification_service import (
    create_notification,
    get_unread_count,
    is_vapid_configured,
)
from app.services.rule_engine import DEFAULT_MODE_PROFILES, get_effective_mode_profiles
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
    used_pct = round(100.0 - free_pct, 1) if disk.total else 0.0

    from app.routers.admin import _get_memory_stats

    mem = _get_memory_stats()
    q_stats = get_ai_worker_pool().stats()
    today_vn = datetime.now(timezone.utc).astimezone(ZoneInfo(settings.timezone)).strftime("%Y-%m-%d")
    vision_calls_today = (
        int(state.vision_daily_calls or 0)
        if getattr(state, "vision_daily_date", "") == today_vn
        else 0
    )

    db_vision_key = decrypt_secret(state.vision_api_key_enc) if state.vision_api_key_enc else ""
    eff_vision_key = db_vision_key or settings.vision_llm_api_key.strip()

    return SystemStatusResponse(
        house_mode=HouseMode(state.house_mode),
        updated_at=state.updated_at,
        updated_by=state.updated_by,
        pending_house_mode=HouseMode(state.pending_house_mode)
        if state.pending_house_mode
        else None,
        pending_mode_at=state.pending_mode_at,
        revert_to_mode=HouseMode(state.revert_to_mode) if state.revert_to_mode else None,
        revert_at=state.revert_at,
        panic_active_until=state.panic_active_until,
        presence_auto_switch=bool(state.presence_auto_switch),
        night_watch_enabled=bool(state.night_watch_enabled),
        night_watch_time=state.night_watch_time or "23:00",
        mode_profiles=get_effective_mode_profiles(state),
        total_cameras=total_cameras,
        active_cameras=active_cameras,
        offline_cameras=offline_cameras,
        telegram_configured=get_telegram_service().is_configured,
        telegram_enabled=bool(settings.telegram_enabled),
        telegram_ui_hidden=bool(settings.telegram_ui_hidden),
        vapid_configured=is_vapid_configured(db),
        unread_notifications=get_unread_count(db),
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
        vision_daily_calls=vision_calls_today,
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
        disk_total_gb=round(disk.total / (1024**3), 2),
        disk_free_gb=round(disk.free / (1024**3), 2),
        disk_free_percent=free_pct,
        disk_used_percent=used_pct,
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
):
    enforce_ip_allowlist(request)
    cache = get_hot_cache()
    cached = cache.get_micro_cache("status", ttl_s=8.0)
    if cached is not None:
        etag, payload = cached
    else:
        status_obj = _build_status(db)
        payload = status_obj.model_dump(mode="json")
        etag = cache.set_micro_cache("status", payload)

    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=status.HTTP_304_NOT_MODIFIED,
            headers={"ETag": etag, "Cache-Control": "no-cache"},
        )
    return JSONResponse(content=payload, headers={"ETag": etag, "Cache-Control": "no-cache"})


@router.put("/mode", response_model=SystemStatusResponse)
def set_house_mode(
    payload: SystemModeUpdate,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    enforce_ip_allowlist(request)
    state = _get_or_create_state(db)
    now = datetime.now(timezone.utc)
    old_mode = state.house_mode

    if payload.delay_seconds > 0:
        state.pending_house_mode = payload.house_mode.value
        state.pending_mode_at = now + timedelta(seconds=payload.delay_seconds)
        state.pending_mode_by = user.username
        if payload.revert_after_minutes > 0:
            state.revert_to_mode = (
                payload.revert_to_mode.value if payload.revert_to_mode else old_mode
            )
            state.revert_at = (
                state.pending_mode_at + timedelta(minutes=payload.revert_after_minutes)
            )
        detail = f"pending {payload.house_mode.value} in {payload.delay_seconds}s"
    else:
        state.house_mode = payload.house_mode.value
        state.pending_house_mode = None
        state.pending_mode_at = None
        state.pending_mode_by = None
        state.updated_by = user.username
        if payload.revert_after_minutes > 0:
            state.revert_to_mode = (
                payload.revert_to_mode.value if payload.revert_to_mode else "home"
            )
            state.revert_at = now + timedelta(minutes=payload.revert_after_minutes)
        else:
            state.revert_to_mode = None
            state.revert_at = None
        detail = f"{old_mode} -> {state.house_mode}" + (
            f" (revert to {state.revert_to_mode} in {payload.revert_after_minutes}m)"
            if payload.revert_after_minutes > 0
            else ""
        )

    record_audit(
        db,
        action="change_house_mode",
        username=user.username,
        role=user.role,
        target=payload.house_mode.value,
        ip_address=get_client_ip(request),
        detail=detail,
    )
    db.commit()
    get_hot_cache().invalidate("state")

    if payload.delay_seconds > 0:
        get_sse_hub().publish_threadsafe(
            "mode_pending",
            {
                "pending_house_mode": state.pending_house_mode,
                "pending_mode_at": state.pending_mode_at.isoformat() if state.pending_mode_at else None,
                "updated_by": user.username,
            },
        )
    else:
        get_sse_hub().publish_threadsafe(
            "mode_changed", {"house_mode": state.house_mode, "updated_by": user.username}
        )
    return _build_status(db)


@router.post("/mode/cancel-pending", response_model=SystemStatusResponse)
def cancel_pending_house_mode(
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    enforce_ip_allowlist(request)
    state = _get_or_create_state(db)
    cancelled = state.pending_house_mode
    state.pending_house_mode = None
    state.pending_mode_at = None
    state.pending_mode_by = None
    state.revert_to_mode = None
    state.revert_at = None
    record_audit(
        db,
        action="cancel_pending_mode",
        username=user.username,
        role=user.role,
        target=str(cancelled or "none"),
        ip_address=get_client_ip(request),
    )
    db.commit()
    get_hot_cache().invalidate("state")
    get_sse_hub().publish_threadsafe(
        "mode_pending", {"pending_house_mode": None, "pending_mode_at": None}
    )
    return _build_status(db)


@router.put("/mode-profiles", response_model=SystemStatusResponse)
def update_mode_profiles(
    payload: ModeProfilesUpdate,
    request: Request,
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    """Update per-mode rule profile overrides (Admin + Sudo)."""
    import json

    state = _get_or_create_state(db)
    valid_modes = set(DEFAULT_MODE_PROFILES.keys())
    clean: Dict[str, Any] = {}
    for k, prof in payload.profiles.items():
        if k in valid_modes:
            clean[k] = prof.model_dump()
    state.mode_profiles_json = json.dumps(clean)
    record_audit(
        db,
        action="update_mode_profiles",
        username=admin.username,
        role=admin.role,
        target="mode_profiles",
        ip_address=get_client_ip(request),
        detail=", ".join(sorted(clean.keys())),
    )
    db.commit()
    get_hot_cache().invalidate("state")
    return _build_status(db)


@router.post("/mode-profiles/reset", response_model=SystemStatusResponse)
def reset_mode_profiles(
    request: Request,
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> SystemStatusResponse:
    state = _get_or_create_state(db)
    state.mode_profiles_json = "{}"
    record_audit(
        db,
        action="reset_mode_profiles",
        username=admin.username,
        role=admin.role,
        target="mode_profiles",
        ip_address=get_client_ip(request),
    )
    db.commit()
    get_hot_cache().invalidate("state")
    return _build_status(db)


@router.post("/panic")
def trigger_panic_sos(
    payload: PanicRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Trigger immediate SOS / Panic alarm with cooldown, multi-channel notify & latest 5 signed snapshots."""
    enforce_ip_allowlist(request)
    settings = get_settings()
    state = _get_or_create_state(db)
    now = datetime.now(timezone.utc)

    if state.last_panic_at is not None:
        lp = (
            state.last_panic_at.replace(tzinfo=timezone.utc)
            if state.last_panic_at.tzinfo is None
            else state.last_panic_at
        )
        elapsed = (now - lp).total_seconds()
        cd = max(5, settings.panic_cooldown_seconds)
        if elapsed < cd:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"SOS vừa được kích hoạt. Vui lòng đợi {int(cd - elapsed)}s trước khi bấm lại.",
            )

    state.last_panic_at = now
    state.panic_active_until = now + timedelta(minutes=10)
    latest_evs = (
        db.query(Event)
        .filter(Event.deleted_at.is_(None))
        .order_by(Event.created_at.desc())
        .limit(5)
        .all()
    )
    snap_urls: List[str] = []
    for ev in latest_evs:
        url = sign_media_url(to_storage_url(ev.annotated_image_path or ev.raw_image_path))
        if url:
            snap_urls.append(url)

    note_clean = payload.note.strip()
    msg = (
        f"🆘 [KHẨN CẤP SOS / PANIC] {user.username} vừa kích hoạt báo động khẩn cấp!\n"
        f"• Chế độ nhà: {state.house_mode.upper()}\n"
        + (f"• Ghi chú: {note_clean}\n" if note_clean else "")
        + f"• Ảnh gần nhất đính kèm: {len(snap_urls)} ảnh."
    )
    dispatch_res = dispatch_multichannel_escalation(
        state=state,
        subject=f"[SOS KHẨN CẤP] HomeGuard AI — Kích hoạt bởi {user.username}",
        message=msg,
    )
    create_notification(
        db,
        category="sos",
        severity="critical",
        title=f"🆘 KHẨN CẤP SOS ({user.username})",
        body=(
            f"Chế độ: {state.house_mode.upper()}"
            + (f" — {note_clean}" if note_clean else "")
            + f" • Đính kèm {len(snap_urls)} ảnh gần nhất."
        ),
        thumbnail_url=to_storage_url(latest_evs[0].annotated_image_path or latest_evs[0].raw_image_path)
        if latest_evs
        else None,
        deep_link="/?open=notifications",
        actions=["dismiss_sos"],
    )

    record_audit(
        db,
        action="panic_sos",
        username=user.username,
        role=user.role,
        target="panic",
        ip_address=get_client_ip(request),
        detail=note_clean or "manual SOS button",
    )
    db.commit()
    get_hot_cache().invalidate("state")

    get_sse_hub().publish_threadsafe(
        "panic",
        {
            "triggered_by": user.username,
            "note": note_clean,
            "timestamp": now.isoformat(),
            "panic_active_until": state.panic_active_until.isoformat(),
            "snapshot_urls": snap_urls,
        },
    )
    return {
        "status": "panic_triggered",
        "triggered_by": user.username,
        "panic_active_until": state.panic_active_until.isoformat(),
        "snapshot_urls": snap_urls,
        "channels": dispatch_res,
    }


@router.post("/panic/clear")
def clear_panic_sos(
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Clear active SOS / Panic banner manually while preserving cooldown timestamp."""
    enforce_ip_allowlist(request)
    state = _get_or_create_state(db)
    state.panic_active_until = None
    record_audit(
        db,
        action="panic_clear",
        username=user.username,
        role=user.role,
        target="panic",
        ip_address=get_client_ip(request),
        detail="manual clear SOS banner",
    )
    db.commit()
    get_hot_cache().invalidate("state")
    get_sse_hub().publish_threadsafe(
        "panic_cleared", {"cleared_by": user.username}
    )
    return {"status": "panic_cleared", "cleared_by": user.username}


@router.get("/presence", response_model=List[MemberPresenceResponse])
def list_member_presences(
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[MemberPresenceResponse]:
    rows = db.query(MemberPresence).order_by(MemberPresence.display_name.asc()).all()
    return [MemberPresenceResponse.model_validate(r) for r in rows]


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
    get_hot_cache().invalidate("state")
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
    get_hot_cache().invalidate("state")
    return _build_status(db)

"""Camera CRUD, Zone Studio, Sudo-gated credential reveal/rotation, and 1-click Ignore Mask."""

from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import (
    CameraCreate,
    CameraDiagnosticsResponse,
    CameraHeatmapResponse,
    CameraResponse,
    CameraUpdate,
    MaintenanceRequest,
    ROIConfigUpdate,
    ROIPolygon,
)
from app.services import camera_service
from app.services.cache_service import get_hot_cache
from app.services.auth_service import (
    get_client_ip,
    is_sudo_active,
    notify_security_event,
    record_audit,
    require_admin,
    require_auth,
    require_sudo,
    resolve_user_and_session,
)
from app.services.sse_service import get_sse_hub
from app.services.telegram_bot import get_telegram_service

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


@router.get("", response_model=List[CameraResponse])
def list_cameras(
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[CameraResponse]:
    """List cameras; raw FTP password / token revealed ONLY when Admin has Sudo active."""
    include_secrets = user.role == "admin"
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _until = is_sudo_active(sess)
    cameras = camera_service.list_cameras(db)
    return [
        camera_service.to_camera_response(
            cam, include_secrets=include_secrets, secrets_unlocked=(include_secrets and sudo_on)
        )
        for cam in cameras
    ]


@router.post("", response_model=CameraResponse, status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CameraResponse:
    try:
        camera = camera_service.create_camera(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _ = is_sudo_active(sess)
    record_audit(
        db,
        action="create_camera",
        username=admin.username,
        role=admin.role,
        target=camera.id,
        ip_address=get_client_ip(request),
        detail=f"name={camera.name}",
    )
    db.commit()
    get_hot_cache().invalidate("cameras")
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera.id})
    return camera_service.to_camera_response(
        camera, include_secrets=True, secrets_unlocked=sudo_on
    )


@router.patch("/{camera_id}", response_model=CameraResponse)
def update_camera(
    camera_id: str,
    payload: CameraUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CameraResponse:
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    updated = camera_service.update_camera(db, camera, payload)
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _ = is_sudo_active(sess)
    record_audit(
        db,
        action="update_camera",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=", ".join(payload.model_dump(exclude_unset=True).keys()),
    )
    db.commit()
    get_hot_cache().invalidate("cameras")
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id})
    return camera_service.to_camera_response(
        updated, include_secrets=True, secrets_unlocked=sudo_on
    )


@router.post("/{camera_id}/rotate-credentials", response_model=CameraResponse)
def rotate_credentials(
    camera_id: str,
    request: Request,
    rotate_ftp: bool = Query(default=True),
    rotate_token: bool = Query(default=True),
    friendly_ftp: bool = Query(default=True),
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """Rotate FTP password and/or HTTP ingest token (requires Sudo Re-Auth)."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    updated = camera_service.rotate_camera_credentials(
        db,
        camera,
        rotate_ftp=rotate_ftp,
        rotate_token=rotate_token,
        friendly_ftp=friendly_ftp,
    )
    ip = get_client_ip(request)
    record_audit(
        db,
        action="rotate_camera_credentials",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=ip,
        detail=f"ftp={rotate_ftp}, token={rotate_token}",
    )
    db.commit()
    notify_security_event(
        "Đã xoay mật khẩu FTP / Ingest Token của Camera",
        f"Camera: {camera.name} ({camera_id}) | Bởi: {admin.username} ({ip})",
    )
    return camera_service.to_camera_response(updated, include_secrets=True, secrets_unlocked=True)


@router.put("/{camera_id}/roi", response_model=CameraResponse)
def update_camera_roi(
    camera_id: str,
    payload: ROIConfigUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CameraResponse:
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    updated = camera_service.update_camera_roi(db, camera, payload.polygons)
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _ = is_sudo_active(sess)
    record_audit(
        db,
        action="update_camera_roi",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=f"polygons={len(payload.polygons)}",
    )
    db.commit()
    return camera_service.to_camera_response(
        updated, include_secrets=True, secrets_unlocked=sudo_on
    )


@router.post("/{camera_id}/add-ignore-zone", response_model=CameraResponse)
def append_ignore_zone(
    camera_id: str,
    zone: ROIPolygon,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """1-click append a suggested static false-positive Ignore Mask to a camera."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    existing = camera_service.parse_roi_polygons(camera.roi_polygons_json)
    existing.append(zone)
    updated = camera_service.update_camera_roi(db, camera, existing)
    record_audit(
        db,
        action="add_ignore_mask",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=zone.name,
    )
    db.commit()
    return camera_service.to_camera_response(updated, include_secrets=True)


@router.post("/{camera_id}/snooze", response_model=CameraResponse)
def snooze_camera(
    camera_id: str,
    request: Request,
    minutes: int = Query(default=15, ge=0, le=1440),
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> CameraResponse:
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    camera.snoozed_until = (
        datetime.now(timezone.utc) + timedelta(minutes=minutes)
        if minutes > 0
        else None
    )
    db.add(camera)
    record_audit(
        db,
        action="snooze_camera",
        username=user.username,
        role=user.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=f"minutes={minutes}",
    )
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id})
    return camera_service.to_camera_response(camera, include_secrets=(user.role == "admin"))


@router.post("/{camera_id}/maintenance", response_model=CameraResponse)
def set_camera_maintenance(
    camera_id: str,
    payload: MaintenanceRequest,
    request: Request,
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """Enable or cancel per-camera Maintenance Mode (e.g. electrician visit, guests)."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    now = datetime.now(timezone.utc)
    if payload.minutes > 0:
        camera.maintenance_until = now + timedelta(minutes=payload.minutes)
        camera.maintenance_note = payload.note.strip()
        detail = f"on {payload.minutes}m ({camera.maintenance_note})"
        tg_msg = f"🔧 [BẢO TRÌ CAMERA] '{camera.name}' tạm ngưng cảnh báo {payload.minutes} phút." + (
            f" Ghi chú: {camera.maintenance_note}" if camera.maintenance_note else ""
        )
    else:
        camera.maintenance_until = None
        camera.maintenance_note = ""
        detail = "cancelled"
        tg_msg = f"✅ [BẢO TRÌ CAMERA] '{camera.name}' đã bật lại cảnh báo sớm."

    db.add(camera)
    record_audit(
        db,
        action="camera_maintenance",
        username=user.username,
        role=user.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=detail,
    )
    db.commit()
    db.refresh(camera)
    get_hot_cache().invalidate("cameras")
    get_telegram_service().send_text_sync(tg_msg)
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id})
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _ = is_sudo_active(sess)
    return camera_service.to_camera_response(
        camera, include_secrets=(user.role == "admin"), secrets_unlocked=(user.role == "admin" and sudo_on)
    )


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(
    camera_id: str,
    request: Request,
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> None:
    """Delete camera (requires Sudo Re-Auth)."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    record_audit(
        db,
        action="delete_camera",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=f"name={camera.name}",
    )
    camera_service.delete_camera(db, camera)
    get_hot_cache().invalidate("cameras")
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id, "deleted": True})


@router.post("/{camera_id}/set-reference", response_model=CameraResponse)
def set_camera_reference(
    camera_id: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """Calibrate latest snapshot as baseline reference frame & sharpness for Tamper Detection."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    try:
        updated = camera_service.set_camera_reference_frame(db, camera)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="set_camera_reference",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=f"baseline_sharpness={updated.tamper_baseline_sharpness}",
    )
    db.commit()
    _u, sess = resolve_user_and_session(request, db)
    sudo_on, _ = is_sudo_active(sess)
    return camera_service.to_camera_response(
        updated, include_secrets=True, secrets_unlocked=sudo_on
    )


@router.get("/{camera_id}/diagnostics", response_model=CameraDiagnosticsResponse)
def get_camera_diagnostics(
    camera_id: str,
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> CameraDiagnosticsResponse:
    """Return runtime health, frame-diff skips, rate-limit drops, sharpness & 7d FP diagnostics."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    return camera_service.get_camera_diagnostics(db, camera)


@router.get("/{camera_id}/heatmap", response_model=CameraHeatmapResponse)
def get_camera_heatmap(
    camera_id: str,
    days: int = Query(default=7, ge=1, le=90),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> CameraHeatmapResponse:
    """Return normalized 32x18 detection heatmap grid over the past N days (cached 5m)."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    return camera_service.compute_camera_heatmap(db, camera, days=days)


@router.get("/{camera_id}/suggested-ignore-zones")
def get_suggested_ignore_zones(
    camera_id: str,
    days: int = Query(default=14, ge=1, le=60),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Cluster 14-day overlapping false positives (IoU >= 0.5, >= 3 hits) for 1-click Zone Studio approval."""
    from app.services.event_service import cluster_false_positive_zones

    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    zones = cluster_false_positive_zones(
        db=db, camera_id=camera_id, days=days, iou_threshold=0.50, min_occurrences=3
    )
    return {"camera_id": camera_id, "days": days, "zones": zones}

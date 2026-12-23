"""Camera CRUD, ROI configuration, credential rotation, and snooze endpoints (RBAC protected)."""

from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.schemas import CameraCreate, CameraResponse, CameraUpdate, ROIConfigUpdate
from app.services import camera_service
from app.services.auth_service import (
    get_client_ip,
    record_audit,
    require_admin,
    require_auth,
)
from app.services.sse_service import get_sse_hub

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


@router.get("", response_model=List[CameraResponse])
def list_cameras(
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[CameraResponse]:
    """List cameras; connection secrets are visible only to admin."""
    include_secrets = user.role == "admin"
    cameras = camera_service.list_cameras(db)
    return [
        camera_service.to_camera_response(cam, include_secrets=include_secrets)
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
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera.id})
    return camera_service.to_camera_response(camera, include_secrets=True)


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
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id})
    return camera_service.to_camera_response(updated, include_secrets=True)


@router.post("/{camera_id}/rotate-credentials", response_model=CameraResponse)
def rotate_credentials(
    camera_id: str,
    request: Request,
    rotate_ftp: bool = Query(default=True),
    rotate_token: bool = Query(default=True),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """Rotate FTP password and/or HTTP ingest token for a camera."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(status_code=404, detail=f"Camera '{camera_id}' not found")
    updated = camera_service.rotate_camera_credentials(
        db, camera, rotate_ftp=rotate_ftp, rotate_token=rotate_token
    )
    record_audit(
        db,
        action="rotate_camera_credentials",
        username=admin.username,
        role=admin.role,
        target=camera_id,
        ip_address=get_client_ip(request),
        detail=f"ftp={rotate_ftp}, token={rotate_token}",
    )
    db.commit()
    return camera_service.to_camera_response(updated, include_secrets=True)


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
    return camera_service.to_camera_response(updated, include_secrets=True)


@router.post("/{camera_id}/snooze", response_model=CameraResponse)
def snooze_camera(
    camera_id: str,
    request: Request,
    minutes: int = Query(default=15, ge=0, le=1440),
    user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """Snooze or unsnooze alerts for a camera (allowed for viewer & admin)."""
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
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id})
    return camera_service.to_camera_response(camera, include_secrets=(user.role == "admin"))


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(
    camera_id: str,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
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
    get_sse_hub().publish_threadsafe("camera_updated", {"camera_id": camera_id, "deleted": True})

"""Camera CRUD, ROI configuration, and snooze endpoints."""

from datetime import datetime, timedelta, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import CameraCreate, CameraResponse, CameraUpdate, ROIConfigUpdate
from app.services import camera_service

router = APIRouter(prefix="/api/cameras", tags=["cameras"])


@router.get("", response_model=List[CameraResponse])
def list_cameras(db: Session = Depends(get_db)) -> List[CameraResponse]:
    """List all registered cameras and their FTP/HTTP connection details."""
    cameras = camera_service.list_cameras(db)
    return [camera_service.to_camera_response(cam) for cam in cameras]


@router.post("", response_model=CameraResponse, status_code=status.HTTP_201_CREATED)
def create_camera(
    payload: CameraCreate, db: Session = Depends(get_db)
) -> CameraResponse:
    """Register a new camera."""
    try:
        camera = camera_service.create_camera(db, payload)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return camera_service.to_camera_response(camera)


@router.patch("/{camera_id}", response_model=CameraResponse)
def update_camera(
    camera_id: str, payload: CameraUpdate, db: Session = Depends(get_db)
) -> CameraResponse:
    """Update camera settings or toggle active status."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    updated = camera_service.update_camera(db, camera, payload)
    return camera_service.to_camera_response(updated)


@router.put("/{camera_id}/roi", response_model=CameraResponse)
def update_camera_roi(
    camera_id: str, payload: ROIConfigUpdate, db: Session = Depends(get_db)
) -> CameraResponse:
    """Save normalized ROI polygons for a camera (F07)."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    updated = camera_service.update_camera_roi(db, camera, payload.polygons)
    return camera_service.to_camera_response(updated)


@router.post("/{camera_id}/snooze", response_model=CameraResponse)
def snooze_camera(
    camera_id: str,
    minutes: int = Query(default=15, ge=0, le=1440),
    db: Session = Depends(get_db),
) -> CameraResponse:
    """Snooze Telegram alerts for a camera for N minutes (0 = clear snooze)."""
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
    db.commit()
    db.refresh(camera)
    return camera_service.to_camera_response(camera)


@router.delete("/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_camera(camera_id: str, db: Session = Depends(get_db)) -> None:
    """Delete a camera and its recorded events."""
    camera = camera_service.get_camera(db, camera_id)
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )
    camera_service.delete_camera(db, camera)

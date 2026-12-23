"""F14: Automatic house-mode schedule CRUD endpoints (RBAC protected)."""

import json
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import HouseModeSchedule, User
from app.schemas import HouseMode, ScheduleCreate, ScheduleResponse, ScheduleUpdate
from app.services.auth_service import (
    get_client_ip,
    record_audit,
    require_admin,
    require_auth,
)

router = APIRouter(prefix="/api/schedules", tags=["schedules"])


def _to_schedule_response(sched: HouseModeSchedule) -> ScheduleResponse:
    try:
        days = json.loads(sched.days_of_week_json or "[]")
    except (ValueError, TypeError):
        days = [0, 1, 2, 3, 4, 5, 6]
    return ScheduleResponse(
        id=sched.id,
        name=sched.name,
        target_mode=HouseMode(sched.target_mode),
        trigger_time=sched.trigger_time,
        days_of_week=days,
        is_enabled=sched.is_enabled,
        last_triggered_date=sched.last_triggered_date,
        created_at=sched.created_at,
        updated_at=sched.updated_at,
    )


@router.get("", response_model=List[ScheduleResponse])
def list_schedules(
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[ScheduleResponse]:
    items = (
        db.query(HouseModeSchedule)
        .order_by(HouseModeSchedule.trigger_time.asc())
        .all()
    )
    return [_to_schedule_response(s) for s in items]


@router.post("", response_model=ScheduleResponse, status_code=status.HTTP_201_CREATED)
def create_schedule(
    payload: ScheduleCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScheduleResponse:
    sched = HouseModeSchedule(
        name=payload.name,
        target_mode=payload.target_mode.value,
        trigger_time=payload.trigger_time,
        days_of_week_json=json.dumps(sorted(set(payload.days_of_week))),
        is_enabled=payload.is_enabled,
    )
    db.add(sched)
    record_audit(
        db,
        action="create_schedule",
        username=admin.username,
        role=admin.role,
        target=payload.name,
        ip_address=get_client_ip(request),
        detail=f"{payload.trigger_time} -> {payload.target_mode.value}",
    )
    db.commit()
    db.refresh(sched)
    return _to_schedule_response(sched)


@router.patch("/{schedule_id}", response_model=ScheduleResponse)
def update_schedule(
    schedule_id: int,
    payload: ScheduleUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ScheduleResponse:
    sched = (
        db.query(HouseModeSchedule)
        .filter(HouseModeSchedule.id == schedule_id)
        .first()
    )
    if sched is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lịch hẹn"
        )
    data = payload.model_dump(exclude_unset=True)
    if "target_mode" in data and data["target_mode"] is not None:
        sched.target_mode = data["target_mode"].value
    if "days_of_week" in data and data["days_of_week"] is not None:
        sched.days_of_week_json = json.dumps(sorted(set(data["days_of_week"])))
    for field in ("name", "trigger_time", "is_enabled"):
        if field in data:
            setattr(sched, field, data[field])

    db.add(sched)
    db.commit()
    db.refresh(sched)
    return _to_schedule_response(sched)


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(
    schedule_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    sched = (
        db.query(HouseModeSchedule)
        .filter(HouseModeSchedule.id == schedule_id)
        .first()
    )
    if sched is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy lịch hẹn"
        )
    record_audit(
        db,
        action="delete_schedule",
        username=admin.username,
        role=admin.role,
        target=sched.name,
        ip_address=get_client_ip(request),
    )
    db.delete(sched)
    db.commit()

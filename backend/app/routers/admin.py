"""Phase 4 Admin: System health, manual retention cleanup, SQLite backup zip, audit logs, users."""

import io
import os
import platform
import shutil
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_db
from app.models import AuditLog, User
from app.schemas import (
    AuditLogListResponse,
    AuditLogResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.services.auth_service import (
    get_client_ip,
    hash_password,
    record_audit,
    require_admin,
)
from app.services.retention_service import cleanup_old_events

router = APIRouter(prefix="/api/admin", tags=["admin"])

_PROCESS_START_TIME = time.time()


def _dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for root, _dirs, files in os.walk(path):
        for fname in files:
            try:
                total += (Path(root) / fname).stat().st_size
            except OSError:
                continue
    return total


def _get_memory_stats() -> dict:
    """Read lightweight RAM metrics without requiring psutil (Linux /proc or Windows ctypes)."""
    try:
        meminfo = Path("/proc/meminfo")
        if meminfo.exists():
            data = {}
            for line in meminfo.read_text().splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    num = int(parts[1].strip().split()[0])
                    data[parts[0]] = num * 1024
            total = data.get("MemTotal", 0)
            avail = data.get("MemAvailable", data.get("MemFree", 0))
            used = max(0, total - avail)
            return {
                "ram_total_mb": round(total / (1024 * 1024), 1),
                "ram_used_mb": round(used / (1024 * 1024), 1),
                "ram_percent": round((used / total) * 100, 1) if total else 0.0,
            }
        if platform.system() == "Windows":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MEMORYSTATUSEX()
            stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
            total = stat.ullTotalPhys
            used = total - stat.ullAvailPhys
            return {
                "ram_total_mb": round(total / (1024 * 1024), 1),
                "ram_used_mb": round(used / (1024 * 1024), 1),
                "ram_percent": float(stat.dwMemoryLoad),
            }
    except Exception:
        pass
    return {"ram_total_mb": 0.0, "ram_used_mb": 0.0, "ram_percent": 0.0}


@router.get("/system-health")
def get_system_health(
    _admin: User = Depends(require_admin),
) -> dict:
    """Return VPS disk, RAM, uptime, storage size, and loaded AI models."""
    settings = get_settings()
    disk = shutil.disk_usage(".")
    db_file = Path("./data/homeguard.db")
    db_size_mb = round(db_file.stat().st_size / (1024 * 1024), 2) if db_file.exists() else 0.0
    storage_mb = round(_dir_size_bytes(settings.storage_dir) / (1024 * 1024), 2)

    yolo_onnx = Path(settings.yolo_model_path).with_suffix(".onnx")
    yolo_loaded = str(yolo_onnx) if (settings.yolo_use_onnx and yolo_onnx.exists()) else settings.yolo_model_path

    return {
        "uptime_seconds": int(time.time() - _PROCESS_START_TIME),
        "app_env": settings.app_env,
        "disk_total_gb": round(disk.total / (1024**3), 2),
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "disk_used_percent": round(((disk.total - disk.free) / disk.total) * 100, 1) if disk.total else 0.0,
        "db_size_mb": db_size_mb,
        "storage_size_mb": storage_mb,
        "yolo_model": yolo_loaded,
        "face_models_ready": get_face_engine().is_ready,
        **_get_memory_stats(),
    }


@router.post("/cleanup")
def trigger_cleanup_now(
    request: Request,
    retention_days: Optional[int] = Query(default=None, ge=0, le=3650),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Manually prune unstarred events older than retention_days."""
    settings = get_settings()
    days = settings.retention_days if retention_days is None else retention_days
    deleted = cleanup_old_events(days)

    record_audit(
        db,
        action="manual_cleanup",
        username=admin.username,
        role=admin.role,
        target=f"retention_days={days}",
        ip_address=get_client_ip(request),
        detail=f"Deleted {deleted} expired unstarred event(s)",
    )
    db.commit()
    return {"deleted_events": deleted, "retention_days": days}


@router.get("/backup")
def download_backup_zip(
    request: Request,
    include_snapshots: bool = Query(default=False),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Create a safe online SQLite backup (.zip) excluding .env secrets."""
    settings = get_settings()
    db_path = Path("./data/homeguard.db")
    if not db_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file database.")

    record_audit(
        db,
        action="download_backup",
        username=admin.username,
        role=admin.role,
        target="homeguard_backup.zip",
        ip_address=get_client_ip(request),
        detail=f"include_snapshots={include_snapshots}",
    )
    db.commit()

    buf = io.BytesIO()
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_db_path = Path(tmp.name)

    try:
        src_conn = sqlite3.connect(str(db_path))
        dst_conn = sqlite3.connect(str(tmp_db_path))
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(tmp_db_path, arcname="data/homeguard.db")
            if settings.faces_dir.exists():
                for p in settings.faces_dir.rglob("*"):
                    if p.is_file():
                        zf.write(p, arcname=str(p).replace("\\", "/"))
            if include_snapshots and settings.snapshots_dir.exists():
                for p in settings.snapshots_dir.rglob("*"):
                    if p.is_file():
                        zf.write(p, arcname=str(p).replace("\\", "/"))
    finally:
        tmp_db_path.unlink(missing_ok=True)

    buf.seek(0)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    headers = {"Content-Disposition": f'attachment; filename="homeguard_backup_{stamp}.zip"'}
    return StreamingResponse(buf, media_type="application/zip", headers=headers)


@router.get("/audit-logs", response_model=AuditLogListResponse)
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    total = query.count()
    items = query.order_by(AuditLog.created_at.desc()).offset(offset).limit(limit).all()
    return AuditLogListResponse(
        total=total,
        items=[AuditLogResponse.model_validate(i) for i in items],
    )


@router.get("/users", response_model=List[UserResponse])
def list_users(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[UserResponse]:
    users = db.query(User).order_by(User.created_at.asc()).all()
    return [UserResponse.model_validate(u) for u in users]


@router.post("/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserResponse:
    username = payload.username.strip()
    if db.query(User).filter(User.username == username).first() is not None:
        raise HTTPException(status_code=400, detail=f"Tài khoản '{username}' đã tồn tại.")

    user = User(
        username=username,
        password_hash=hash_password(payload.password),
        role=payload.role.value,
        is_active=True,
    )
    db.add(user)
    record_audit(
        db,
        action="create_user",
        username=admin.username,
        role=admin.role,
        target=username,
        ip_address=get_client_ip(request),
        detail=f"role={user.role}",
    )
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserResponse:
    target = db.query(User).filter(User.id == user_id).first()
    if target is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài khoản.")

    if target.id == admin.id and payload.is_active is False:
        raise HTTPException(status_code=400, detail="Không thể tự khóa tài khoản đang đăng nhập.")
    if target.id == admin.id and payload.role is not None and payload.role.value != "admin":
        raise HTTPException(status_code=400, detail="Không thể tự hạ quyền chính mình.")

    changes = []
    if payload.is_active is not None:
        target.is_active = payload.is_active
        if not payload.is_active:
            target.token_version += 1
        changes.append(f"is_active={payload.is_active}")
    if payload.role is not None:
        target.role = payload.role.value
        target.token_version += 1
        changes.append(f"role={target.role}")
    if payload.reset_password:
        target.password_hash = hash_password(payload.reset_password)
        target.token_version += 1
        changes.append("password_reset")

    db.add(target)
    record_audit(
        db,
        action="update_user",
        username=admin.username,
        role=admin.role,
        target=target.username,
        ip_address=get_client_ip(request),
        detail=", ".join(changes),
    )
    db.commit()
    db.refresh(target)
    return UserResponse.model_validate(target)

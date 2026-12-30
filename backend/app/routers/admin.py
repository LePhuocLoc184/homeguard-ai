"""Phase 4 & 5 Admin Router:
- System & Model Health (7-day quality breakdown, clock drift, low-disk)
- Manual cleanup, Encrypted .hgbackup Export / Verify / Restore (Sudo protected)
- Hash-Chained Audit Logs + Integrity Verifier
- Family Users CRUD + Scoped API Tokens + Multi-channel Escalation Test
"""

import io
import json
import logging
import os
import platform
import secrets
import shutil
import sqlite3
import tempfile
import time
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional
from zoneinfo import ZoneInfo

from urllib.parse import urlparse
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import StreamingResponse
from sqlalchemy import and_, or_, text
from sqlalchemy.orm import Session

from app.ai_pipeline import get_ai_pipeline
from app.ai_pipeline.face_recognizer import get_face_engine
from app.ai_pipeline.pose_estimator import get_pose_estimator
from app.config import PROJECT_ROOT, get_settings
from app.database import engine, get_avg_query_latency_ms, get_db
from app.models import ApiToken, AuditLog, Camera, Event, KnownFace, Notification, SystemState, User
from app.schemas import (
    ApiTokenCreateRequest,
    ApiTokenResponse,
    AuditLogListResponse,
    AuditLogResponse,
    StorageSummaryResponse,
    UserCreateRequest,
    UserResponse,
    UserUpdateRequest,
)
from app.services.ai_queue import get_ai_worker_pool
from app.services.auth_service import (
    get_client_ip,
    hash_password,
    notify_security_event,
    record_audit,
    require_admin,
    require_sudo,
    sha256_hex,
    verify_audit_chain,
)
from app.services.cache_service import get_hot_cache
from app.services.crypto_service import (
    BACKUP_MAGIC,
    decrypt_backup_bytes,
    encrypt_backup_bytes,
    is_encryption_ready,
)
from app.services.escalation_service import dispatch_multichannel_escalation
from app.services.event_service import decode_cursor, encode_cursor
from app.services.retention_service import cleanup_old_events, cleanup_orphan_storage_files
from app.services.security_utils import is_vapid_subject_valid

logger = logging.getLogger(__name__)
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
    except Exception as exc:
        logger.debug("Memory stat read unavailable: %s", exc)
    return {"ram_total_mb": 0.0, "ram_used_mb": 0.0, "ram_percent": 0.0}


def _get_db_metrics(db: Session) -> dict:
    """Inspect PostgreSQL pool/cache/table metrics OR SQLite metrics without failing."""
    settings = get_settings()
    avg_q = get_avg_query_latency_ms()
    if settings.is_postgres:
        parsed = urlparse(settings.effective_database_url.replace("postgresql+psycopg://", "postgresql://"))
        pg_info: dict = {
            "db_backend": "postgresql",
            "db_role": parsed.username or "unknown",
            "db_ssl": settings.db_sslmode,
            "avg_query_ms": avg_q,
            "cache_hit_ratio": None,
            "audit_append_only": False,
            "pool": {},
            "table_rows": {},
        }
        try:
            pool = engine.pool
            pg_info["pool"] = {
                "size": pool.size(),
                "checked_out": pool.checkedout(),
                "checked_in": pool.checkedin(),
                "overflow": pool.overflow(),
            }
        except Exception:
            pass
        try:
            row = db.execute(
                text(
                    "SELECT CASE WHEN sum(heap_blks_hit + heap_blks_read) > 0 "
                    "THEN round((sum(heap_blks_hit)::numeric * 100.0) / sum(heap_blks_hit + heap_blks_read), 2) "
                    "ELSE 100.0 END AS hit_pct FROM pg_statio_user_tables"
                )
            ).fetchone()
            if row and row[0] is not None:
                pg_info["cache_hit_ratio"] = float(row[0])
            can_upd = db.execute(text("SELECT has_table_privilege(current_user, 'audit_logs', 'UPDATE')")).scalar()
            can_del = db.execute(text("SELECT has_table_privilege(current_user, 'audit_logs', 'DELETE')")).scalar()
            pg_info["audit_append_only"] = not (bool(can_upd) or bool(can_del))
            pg_size = db.execute(text("SELECT pg_database_size(current_database())")).scalar() or 0
            pg_info["db_size_mb"] = round(float(pg_size) / (1024 * 1024), 2)
            tbl_rows = db.execute(
                text(
                    "SELECT relname, round(pg_total_relation_size(relid)::numeric / (1024*1024), 2) AS mb "
                    "FROM pg_catalog.pg_statio_user_tables "
                    "ORDER BY pg_total_relation_size(relid) DESC LIMIT 5"
                )
            ).fetchall()
            pg_info["top_tables"] = [{"table": str(r[0]), "total_mb": float(r[1] or 0)} for r in tbl_rows]
        except Exception:
            pass
        pg_info["table_rows"] = {
            "cameras": db.query(Camera).count(),
            "events": db.query(Event).count(),
            "known_faces": db.query(KnownFace).count(),
            "audit_logs": db.query(AuditLog).count(),
            "users": db.query(User).count(),
        }
        return pg_info

    db_file = settings.sqlite_file_path
    db_size_mb = round(db_file.stat().st_size / (1024 * 1024), 2) if (db_file and db_file.exists()) else 0.0
    return {
        "db_backend": "sqlite",
        "db_role": "sqlite-file",
        "db_ssl": "n/a",
        "avg_query_ms": avg_q,
        "cache_hit_ratio": None,
        "audit_append_only": False,
        "db_size_mb": db_size_mb,
        "pool": {"size": 1, "checked_out": 0, "checked_in": 1, "overflow": 0},
        "table_rows": {
            "cameras": db.query(Camera).count(),
            "events": db.query(Event).count(),
            "known_faces": db.query(KnownFace).count(),
            "audit_logs": db.query(AuditLog).count(),
            "users": db.query(User).count(),
        },
    }


@router.get("/system-health")
def get_system_health(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Return VPS disk/RAM/uptime, PostgreSQL/SQLite pool metrics, 7-day quality, thumbnails & AI queue."""
    settings = get_settings()
    disk = shutil.disk_usage(str(settings.storage_dir))
    storage_mb = round(_dir_size_bytes(settings.storage_dir) / (1024 * 1024), 2)
    db_metrics = _get_db_metrics(db)

    state = db.query(SystemState).filter(SystemState.id == 1).first()
    configured_variant = state.yolo_model_variant if state else settings.yolo_model_variant

    cutoff_7d = datetime.now(timezone.utc) - timedelta(days=7)
    evs_7d = (
        db.query(Event)
        .filter(Event.created_at >= cutoff_7d, Event.deleted_at.is_(None))
        .all()
    )
    q_7d = {
        "total": len(evs_7d),
        "GREEN": sum(1 for e in evs_7d if e.alert_level == "GREEN"),
        "YELLOW": sum(1 for e in evs_7d if e.alert_level == "YELLOW"),
        "RED": sum(1 for e in evs_7d if e.alert_level == "RED"),
        "false_positive": sum(1 for e in evs_7d if e.is_false_positive),
        "enhanced_count": sum(1 for e in evs_7d if e.enhanced_applied),
    }

    thumbnail_count = (
        db.query(Event)
        .filter(Event.thumbnail_path.is_not(None), Event.deleted_at.is_(None))
        .count()
    )
    trash_count = db.query(Event).filter(Event.deleted_at.is_not(None)).count()

    all_cams = db.query(Camera).all()
    drifted_cameras = [
        {"id": c.id, "name": c.name, "drift_seconds": c.clock_drift_seconds}
        for c in all_cams
        if c.clock_drift_seconds is not None
        and abs(c.clock_drift_seconds) > settings.clock_drift_warn_seconds
    ]
    total_skipped_static = sum(int(getattr(c, "skipped_static_frames", 0) or 0) for c in all_cams)
    total_skipped_illum = sum(int(getattr(c, "skipped_illumination_frames", 0) or 0) for c in all_cams)
    total_dropped_rl = sum(int(getattr(c, "dropped_rate_limit_count", 0) or 0) for c in all_cams)
    lat_stats = get_hot_cache().get_ai_latency_stats()

    today_vn = (
        datetime.now(timezone.utc)
        .astimezone(ZoneInfo(settings.timezone))
        .strftime("%Y-%m-%d")
    )
    llm_daily_used = (
        int(state.vision_daily_calls or 0)
        if (state and state.vision_daily_date == today_vn)
        else 0
    )

    free_pct = round((disk.free / disk.total) * 100, 1) if disk.total else 100.0
    return {
        "uptime_seconds": int(time.time() - _PROCESS_START_TIME),
        "app_env": settings.app_env,
        "disk_total_gb": round(disk.total / (1024**3), 2),
        "disk_free_gb": round(disk.free / (1024**3), 2),
        "disk_free_percent": free_pct,
        "disk_used_percent": round(100.0 - free_pct, 1),
        "low_disk_warning": free_pct < settings.low_disk_warn_percent,
        "storage_size_mb": storage_mb,
        "thumbnail_count": thumbnail_count,
        "trash_count": trash_count,
        "ai_queue": get_ai_worker_pool().stats(),
        "ai_latency_p50_ms": lat_stats["p50"],
        "ai_latency_p95_ms": lat_stats["p95"],
        "ai_latency_samples": lat_stats["count"],
        "total_skipped_static_frames": total_skipped_static,
        "skipped_illumination_frames": total_skipped_illum,
        "total_dropped_rate_limit": total_dropped_rl,
        "yolo_model": get_ai_pipeline().active_yolo_model or configured_variant,
        "yolo_configured_variant": configured_variant,
        "face_models_ready": get_face_engine().is_ready,
        "pose_model": get_pose_estimator().status_code,
        "pose_model_ready": get_pose_estimator().is_ready,
        "pose_model_status": get_pose_estimator().status_label,
        "llm_gate_mode": settings.vision_llm_gate_mode,
        "llm_daily_used": llm_daily_used,
        "llm_daily_max": settings.vision_llm_max_daily_calls,
        "llm_reserve_red_calls": settings.vision_llm_reserve_red_calls,
        "llm_skipped_by_offline_ai": int(getattr(state, "llm_skipped_by_offline_ai", 0) or 0) if state else 0,
        "llm_skipped_by_dedup": int(getattr(state, "llm_skipped_by_dedup", 0) or 0) if state else 0,
        "llm_called_ambiguous": int(getattr(state, "llm_called_ambiguous", 0) or 0) if state else 0,
        "llm_called_manual": int(getattr(state, "llm_called_manual", 0) or 0) if state else 0,
        "encryption_ready": is_encryption_ready(),
        "ftps_enabled": settings.ftps_configured,
        "vapid_subject_valid": is_vapid_subject_valid(settings.vapid_subject),
        "quality_7d": q_7d,
        "clock_drifted_cameras": drifted_cameras,
        **db_metrics,
        **_get_memory_stats(),
    }


@router.get("/storage-summary", response_model=StorageSummaryResponse)
def get_storage_summary(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> StorageSummaryResponse:
    """Summarize DB record counts (events, notifications, read-only audit_logs) and storage disk usage."""
    events_total = int(db.query(Event).count())
    events_trashed = int(db.query(Event).filter(Event.deleted_at.is_not(None)).count())
    events_active = events_total - events_trashed
    events_starred = int(db.query(Event).filter(Event.is_starred.is_(True)).count())
    notifications_total = int(db.query(Notification).count())
    notifications_unread = int(
        db.query(Notification).filter(Notification.is_read.is_(False)).count()
    )
    notifications_read = notifications_total - notifications_unread
    audit_logs_count = int(db.query(AuditLog).count())

    settings = get_settings()
    storage_root = settings.storage_dir.resolve()
    files_cnt = 0
    total_bytes = 0
    if storage_root.exists():
        for item in storage_root.rglob("*"):
            if item.is_file():
                files_cnt += 1
                try:
                    total_bytes += item.stat().st_size
                except OSError:
                    pass

    return StorageSummaryResponse(
        events_total=events_total,
        events_active=events_active,
        events_trashed=events_trashed,
        events_starred=events_starred,
        notifications_total=notifications_total,
        notifications_unread=notifications_unread,
        notifications_read=notifications_read,
        audit_logs_count=audit_logs_count,
        storage_files_count=files_cnt,
        storage_bytes=total_bytes,
        storage_mb=round(total_bytes / (1024 * 1024), 2),
    )


@router.post("/cleanup")
def trigger_cleanup_now(
    request: Request,
    retention_days: Optional[int] = Query(default=None, ge=0, le=3650),
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> dict:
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


@router.post("/cleanup-orphans")
def trigger_orphan_cleanup(
    request: Request,
    dry_run: bool = Query(default=True),
    min_age_hours: int = Query(default=24, ge=0, le=720),
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> dict:
    """Scan or purge orphan snapshot/thumbnail files unreferenced by DB older than min_age_hours (Admin+Sudo)."""
    res = cleanup_orphan_storage_files(db, dry_run=dry_run, min_age_hours=min_age_hours)
    if not dry_run:
        record_audit(
            db,
            action="cleanup_orphans",
            username=admin.username,
            role=admin.role,
            target="storage",
            ip_address=get_client_ip(request),
            detail=f"deleted={res['deleted_count']} freed_mb={res['freed_mb']}",
        )
        db.commit()
    return res


def _build_raw_backup_zip(include_snapshots: bool) -> bytes:
    settings = get_settings()
    if not settings.is_sqlite or settings.sqlite_file_path is None:
        raise HTTPException(
            status_code=400,
            detail="Hệ thống đang chạy PostgreSQL — hãy dùng script backend/scripts/backup_pg.py (pg_dump -Fc).",
        )
    db_path = settings.sqlite_file_path
    if not db_path.exists():
        raise HTTPException(status_code=404, detail="Không tìm thấy file database.")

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

    return buf.getvalue()


@router.post("/backup")
def download_backup_post(
    request: Request,
    include_snapshots: bool = Form(default=False),
    passphrase: str = Form(default=""),
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
):
    """Preferred: POST form body keeps the backup passphrase out of URLs / proxy access logs."""
    return _build_backup_response(request, include_snapshots, passphrase or None, admin, db)


@router.get("/backup")
def download_backup_zip(
    request: Request,
    include_snapshots: bool = Query(default=False),
    passphrase: Optional[str] = Query(default=None),
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
):
    """Download safe SQLite backup as `.zip` or passphrase-encrypted `.hgbackup` (requires Sudo)."""
    return _build_backup_response(request, include_snapshots, passphrase, admin, db)


def _build_backup_response(
    request: Request,
    include_snapshots: bool,
    passphrase: Optional[str],
    admin: User,
    db: Session,
):
    zip_bytes = _build_raw_backup_zip(include_snapshots)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    if passphrase and passphrase.strip():
        try:
            enc_bytes = encrypt_backup_bytes(zip_bytes, passphrase.strip())
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        fname = f"homeguard_backup_{stamp}.hgbackup"
        media_type = "application/octet-stream"
        payload_bytes = enc_bytes
    else:
        fname = f"homeguard_backup_{stamp}.zip"
        media_type = "application/zip"
        payload_bytes = zip_bytes

    record_audit(
        db,
        action="download_backup",
        username=admin.username,
        role=admin.role,
        target=fname,
        ip_address=get_client_ip(request),
        detail=f"encrypted={bool(passphrase)} snapshots={include_snapshots}",
    )
    db.commit()

    return StreamingResponse(
        io.BytesIO(payload_bytes),
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/backup/verify")
async def verify_backup_archive(
    file: UploadFile = File(...),
    passphrase: str = Form(default=""),
    _admin: User = Depends(require_sudo),
) -> dict:
    """Verify integrity & table contents of a `.zip` or encrypted `.hgbackup` file without overwriting DB."""
    blob = await file.read()
    is_encrypted = blob.startswith(BACKUP_MAGIC)
    if is_encrypted:
        if not passphrase:
            raise HTTPException(status_code=400, detail="File .hgbackup yêu cầu nhập mật khẩu giải mã.")
        try:
            zip_bytes = decrypt_backup_bytes(blob, passphrase)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        zip_bytes = blob

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            names = zf.namelist()
            if "data/homeguard.db" not in names:
                raise ValueError("Không tìm thấy data/homeguard.db bên trong bản sao lưu.")
            db_raw = zf.read("data/homeguard.db")
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Tệp sao lưu không phải gói ZIP hợp lệ.") from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        tmp_path.write_bytes(db_raw)
    try:
        conn = sqlite3.connect(str(tmp_path))
        try:
            check = conn.execute("PRAGMA integrity_check").fetchone()
            cams = conn.execute("SELECT COUNT(*) FROM cameras").fetchone()[0]
            evs = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        finally:
            conn.close()
    finally:
        tmp_path.unlink(missing_ok=True)

    return {
        "valid": check and check[0] == "ok",
        "encrypted": is_encrypted,
        "files_count": len(names),
        "cameras_count": cams,
        "events_count": evs,
    }


@router.post("/backup/restore")
async def restore_backup_archive(
    request: Request,
    file: UploadFile = File(...),
    passphrase: str = Form(default=""),
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> dict:
    """Restore SQLite database (and face samples) from verified `.zip` or `.hgbackup` (requires Sudo)."""
    blob = await file.read()
    if blob.startswith(BACKUP_MAGIC):
        if not passphrase:
            raise HTTPException(status_code=400, detail="File .hgbackup yêu cầu mật khẩu giải mã.")
        try:
            zip_bytes = decrypt_backup_bytes(blob, passphrase)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    else:
        zip_bytes = blob

    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            if "data/homeguard.db" not in zf.namelist():
                raise HTTPException(status_code=400, detail="Thiếu data/homeguard.db trong file backup.")
            db_raw = zf.read("data/homeguard.db")
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="File backup hỏng.") from exc

    settings = get_settings()
    if not settings.is_sqlite or settings.sqlite_file_path is None:
        raise HTTPException(
            status_code=400,
            detail="Khôi phục trực tiếp qua Web chỉ hỗ trợ SQLite; với PostgreSQL hãy dùng pg_restore.",
        )

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        tmp_path = Path(tmp.name)
        tmp_path.write_bytes(db_raw)

    try:
        src = sqlite3.connect(str(tmp_path))
        chk = src.execute("PRAGMA integrity_check").fetchone()
        if not chk or chk[0] != "ok":
            src.close()
            raise HTTPException(status_code=400, detail="SQLite integrity_check thất bại.")
        dst = sqlite3.connect(str(settings.sqlite_file_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    finally:
        tmp_path.unlink(missing_ok=True)

    from app.database import init_db

    init_db()
    record_audit(
        db,
        action="restore_backup",
        username=admin.username,
        role=admin.role,
        target=file.filename or "backup",
        ip_address=get_client_ip(request),
    )
    db.commit()
    notify_security_event(
        "Đã khôi phục dữ liệu từ bản Backup",
        f"Thực hiện bởi: {admin.username} | IP: {get_client_ip(request)}",
    )
    return {"status": "restored"}


@router.get("/audit-logs", response_model=AuditLogListResponse)
def list_audit_logs(
    action: Optional[str] = Query(default=None),
    cursor: Optional[str] = Query(default=None, max_length=128),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> AuditLogListResponse:
    query = db.query(AuditLog)
    if action:
        query = query.filter(AuditLog.action == action)
    total = query.count()

    if cursor:
        decoded = decode_cursor(cursor)
        if decoded is not None:
            c_ts, c_id = decoded
            query = query.filter(
                or_(
                    AuditLog.created_at < c_ts,
                    and_(AuditLog.created_at == c_ts, AuditLog.id < c_id),
                )
            )
        rows = (
            query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .limit(limit + 1)
            .all()
        )
    else:
        rows = (
            query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(offset)
            .limit(limit + 1)
            .all()
        )

    has_more = len(rows) > limit
    items = rows[:limit]
    next_cursor = encode_cursor(items[-1].created_at, items[-1].id) if (has_more and items) else None
    return AuditLogListResponse(
        total=total,
        items=[AuditLogResponse.model_validate(i) for i in items],
        next_cursor=next_cursor,
    )


@router.get("/audit-logs/verify")
def check_audit_integrity(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Verify hash-chained integrity of all audit_logs entries."""
    return verify_audit_chain(db)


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
    admin: User = Depends(require_sudo),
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
    ip = get_client_ip(request)
    record_audit(
        db,
        action="create_user",
        username=admin.username,
        role=admin.role,
        target=username,
        ip_address=ip,
        detail=f"role={user.role}",
    )
    db.commit()
    db.refresh(user)
    notify_security_event(
        "Tạo tài khoản gia đình mới",
        f"Tài khoản mới: {username} ({user.role}) | Tạo bởi: {admin.username} ({ip})",
    )
    return UserResponse.model_validate(user)


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdateRequest,
    request: Request,
    admin: User = Depends(require_sudo),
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
    ip = get_client_ip(request)
    record_audit(
        db,
        action="update_user",
        username=admin.username,
        role=admin.role,
        target=target.username,
        ip_address=ip,
        detail=", ".join(changes),
    )
    db.commit()
    db.refresh(target)
    notify_security_event(
        "Thay đổi phân quyền / trạng thái tài khoản",
        f"Đối tượng: {target.username} | Thay đổi: {', '.join(changes)} | Bởi: {admin.username}",
    )
    return UserResponse.model_validate(target)


# --- Scoped Automation API Tokens ---

ALLOWED_TOKEN_SCOPES = {"mode:write", "camera:read", "health:read"}


@router.get("/api-tokens", response_model=List[ApiTokenResponse])
def list_api_tokens(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> List[ApiTokenResponse]:
    rows = (
        db.query(ApiToken)
        .filter(ApiToken.revoked_at.is_(None))
        .order_by(ApiToken.created_at.desc())
        .all()
    )
    out = []
    for r in rows:
        try:
            scopes = json.loads(r.scopes_json or "[]")
        except (ValueError, TypeError):
            scopes = []
        out.append(
            ApiTokenResponse(
                id=r.id,
                name=r.name,
                token_prefix=r.token_prefix,
                scopes=scopes,
                created_by=r.created_by,
                expires_at=r.expires_at,
                last_used_at=r.last_used_at,
                created_at=r.created_at,
                raw_token=None,
            )
        )
    return out


@router.post("/api-tokens", response_model=ApiTokenResponse, status_code=status.HTTP_201_CREATED)
def create_api_token(
    payload: ApiTokenCreateRequest,
    request: Request,
    admin: User = Depends(require_sudo),
    db: Session = Depends(get_db),
) -> ApiTokenResponse:
    scopes = [s for s in payload.scopes if s in ALLOWED_TOKEN_SCOPES] or ["mode:write"]
    raw_token = f"hgk_{secrets.token_urlsafe(28)}"
    now = datetime.now(timezone.utc)
    expires_at = (
        now + timedelta(days=payload.expires_in_days) if payload.expires_in_days else None
    )

    rec = ApiToken(
        name=payload.name.strip(),
        token_prefix=raw_token[:10],
        token_hash=sha256_hex(raw_token),
        scopes_json=json.dumps(scopes),
        created_by=admin.username,
        expires_at=expires_at,
    )
    db.add(rec)
    record_audit(
        db,
        action="create_api_token",
        username=admin.username,
        role=admin.role,
        target=rec.name,
        ip_address=get_client_ip(request),
        detail=f"scopes={scopes}",
    )
    db.commit()
    db.refresh(rec)
    return ApiTokenResponse(
        id=rec.id,
        name=rec.name,
        token_prefix=rec.token_prefix,
        scopes=scopes,
        created_by=rec.created_by,
        expires_at=rec.expires_at,
        last_used_at=rec.last_used_at,
        created_at=rec.created_at,
        raw_token=raw_token,
    )


@router.delete("/api-tokens/{token_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_api_token(
    token_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    rec = db.query(ApiToken).filter(ApiToken.id == token_id).first()
    if rec is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy API token.")
    rec.revoked_at = datetime.now(timezone.utc)
    db.add(rec)
    record_audit(
        db,
        action="revoke_api_token",
        username=admin.username,
        role=admin.role,
        target=rec.name,
        ip_address=get_client_ip(request),
    )
    db.commit()


@router.post("/test-escalation")
def test_multichannel_escalation(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Send a test notification across Notification Center, Web Push, Webhook, SMTP, and (if enabled) Telegram."""
    from app.services.notification_service import create_notification, dispatch_web_push_sync, get_unread_count

    state = db.query(SystemState).filter(SystemState.id == 1).first()
    res = dispatch_multichannel_escalation(
        state=state,
        subject="[HomeGuard AI] Kiểm tra kênh cảnh báo khẩn cấp",
        message=f"🔔 [TEST] Tin nhắn thử nghiệm kênh cảnh báo từ Admin '{admin.username}'.",
    )
    notif = create_notification(
        db,
        category="system",
        severity="info",
        title="Kiểm tra kênh cảnh báo",
        body=f"Admin '{admin.username}' vừa chạy bài kiểm tra kênh cảnh báo hệ thống.",
        deep_link="/?open=notifications",
        actions=[],
        send_push=False,
    )
    delivered = dispatch_web_push_sync(
        notification_id=notif.id,
        title=notif.title,
        body=notif.body,
        category="system",
        severity="info",
        deep_link=notif.deep_link,
        unread_count=get_unread_count(db),
    )
    res["web_push"] = delivered > 0
    res["delivered_devices"] = delivered
    return {"status": "sent", "channels": res}

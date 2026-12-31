"""HTTP snapshot ingestion endpoint supporting multipart field variants, raw binary & Bearer/Header tokens."""

import hmac
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Camera, User
from app.schemas import IngestResponse
from app.services import event_service, ingestion_service
from app.services.ai_queue import AIQueueFullError, run_ai_task
from app.services.auth_service import get_optional_user
from app.services.cache_service import get_hot_cache
from app.services.crypto_service import decrypt_secret

router = APIRouter(prefix="/api/ingest", tags=["ingest"])

_MULTIPART_FILE_KEYS = ("file", "image", "snapshot", "pic")


def _extract_token(
    x_camera_token: Optional[str], authorization: Optional[str]
) -> Optional[str]:
    if x_camera_token is not None and x_camera_token.strip():
        return x_camera_token.strip()
    if authorization:
        raw = authorization.strip()
        if raw.lower().startswith("bearer "):
            tok = raw[7:].strip()
            if tok:
                return tok
    return None


@router.post("/{camera_id}", response_model=IngestResponse)
async def ingest_snapshot(
    camera_id: str,
    request: Request,
    x_camera_token: Optional[str] = Header(default=None, alias="X-Camera-Token"),
    authorization: Optional[str] = Header(default=None, alias="Authorization"),
    user: Optional[User] = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> IngestResponse:
    settings = get_settings()
    camera = db.query(Camera).filter(Camera.id == camera_id).first()
    if camera is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Camera '{camera_id}' not found",
        )

    provided_token = _extract_token(x_camera_token, authorization)
    if provided_token is not None:
        expected = decrypt_secret(camera.ingest_token)
        if not expected or not hmac.compare_digest(provided_token, expected):
            if get_hot_cache().should_record_auth_failure(f"http:{camera_id}", min_interval_s=5.0):
                ingestion_service.record_camera_connection_event(
                    db,
                    camera_id,
                    status="auth_failed",
                    detail="Sai X-Camera-Token hoặc Authorization Bearer",
                    source="http",
                    increment_field="rejected_bad_token_count",
                )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-Camera-Token or Bearer token",
            )
    elif settings.require_camera_token and user is None:
        if get_hot_cache().should_record_auth_failure(f"http:{camera_id}", min_interval_s=5.0):
            ingestion_service.record_camera_connection_event(
                db,
                camera_id,
                status="auth_failed",
                detail="Thiếu X-Camera-Token hoặc phiên đăng nhập",
                source="http",
                increment_field="rejected_bad_token_count",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Camera-Token or authenticated session",
        )

    content_type = (request.headers.get("content-type") or "").lower()
    source = str(request.query_params.get("source") or "http")[:24]
    force_analyze = str(request.query_params.get("force_analyze") or "").lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    image_bytes = b""
    filename = "snapshot.jpg"

    if "multipart/form-data" in content_type:
        form = await request.form()
        if form.get("source"):
            source = str(form.get("source"))[:24]
        if form.get("force_analyze") is not None:
            force_analyze = str(form.get("force_analyze")).lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
        upload = None
        for key in _MULTIPART_FILE_KEYS:
            cand = form.get(key)
            if cand is not None and hasattr(cand, "read"):
                upload = cand
                break
        if upload is None:
            for _k, cand in form.multi_items():
                if hasattr(cand, "read"):
                    upload = cand
                    break
        if upload is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No image file field found in multipart/form-data",
            )
        image_bytes = await upload.read()
        filename = getattr(upload, "filename", None) or "snapshot.jpg"
    elif (
        content_type.startswith("image/")
        or "application/octet-stream" in content_type
        or not content_type
    ):
        image_bytes = await request.body()
        ext_guess = ".jpg"
        if "png" in content_type:
            ext_guess = ".png"
        elif "webp" in content_type:
            ext_guess = ".webp"
        elif "bmp" in content_type:
            ext_guess = ".bmp"
        filename = str(request.query_params.get("filename") or f"snapshot{ext_guess}")
        if not image_bytes:
            ingestion_service.record_camera_connection_event(
                db,
                camera_id,
                status="corrupt_image",
                detail="HTTP body rỗng (0 byte)",
                file_name=filename,
                source=source,
                increment_field="rejected_corrupt_count",
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Empty binary image payload",
            )
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported Content-Type; use multipart/form-data or image/* raw binary",
        )

    max_bytes = max(settings.max_upload_mb, 1) * 1024 * 1024
    if len(image_bytes) > max_bytes:
        ingestion_service.record_camera_connection_event(
            db,
            camera_id,
            status="too_large",
            detail=f"File vượt quá giới hạn {settings.max_upload_mb}MB",
            file_name=filename,
            source=source,
        )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File exceeds maximum size of {settings.max_upload_mb}MB",
        )

    def _run_job():
        from app.database import db_session

        with db_session() as worker_db:
            proc_status, message, ev = ingestion_service.process_snapshot_bytes(
                db=worker_db,
                camera_id=camera_id,
                image_bytes=image_bytes,
                original_filename=filename,
                source=source,
                force_analyze=force_analyze,
            )
            ev_resp = event_service.to_event_response(ev) if ev else None
            return proc_status, message, ev_resp

    # Release read-only DB transaction before awaiting slow CPU/LLM worker job
    db.rollback()

    try:
        proc_status, message, ev_resp = await run_ai_task(_run_job)
    except AIQueueFullError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=str(exc)
        ) from exc
    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc

    return IngestResponse(
        status=proc_status,
        message=message,
        event=ev_resp,
    )

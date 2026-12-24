"""HTTP snapshot ingestion endpoint with encrypted X-Camera-Token & Web session auth."""

import hmac
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Header,
    HTTPException,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import Camera, User
from app.schemas import IngestResponse
from app.services import event_service, ingestion_service
from app.services.ai_queue import AIQueueFullError, run_ai_task
from app.services.auth_service import get_optional_user
from app.services.crypto_service import decrypt_secret

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("/{camera_id}", response_model=IngestResponse)
async def ingest_snapshot(
    camera_id: str,
    file: UploadFile = File(...),
    source: str = Form(default="http"),
    force_analyze: bool = Form(default=False),
    x_camera_token: Optional[str] = Header(default=None, alias="X-Camera-Token"),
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

    if x_camera_token is not None:
        expected = decrypt_secret(camera.ingest_token)
        if not expected or not hmac.compare_digest(x_camera_token.strip(), expected):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-Camera-Token",
            )
    elif settings.require_camera_token and user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Camera-Token or authenticated session",
        )

    image_bytes = await file.read()
    filename = file.filename or "snapshot.jpg"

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

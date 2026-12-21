"""HTTP snapshot ingestion endpoint for cameras, Web Simulator, and local scripts."""

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas import IngestResponse
from app.services import event_service, ingestion_service

router = APIRouter(prefix="/api/ingest", tags=["ingest"])


@router.post("/{camera_id}", response_model=IngestResponse)
async def ingest_snapshot(
    camera_id: str,
    file: UploadFile = File(...),
    source: str = Form(default="http"),
    db: Session = Depends(get_db),
) -> IngestResponse:
    """Receive a camera snapshot via HTTP multipart upload and run the AI pipeline."""
    image_bytes = await file.read()
    filename = file.filename or "snapshot.jpg"

    try:
        proc_status, message, event = ingestion_service.process_snapshot_bytes(
            db=db,
            camera_id=camera_id,
            image_bytes=image_bytes,
            original_filename=filename,
            source=source,
        )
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
        event=event_service.to_event_response(event) if event else None,
    )

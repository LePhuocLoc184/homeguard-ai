"""F08/F09/F22: Known faces directory and multi-sample enrollment endpoints (RBAC protected)."""

import json
import uuid
from pathlib import Path
from typing import List

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile, status
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_db
from app.models import FaceEmbedding, KnownFace, User
from app.schemas import (
    FaceEmbeddingResponse,
    FaceTrustLevel,
    KnownFaceCreate,
    KnownFaceResponse,
    KnownFaceUpdate,
)
from app.services.auth_service import (
    get_client_ip,
    record_audit,
    require_admin,
    require_auth,
)
from app.services.camera_service import to_storage_url

router = APIRouter(prefix="/api/faces", tags=["faces"])


def _to_face_response(kf: KnownFace) -> KnownFaceResponse:
    try:
        days = json.loads(kf.allowed_days_json or "[]")
    except (ValueError, TypeError):
        days = [0, 1, 2, 3, 4, 5, 6]

    samples = [
        FaceEmbeddingResponse(
            id=emb.id,
            sample_image_url=to_storage_url(emb.sample_image_path),
            created_at=emb.created_at,
        )
        for emb in kf.embeddings
    ]
    return KnownFaceResponse(
        id=kf.id,
        name=kf.name,
        trust_level=FaceTrustLevel(kf.trust_level),
        always_allowed=kf.always_allowed,
        allowed_days=days,
        allowed_start=kf.allowed_start,
        allowed_end=kf.allowed_end,
        notify_on_green=kf.notify_on_green,
        sample_count=len(samples),
        samples=samples,
        created_at=kf.created_at,
        updated_at=kf.updated_at,
    )


@router.get("", response_model=List[KnownFaceResponse])
def list_faces(
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> List[KnownFaceResponse]:
    faces = db.query(KnownFace).order_by(KnownFace.created_at.desc()).all()
    return [_to_face_response(kf) for kf in faces]


@router.post("", response_model=KnownFaceResponse, status_code=status.HTTP_201_CREATED)
def create_face(
    payload: KnownFaceCreate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> KnownFaceResponse:
    kf = KnownFace(
        name=payload.name,
        trust_level=payload.trust_level.value,
        always_allowed=payload.always_allowed,
        allowed_days_json=json.dumps(sorted(set(payload.allowed_days))),
        allowed_start=payload.allowed_start,
        allowed_end=payload.allowed_end,
        notify_on_green=payload.notify_on_green,
    )
    db.add(kf)
    db.flush()
    record_audit(
        db,
        action="create_face",
        username=admin.username,
        role=admin.role,
        target=kf.name,
        ip_address=get_client_ip(request),
        detail=f"trust={kf.trust_level}",
    )
    db.commit()
    db.refresh(kf)
    return _to_face_response(kf)


@router.patch("/{face_id}", response_model=KnownFaceResponse)
def update_face(
    face_id: int,
    payload: KnownFaceUpdate,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> KnownFaceResponse:
    kf = db.query(KnownFace).filter(KnownFace.id == face_id).first()
    if kf is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy hồ sơ khuôn mặt"
        )

    data = payload.model_dump(exclude_unset=True)
    if "trust_level" in data and data["trust_level"] is not None:
        kf.trust_level = data["trust_level"].value
    if "allowed_days" in data and data["allowed_days"] is not None:
        kf.allowed_days_json = json.dumps(sorted(set(data["allowed_days"])))
    for field in ("name", "always_allowed", "allowed_start", "allowed_end", "notify_on_green"):
        if field in data:
            setattr(kf, field, data[field])

    db.add(kf)
    record_audit(
        db,
        action="update_face",
        username=admin.username,
        role=admin.role,
        target=kf.name,
        ip_address=get_client_ip(request),
        detail=", ".join(data.keys()),
    )
    db.commit()
    db.refresh(kf)
    return _to_face_response(kf)


@router.delete("/{face_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_face(
    face_id: int,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    kf = db.query(KnownFace).filter(KnownFace.id == face_id).first()
    if kf is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy hồ sơ khuôn mặt"
        )
    for emb in kf.embeddings:
        if emb.sample_image_path:
            Path(emb.sample_image_path).unlink(missing_ok=True)
    record_audit(
        db,
        action="delete_face",
        username=admin.username,
        role=admin.role,
        target=kf.name,
        ip_address=get_client_ip(request),
    )
    db.delete(kf)
    db.commit()


@router.post("/{face_id}/samples", response_model=KnownFaceResponse)
async def upload_face_samples(
    face_id: int,
    request: Request,
    files: List[UploadFile] = File(...),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> KnownFaceResponse:
    kf = db.query(KnownFace).filter(KnownFace.id == face_id).first()
    if kf is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy hồ sơ khuôn mặt"
        )

    engine = get_face_engine()
    settings = get_settings()
    face_dir = settings.faces_dir / str(face_id)
    face_dir.mkdir(parents=True, exist_ok=True)

    for upload in files:
        raw_bytes = await upload.read()
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File '{upload.filename}' không phải ảnh hợp lệ.",
            )

        try:
            embedding = engine.extract_single_face_embedding(img)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
        except RuntimeError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
            ) from exc

        sample_path = face_dir / f"{uuid.uuid4().hex[:10]}.jpg"
        cv2.imwrite(str(sample_path), img)
        db.add(
            FaceEmbedding(
                face_id=kf.id,
                embedding_json=json.dumps(embedding),
                sample_image_path=str(sample_path),
            )
        )

    record_audit(
        db,
        action="upload_face_samples",
        username=admin.username,
        role=admin.role,
        target=kf.name,
        ip_address=get_client_ip(request),
        detail=f"samples={len(files)}",
    )
    db.commit()
    db.refresh(kf)
    return _to_face_response(kf)


@router.delete("/{face_id}/samples/{sample_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_face_sample(
    face_id: int,
    sample_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    emb = (
        db.query(FaceEmbedding)
        .filter(FaceEmbedding.id == sample_id, FaceEmbedding.face_id == face_id)
        .first()
    )
    if emb is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy ảnh mẫu"
        )
    if emb.sample_image_path:
        Path(emb.sample_image_path).unlink(missing_ok=True)
    db.delete(emb)
    db.commit()

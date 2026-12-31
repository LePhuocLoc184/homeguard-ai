"""F08/F09/F22 + Phase 6: Known faces CRUD, non-blocking OpenCV extraction, hot-cache invalidation."""

import asyncio
import io
import json
import uuid
from pathlib import Path
from typing import List

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile, status
from PIL import Image, ImageOps
from sqlalchemy.orm import Session

from app.ai_pipeline.face_recognizer import get_face_engine
from app.config import get_settings
from app.database import get_db
from app.models import FaceEmbedding, KnownFace, SystemState, User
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
    sign_media_url,
)
from app.services.cache_service import get_hot_cache
from app.services.camera_service import to_storage_url

router = APIRouter(prefix="/api/faces", tags=["faces"])


def _to_face_response(kf: KnownFace) -> KnownFaceResponse:
    try:
        days = json.loads(kf.allowed_days_json or "[]")
    except (ValueError, TypeError):
        days = [0, 1, 2, 3, 4, 5, 6]

    samples = []
    for emb in kf.embeddings:
        try:
            warns = json.loads(emb.quality_warnings_json or "[]")
        except (ValueError, TypeError):
            warns = []
        samples.append(
            FaceEmbeddingResponse(
                id=emb.id,
                sample_image_url=sign_media_url(to_storage_url(emb.sample_image_path)),
                quality_score=emb.quality_score,
                quality_warnings=warns,
                lighting_condition=getattr(emb, "lighting_condition", None) or "normal",
                created_at=emb.created_at,
            )
        )
    missing_dark = len(samples) > 0 and not any(
        s.lighting_condition == "dark" for s in samples
    )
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
        missing_low_light_sample=missing_dark,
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


def _decode_bgr_with_exif(raw_bytes: bytes, max_pixels: int) -> np.ndarray:
    """Safely decode an uploaded face photo with decompression-bomb guard & EXIF upright transpose."""
    if not raw_bytes:
        raise ValueError("File ảnh trống.")
    Image.MAX_IMAGE_PIXELS = max(1_000_000, int(max_pixels))
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            w, h = img.size
            if (w * h) > max_pixels:
                raise ValueError("Độ phân giải ảnh vượt quá giới hạn an toàn.")
            img.load()
            normalized = ImageOps.exif_transpose(img)
            if normalized.mode != "RGB":
                normalized = normalized.convert("RGB")
            rgb = np.asarray(normalized)
            return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    except ValueError:
        raise
    except Exception:
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            raise ValueError("File không phải ảnh hợp lệ.")
        if (img.shape[0] * img.shape[1]) > max_pixels:
            raise ValueError("Độ phân giải ảnh vượt quá giới hạn an toàn.")
        return img


@router.post("/compare")
async def compare_two_face_photos(
    file_a: UploadFile = File(...),
    file_b: UploadFile = File(...),
    threshold: float = Form(default=0.363),
    _user: User = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict:
    """Visual Threshold Lab: compare 2 photos directly and return similarity, quality & verdict."""
    settings = get_settings()
    bytes_a = await file_a.read()
    bytes_b = await file_b.read()
    state = db.query(SystemState).filter(SystemState.id == 1).first()
    eff_thresh = threshold if threshold > 0 else (state.face_match_threshold if state else 0.363)
    db.rollback()
    engine = get_face_engine()

    def _run_compare():
        try:
            img_a = _decode_bgr_with_exif(bytes_a, settings.max_image_pixels)
            img_b = _decode_bgr_with_exif(bytes_b, settings.max_image_pixels)
        except ValueError as exc:
            raise ValueError(f"Vui lòng chọn 2 file ảnh hợp lệ ({exc}).") from exc
        return engine.compare_two_images(img_a, img_b, threshold=eff_thresh)

    try:
        return await asyncio.to_thread(_run_compare)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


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
    get_hot_cache().invalidate("faces")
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
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ khuôn mặt")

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
    get_hot_cache().invalidate("faces")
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
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ khuôn mặt")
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
    get_hot_cache().invalidate("faces")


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
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ khuôn mặt")
    kf_name = kf.name
    # Release DB transaction before running CPU-heavy face extraction loop
    db.rollback()

    engine = get_face_engine()
    settings = get_settings()
    face_dir = settings.faces_dir / str(face_id)
    face_dir.mkdir(parents=True, exist_ok=True)

    extracted_samples = []
    for upload in files:
        raw_bytes = await upload.read()

        def _extract_one(data: bytes, fname: str):
            try:
                img = _decode_bgr_with_exif(data, settings.max_image_pixels)
            except ValueError as exc:
                raise ValueError(f"File '{fname}': {exc}") from exc
            emb, qs, qw, light_cond = engine.extract_single_face_with_quality_and_lighting(img)
            out_path = face_dir / f"{uuid.uuid4().hex[:10]}.jpg"
            cv2.imwrite(str(out_path), img)
            return emb, qs, qw, light_cond, out_path

        try:
            extracted_samples.append(
                await asyncio.to_thread(_extract_one, raw_bytes, upload.filename or "sample.jpg")
            )
        except ValueError as exc:
            for _, _, _, _, prev_path in extracted_samples:
                prev_path.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            for _, _, _, _, prev_path in extracted_samples:
                prev_path.unlink(missing_ok=True)
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    kf = db.query(KnownFace).filter(KnownFace.id == face_id).first()
    if kf is None:
        for _, _, _, _, prev_path in extracted_samples:
            prev_path.unlink(missing_ok=True)
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ khuôn mặt")

    for embedding, q_score, q_warns, light_cond, sample_path in extracted_samples:
        db.add(
            FaceEmbedding(
                face_id=kf.id,
                embedding_json=json.dumps(embedding),
                sample_image_path=str(sample_path),
                quality_score=q_score,
                quality_warnings_json=json.dumps(q_warns),
                lighting_condition=light_cond,
            )
        )

    record_audit(
        db,
        action="upload_face_samples",
        username=admin.username,
        role=admin.role,
        target=kf_name,
        ip_address=get_client_ip(request),
        detail=f"samples={len(extracted_samples)}",
    )
    db.commit()
    db.refresh(kf)
    get_hot_cache().invalidate("faces")
    return _to_face_response(kf)


@router.delete("/{face_id}/samples/{sample_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_face_sample(
    face_id: int,
    sample_id: int,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> None:
    emb = (
        db.query(FaceEmbedding)
        .filter(FaceEmbedding.id == sample_id, FaceEmbedding.face_id == face_id)
        .first()
    )
    if emb is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy ảnh mẫu")
    if emb.sample_image_path:
        Path(emb.sample_image_path).unlink(missing_ok=True)
    db.delete(emb)
    db.commit()
    get_hot_cache().invalidate("faces")

"""Phase 2: Lightweight Face Recognition (OpenCV YuNet + SFace) & Schedule Check."""

import json
import logging
import threading
from datetime import datetime
from functools import lru_cache
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import cv2
import numpy as np

from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineStage
from app.config import get_settings
from app.database import db_session
from app.models import KnownFace

logger = logging.getLogger(__name__)


def is_within_allowed_schedule(
    always_allowed: bool,
    allowed_days_json: str,
    allowed_start: str,
    allowed_end: str,
    now_utc: datetime,
    tz_name: str,
) -> bool:
    """Check whether current local time falls inside a person's allowed schedule."""
    if always_allowed:
        return True

    local_now = now_utc.astimezone(ZoneInfo(tz_name))
    try:
        allowed_days = json.loads(allowed_days_json)
    except (ValueError, TypeError):
        allowed_days = [0, 1, 2, 3, 4, 5, 6]

    if local_now.weekday() not in allowed_days:
        return False

    current_hhmm = local_now.strftime("%H:%M")
    if allowed_start <= allowed_end:
        return allowed_start <= current_hhmm <= allowed_end
    # Overnight window (e.g. 22:00 -> 06:00)
    return current_hhmm >= allowed_start or current_hhmm <= allowed_end


class FaceEngine:
    """Thread-safe wrapper around OpenCV YuNet (detector) + SFace (recognizer)."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._lock = threading.Lock()
        self._detector = None
        self._recognizer = None
        self._warned_missing = False

    @property
    def is_ready(self) -> bool:
        """Return True if both YuNet and SFace ONNX files exist."""
        return (
            self._settings.yunet_model_path.exists()
            and self._settings.sface_model_path.exists()
        )

    def _ensure_loaded(self) -> bool:
        if not self.is_ready:
            if not self._warned_missing:
                logger.warning(
                    "Face models not found in %s. Run 'python backend/scripts/download_face_models.py'. "
                    "Continuing with YOLO-only detection.",
                    self._settings.models_dir,
                )
                self._warned_missing = True
            return False

        if self._detector is None or self._recognizer is None:
            self._detector = cv2.FaceDetectorYN.create(
                str(self._settings.yunet_model_path),
                "",
                (320, 320),
                score_threshold=self._settings.face_detection_threshold,
                nms_threshold=0.3,
                top_k=10,
            )
            self._recognizer = cv2.FaceRecognizerSF.create(
                str(self._settings.sface_model_path),
                "",
            )
        return True

    def extract_single_face_embedding(self, image_bgr: np.ndarray) -> List[float]:
        """Extract 128-D SFace embedding from an enrollment image with exactly 1 face."""
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Ảnh không hợp lệ hoặc bị hỏng.")

        with self._lock:
            if not self._ensure_loaded():
                raise RuntimeError(
                    "Chưa có model YuNet/SFace trong backend/models/. "
                    "Hãy chạy script python backend/scripts/download_face_models.py trước."
                )

            h, w = image_bgr.shape[:2]
            self._detector.setInputSize((w, h))
            _, faces = self._detector.detect(image_bgr)

            if faces is None or len(faces) == 0:
                raise ValueError(
                    "Không phát hiện được khuôn mặt nào trong ảnh. Vui lòng chụp/chọn ảnh rõ mặt hơn."
                )
            if len(faces) > 1:
                raise ValueError(
                    f"Phát hiện {len(faces)} khuôn mặt trong ảnh. Vui lòng chỉ chụp/chọn ảnh có đúng 1 người."
                )

            aligned = self._recognizer.alignCrop(image_bgr, faces[0])
            feature = self._recognizer.feature(aligned)
            return [float(v) for v in feature.flatten()]

    def extract_best_face_in_crop(self, crop_bgr: np.ndarray) -> Optional[np.ndarray]:
        """Detect the most prominent face inside a cropped person ROI and return its embedding."""
        if crop_bgr is None or crop_bgr.size == 0:
            return None
        h, w = crop_bgr.shape[:2]
        if h < 20 or w < 20:
            return None

        with self._lock:
            if not self._ensure_loaded():
                return None
            self._detector.setInputSize((w, h))
            _, faces = self._detector.detect(crop_bgr)
            if faces is None or len(faces) == 0:
                return None

            # Pick face with highest detection score (index 14 in YuNet output)
            best_face = max(faces, key=lambda f: float(f[14]))
            aligned = self._recognizer.alignCrop(crop_bgr, best_face)
            feature = self._recognizer.feature(aligned)
            return feature

    def cosine_similarity(self, feat_a: np.ndarray, vec_b: List[float]) -> float:
        """Compute SFace cosine similarity between a live feature and stored embedding."""
        b_arr = np.array(vec_b, dtype=np.float32).reshape(1, -1)
        if self._recognizer is not None:
            return float(
                self._recognizer.match(
                    feat_a, b_arr, cv2.FaceRecognizerSF_FR_COSINE
                )
            )
        a_flat = feat_a.flatten()
        b_flat = b_arr.flatten()
        denom = float(np.linalg.norm(a_flat) * np.linalg.norm(b_flat))
        return float(np.dot(a_flat, b_flat) / denom) if denom > 0 else 0.0


@lru_cache
def get_face_engine() -> FaceEngine:
    """Return singleton FaceEngine instance."""
    return FaceEngine()


class FaceRecognizerStage(PipelineStage):
    """Identifies known faces (GREEN/YELLOW/RED) and enforces allowed schedules."""

    name = "face_recognizer"

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        if not detections:
            return detections, []

        engine = get_face_engine()
        if not engine.is_ready:
            return detections, ["Face models missing; skipped face recognition"]

        settings = get_settings()
        h, w = image.shape[:2]

        with db_session() as db:
            known_faces = db.query(KnownFace).all()
            profiles: List[Dict[str, Any]] = []
            for kf in known_faces:
                vecs = []
                for emb in kf.embeddings:
                    try:
                        vecs.append(json.loads(emb.embedding_json))
                    except (ValueError, TypeError):
                        continue
                if not vecs:
                    continue
                profiles.append(
                    {
                        "id": kf.id,
                        "name": kf.name,
                        "trust_level": kf.trust_level,
                        "always_allowed": kf.always_allowed,
                        "allowed_days_json": kf.allowed_days_json,
                        "allowed_start": kf.allowed_start,
                        "allowed_end": kf.allowed_end,
                        "notify_on_green": kf.notify_on_green,
                        "vectors": vecs,
                    }
                )

        notes: List[str] = []
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            bw = x2 - x1
            bh = y2 - y1

            # Crop upper 65% of person box with slight padding to keep head/face intact
            cx1 = max(0, int(round(x1 - 0.1 * bw)))
            cx2 = min(w, int(round(x2 + 0.1 * bw)))
            cy1 = max(0, int(round(y1 - 0.08 * bh)))
            cy2 = min(h, int(round(y1 + 0.65 * bh)))

            crop = image[cy1:cy2, cx1:cx2]
            feat = engine.extract_best_face_in_crop(crop)

            if feat is None:
                det.metadata["trust_level"] = "RED"
                det.metadata["face_reason"] = "face_not_visible"
                notes.append("Person detected: face_not_visible -> RED")
                continue

            best_profile = None
            best_score = -1.0
            for prof in profiles:
                for vec in prof["vectors"]:
                    score = engine.cosine_similarity(feat, vec)
                    if score > best_score:
                        best_score = score
                        best_profile = prof

            if best_profile is None or best_score < context.face_match_threshold:
                det.metadata["trust_level"] = "RED"
                det.metadata["face_reason"] = "unknown_face"
                det.metadata["similarity"] = round(max(best_score, 0.0), 3)
                notes.append(
                    f"Unknown face (best={max(best_score, 0.0):.2f}) -> RED"
                )
                continue

            in_schedule = is_within_allowed_schedule(
                always_allowed=best_profile["always_allowed"],
                allowed_days_json=best_profile["allowed_days_json"],
                allowed_start=best_profile["allowed_start"],
                allowed_end=best_profile["allowed_end"],
                now_utc=context.timestamp,
                tz_name=settings.timezone,
            )

            det.metadata["face_id"] = best_profile["id"]
            det.metadata["face_name"] = best_profile["name"]
            det.metadata["similarity"] = round(best_score, 3)
            det.metadata["notify_on_green"] = bool(best_profile["notify_on_green"])

            if in_schedule:
                det.metadata["trust_level"] = best_profile["trust_level"]
                det.metadata["face_reason"] = "matched_in_schedule"
                notes.append(
                    f"{best_profile['name']} ({best_profile['trust_level']}, sim={best_score:.2f})"
                )
            else:
                det.metadata["trust_level"] = "RED"
                det.metadata["face_reason"] = "outside_allowed_hours"
                notes.append(
                    f"{best_profile['name']} outside allowed hours -> escalated RED"
                )

        return detections, notes

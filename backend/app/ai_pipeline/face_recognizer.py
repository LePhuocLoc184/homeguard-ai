"""Phase 5: High-Accuracy CPU Face Recognition (YuNet + SFace + Quality + TTA + Margin + Anti-Spoof Lite)."""

import json
import logging
import math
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


def _l2_normalize(vec: np.ndarray) -> np.ndarray:
    arr = vec.astype(np.float32).flatten()
    norm = float(np.linalg.norm(arr))
    return arr / norm if norm > 1e-8 else arr


def is_within_allowed_schedule(
    always_allowed: bool,
    allowed_days_json: str,
    allowed_start: str,
    allowed_end: str,
    now_utc: datetime,
    tz_name: str,
) -> bool:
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
    return current_hhmm >= allowed_start or current_hhmm <= allowed_end


def compute_face_quality(image_bgr: np.ndarray, face_row: np.ndarray) -> Tuple[float, List[str]]:
    """Compute 0-100 face quality score & Vietnamese warnings using YuNet bbox + 5 landmarks."""
    if image_bgr is None or image_bgr.size == 0 or face_row is None or len(face_row) < 14:
        return 0.0, ["Không đọc được vùng khuôn mặt"]

    img_h, img_w = image_bgr.shape[:2]
    fx, fy, fw, fh = [float(v) for v in face_row[:4]]
    x1 = max(0, int(round(fx)))
    y1 = max(0, int(round(fy)))
    x2 = min(img_w, int(round(fx + fw)))
    y2 = min(img_h, int(round(fy + fh)))

    crop = image_bgr[y1:y2, x1:x2]
    if crop.size == 0 or (x2 - x1) < 16 or (y2 - y1) < 16:
        return 10.0, ["Mặt quá nhỏ"]

    # YuNet 5 landmarks: right_eye(4,5), left_eye(6,7), nose(8,9), right_mouth(10,11), left_mouth(12,13)
    rx, ry, lx, ly, nx, _ny = [float(v) for v in face_row[4:10]]
    eye_dx = lx - rx
    eye_dy = ly - ry
    eye_dist = math.hypot(eye_dx, eye_dy)
    roll_deg = abs(math.degrees(math.atan2(eye_dy, max(abs(eye_dx), 1e-4))))
    eye_mid_x = (rx + lx) / 2.0
    yaw_asym = abs(nx - eye_mid_x) / max(eye_dist, 1.0)

    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_lum = float(np.mean(gray))

    warnings: List[str] = []
    # 1. Size score (0..25)
    min_dim = min(fw, fh)
    if min_dim < 52 or eye_dist < 18:
        warnings.append("Mặt quá nhỏ")
        size_score = max(5.0, min(20.0, (min_dim / 52.0) * 20.0))
    else:
        size_score = min(25.0, 18.0 + (min_dim - 52.0) * 0.12)

    # 2. Sharpness score (0..30)
    if lap_var < 45.0:
        warnings.append("Ảnh hơi mờ")
        sharp_score = max(4.0, (lap_var / 45.0) * 18.0)
    else:
        sharp_score = min(30.0, 18.0 + math.log1p(lap_var - 44.0) * 3.2)

    # 3. Lighting score (0..20)
    if mean_lum < 48.0 or mean_lum > 225.0:
        warnings.append("Ngược sáng / thiếu sáng")
        light_score = 8.0
    else:
        dist_ideal = abs(mean_lum - 132.0)
        light_score = max(10.0, 20.0 - (dist_ideal / 95.0) * 10.0)

    # 4. Pose frontal score (0..25)
    if roll_deg > 22.0 or yaw_asym > 0.36:
        warnings.append("Mặt nghiêng quá nhiều")
        pose_score = max(4.0, 16.0 - yaw_asym * 20.0)
    else:
        pose_score = max(12.0, 25.0 - (yaw_asym * 18.0) - (roll_deg * 0.25))

    total = round(max(0.0, min(100.0, size_score + sharp_score + light_score + pose_score)), 1)
    return total, warnings


def check_anti_spoof_heuristic(image_bgr: np.ndarray, face_row: np.ndarray) -> Tuple[bool, str]:
    """Heuristic Anti-Spoofing Lite: detect strong screen glare clipping or monochrome print flatness."""
    if image_bgr is None or image_bgr.size == 0:
        return False, ""
    img_h, img_w = image_bgr.shape[:2]
    fx, fy, fw, fh = [float(v) for v in face_row[:4]]
    x1, y1 = max(0, int(fx)), max(0, int(fy))
    x2, y2 = min(img_w, int(fx + fw)), min(img_h, int(fy + fh))
    crop = image_bgr[y1:y2, x1:x2]
    if crop.size == 0 or crop.shape[0] < 24 or crop.shape[1] < 24:
        return False, ""

    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    _h, s_chan, v_chan = cv2.split(hsv)
    glare_ratio = float(np.count_nonzero((v_chan > 248) & (s_chan < 18))) / float(v_chan.size)
    sat_std = float(np.std(s_chan))
    sat_mean = float(np.mean(s_chan))

    # Screen specular reflection + washed chroma OR near-grayscale printed photo
    if glare_ratio > 0.22 and sat_std < 18.0:
        return True, "screen_glare_artifact"
    if sat_mean < 10.0 and sat_std < 5.5:
        return True, "flat_chroma_print"
    return False, ""


class FaceEngine:
    """Thread-safe OpenCV YuNet + SFace engine with TTA, Quality Score, and Multi-Template Margin."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._lock = threading.Lock()
        self._detector = None
        self._recognizer = None
        self._warned_missing = False

    @property
    def is_ready(self) -> bool:
        return (
            self._settings.yunet_model_path.exists()
            and self._settings.sface_model_path.exists()
        )

    def _ensure_loaded(self) -> bool:
        if not self.is_ready:
            if not self._warned_missing:
                logger.warning(
                    "Face models not found in %s. Run 'python backend/scripts/download_face_models.py'.",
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

    def _extract_tta_embedding_unlocked(
        self, image_bgr: np.ndarray, face_row: np.ndarray
    ) -> np.ndarray:
        """Align face via 5 landmarks and average L2-normalized original + horizontal mirror features."""
        aligned = self._recognizer.alignCrop(image_bgr, face_row)
        feat_orig = _l2_normalize(self._recognizer.feature(aligned))
        aligned_flip = cv2.flip(aligned, 1)
        feat_flip = _l2_normalize(self._recognizer.feature(aligned_flip))
        return _l2_normalize((feat_orig + feat_flip) * 0.5)

    def extract_single_face_with_quality(
        self, image_bgr: np.ndarray
    ) -> Tuple[List[float], float, List[str]]:
        """Extract TTA 128-D SFace embedding + quality score/warnings from single-person photo."""
        if image_bgr is None or image_bgr.size == 0:
            raise ValueError("Ảnh không hợp lệ hoặc bị hỏng.")

        with self._lock:
            if not self._ensure_loaded():
                raise RuntimeError(
                    "Chưa có model YuNet/SFace trong backend/models/. "
                    "Hãy chạy python backend/scripts/download_face_models.py trước."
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
                    f"Phát hiện {len(faces)} khuôn mặt trong ảnh. Vui lòng chỉ chọn ảnh có đúng 1 người."
                )

            face_row = faces[0]
            quality, warnings = compute_face_quality(image_bgr, face_row)
            emb = self._extract_tta_embedding_unlocked(image_bgr, face_row)
            return [float(v) for v in emb], quality, warnings

    def extract_single_face_embedding(self, image_bgr: np.ndarray) -> List[float]:
        emb, _q, _w = self.extract_single_face_with_quality(image_bgr)
        return emb

    def extract_best_face_in_crop(
        self, crop_bgr: np.ndarray
    ) -> Optional[Tuple[np.ndarray, float, List[str], bool]]:
        """Detect highest-quality face in person crop; return (tta_vec, quality, warnings, spoof_flag)."""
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

            scored = []
            for f in faces:
                q_score, q_warns = compute_face_quality(crop_bgr, f)
                det_conf = float(f[14])
                scored.append((q_score * 0.7 + det_conf * 30.0, f, q_score, q_warns))

            scored.sort(key=lambda x: x[0], reverse=True)
            _, best_face, best_q, best_warns = scored[0]
            is_spoof, _ = check_anti_spoof_heuristic(crop_bgr, best_face)
            tta_vec = self._extract_tta_embedding_unlocked(crop_bgr, best_face)
            return tta_vec, best_q, best_warns, is_spoof

    @staticmethod
    def score_against_profile(feat_vec: np.ndarray, stored_vectors: List[List[float]]) -> float:
        """Multi-Template Top-K (K=3) + Centroid similarity score."""
        if not stored_vectors:
            return -1.0
        q = _l2_normalize(feat_vec)
        norm_templates = [_l2_normalize(np.array(v, dtype=np.float32)) for v in stored_vectors]
        sims = sorted((float(np.dot(q, t)) for t in norm_templates), reverse=True)

        k = min(3, len(sims))
        topk_mean = sum(sims[:k]) / float(k)
        centroid = _l2_normalize(np.mean(np.stack(norm_templates, axis=0), axis=0))
        centroid_sim = float(np.dot(q, centroid))
        return 0.7 * topk_mean + 0.3 * centroid_sim

    def compare_two_images(
        self,
        img_a: np.ndarray,
        img_b: np.ndarray,
        threshold: float = 0.363,
    ) -> Dict[str, Any]:
        """Compare 2 face photos directly for Visual Threshold Lab."""
        vec_a, q_a, warn_a = self.extract_single_face_with_quality(img_a)
        vec_b, q_b, warn_b = self.extract_single_face_with_quality(img_b)
        sim = float(np.dot(_l2_normalize(np.array(vec_a)), _l2_normalize(np.array(vec_b))))
        matched = sim >= threshold
        verdict = "GREEN" if matched and min(q_a, q_b) >= 45 else ("YELLOW" if matched else "RED")
        return {
            "similarity": round(sim, 4),
            "threshold": threshold,
            "matched": matched,
            "verdict": verdict,
            "face_a": {"quality_score": q_a, "warnings": warn_a},
            "face_b": {"quality_score": q_b, "warnings": warn_b},
        }


@lru_cache
def get_face_engine() -> FaceEngine:
    return FaceEngine()


class FaceRecognizerStage(PipelineStage):
    """Identifies known faces (GREEN/YELLOW/RED) with TTA, Margin, Anti-Spoof Lite, and Schedule."""

    name = "face_recognizer"

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        person_dets = [d for d in detections if d.label == "person"]
        if not person_dets:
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
        for det in person_dets:
            x1, y1, x2, y2 = det.bbox
            bw = x2 - x1
            bh = y2 - y1

            cx1 = max(0, int(round(x1 - 0.12 * bw)))
            cx2 = min(w, int(round(x2 + 0.12 * bw)))
            cy1 = max(0, int(round(y1 - 0.10 * bh)))
            cy2 = min(h, int(round(y1 + 0.68 * bh)))

            crop = image[cy1:cy2, cx1:cx2]
            extracted = engine.extract_best_face_in_crop(crop)

            if extracted is None:
                det.metadata["trust_level"] = "RED"
                det.metadata["face_reason"] = "face_not_visible"
                notes.append("Person detected: face_not_visible -> RED")
                continue

            feat, q_score, q_warns, is_spoof = extracted
            det.metadata["face_quality"] = q_score
            if q_warns:
                det.metadata["face_warnings"] = q_warns

            if context.anti_spoof_enabled and is_spoof:
                det.metadata["trust_level"] = "RED" if context.house_mode == "away" else "YELLOW"
                det.metadata["face_reason"] = "possible_spoof"
                det.metadata["possible_spoof"] = True
                notes.append("Anti-spoof heuristic triggered -> possible_spoof")
                continue

            ranked = sorted(
                (
                    (engine.score_against_profile(feat, prof["vectors"]), prof)
                    for prof in profiles
                ),
                key=lambda item: item[0],
                reverse=True,
            )

            best_score = ranked[0][0] if ranked else -1.0
            best_profile = ranked[0][1] if ranked else None
            second_score = ranked[1][0] if len(ranked) >= 2 else -1.0

            if best_profile is None or best_score < context.face_match_threshold:
                det.metadata["trust_level"] = "RED"
                det.metadata["face_reason"] = "unknown_face"
                det.metadata["similarity"] = round(max(best_score, 0.0), 3)
                notes.append(f"Unknown face (best={max(best_score, 0.0):.2f}) -> RED")
                continue

            # Ambiguity margin check when >= 2 enrolled members exist
            if len(ranked) >= 2 and second_score >= (context.face_match_threshold * 0.85):
                margin = best_score - second_score
                if margin < context.face_ambiguity_margin:
                    det.metadata["trust_level"] = "RED" if context.house_mode == "away" else "YELLOW"
                    det.metadata["face_reason"] = "ambiguous_face"
                    det.metadata["similarity"] = round(best_score, 3)
                    notes.append(
                        f"Ambiguous face match ({best_profile['name']} margin={margin:.3f} < {context.face_ambiguity_margin})"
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
                    f"{best_profile['name']} ({best_profile['trust_level']}, sim={best_score:.2f}, q={q_score:.0f})"
                )
            else:
                det.metadata["trust_level"] = "RED"
                det.metadata["face_reason"] = "outside_allowed_hours"
                notes.append(f"{best_profile['name']} outside allowed hours -> escalated RED")

        return detections, notes

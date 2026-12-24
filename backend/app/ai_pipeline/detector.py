"""Phase 5: Multi-class CPU/ONNX YOLO detector (yolo11n / yolo11s) with 2-Pass Zoom Re-check."""

import logging
import os
import threading
from pathlib import Path
from typing import Dict, List, Optional

import cv2
import numpy as np

from app.ai_pipeline.interfaces import DetectionBox
from app.config import get_settings

logger = logging.getLogger(__name__)

# COCO class IDs supported by HomeGuard AI Pro Edition
COCO_CLASSES: Dict[str, int] = {
    "person": 0,
    "bicycle": 1,
    "car": 2,
    "motorcycle": 3,
    "truck": 7,
    "cat": 15,
    "dog": 16,
    "backpack": 24,
    "handbag": 26,
    "suitcase": 28,
}
ID_TO_LABEL: Dict[int, str] = {v: k for k, v in COCO_CLASSES.items()}

TRUST_COLORS = {
    "GREEN": (46, 204, 113),
    "YELLOW": (0, 196, 255),
    "RED": (0, 69, 255),
}

OBJECT_COLORS = {
    "car": (235, 160, 52),
    "motorcycle": (235, 160, 52),
    "bicycle": (235, 160, 52),
    "truck": (235, 160, 52),
    "backpack": (245, 130, 190),
    "handbag": (245, 130, 190),
    "suitcase": (245, 130, 190),
    "cat": (150, 180, 150),
    "dog": (150, 180, 150),
}


class YoloObjectDetector:
    """Lazy-loaded YOLO11n/YOLO11s ONNX detector with 2-pass person verification."""

    PERSON_CLASS_ID = 0

    def __init__(self) -> None:
        self._settings = get_settings()
        self._models: Dict[str, object] = {}
        self._loaded_variant: str = "yolo11n"
        self._init_lock = threading.Lock()
        self._infer_lock = threading.Lock()

    @property
    def active_model_name(self) -> str:
        return self._loaded_variant

    def _resolve_model_candidate(self, variant: str) -> Path:
        """Find ONNX or PT weights for requested variant, falling back safely to yolo11n."""
        variant = variant if variant in {"yolo11n", "yolo11s"} else "yolo11n"
        candidates = [
            self._settings.models_dir / f"{variant}.onnx",
            Path(f"{variant}.onnx"),
            self._settings.models_dir / f"{variant}.pt",
            Path(f"{variant}.pt"),
        ]
        for c in candidates:
            if c.is_file():
                return c

        if variant != "yolo11n":
            logger.warning(
                "Requested %s not found; run 'python backend/scripts/download_yolo_model.py --variant %s'. "
                "Falling back safely to yolo11n.",
                variant,
                variant,
            )
            for fb in (
                self._settings.models_dir / "yolo11n.onnx",
                Path("yolo11n.onnx"),
                Path(self._settings.yolo_model_path).with_suffix(".onnx"),
                Path(self._settings.yolo_model_path),
            ):
                if fb.is_file():
                    return fb

        return Path(self._settings.yolo_model_path)

    def _load_model(self, variant: Optional[str] = None):
        req_variant = (variant or self._settings.yolo_model_variant or "yolo11n").strip().lower()
        target_path = self._resolve_model_candidate(req_variant)
        cache_key = str(target_path)

        if cache_key in self._models:
            return self._models[cache_key]

        with self._init_lock:
            if cache_key in self._models:
                return self._models[cache_key]

            # Tune CPU thread counts for low-RAM 1-2 vCPU VPS before ONNX/YOLO init
            os.environ.setdefault("OMP_NUM_THREADS", str(max(1, self._settings.onnx_intra_threads)))
            os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
            try:
                import onnxruntime as ort

                ort.set_default_logger_severity(3)
            except Exception as exc:
                logger.debug("ONNXRuntime pre-config note: %s", exc)

            from ultralytics import YOLO

            if target_path.suffix.lower() == ".onnx":
                logger.info("Loading ONNX YOLO model from %s", target_path)
                model = YOLO(str(target_path), task="detect")
                self._models[cache_key] = model
                self._loaded_variant = target_path.stem
                return model

            onnx_path = target_path.with_suffix(".onnx")
            if self._settings.yolo_use_onnx:
                if onnx_path.is_file():
                    model = YOLO(str(onnx_path), task="detect")
                    self._models[str(onnx_path)] = model
                    self._models[cache_key] = model
                    self._loaded_variant = onnx_path.stem
                    return model

                logger.info("Exporting %s to ONNX for low-RAM CPU inference...", target_path)
                base_model = YOLO(str(target_path))
                try:
                    exported = base_model.export(
                        format="onnx",
                        imgsz=self._settings.yolo_imgsz,
                        simplify=True,
                    )
                    exp_path = Path(exported)
                    model = YOLO(str(exp_path), task="detect")
                    self._models[cache_key] = model
                    self._loaded_variant = exp_path.stem
                    return model
                except Exception as exc:
                    logger.warning("ONNX export failed (%s); using PyTorch weights.", exc)
                    self._models[cache_key] = base_model
                    self._loaded_variant = target_path.stem
                    return base_model

            model = YOLO(str(target_path))
            self._models[cache_key] = model
            self._loaded_variant = target_path.stem
            return model

    def _verify_borderline_person(
        self, model, image: np.ndarray, bbox: List[float], target_conf: float
    ) -> Optional[float]:
        """2-Pass Zoom Re-check: crop padded region around borderline person and verify."""
        h, w = image.shape[:2]
        x1, y1, x2, y2 = bbox
        bw = max(1.0, x2 - x1)
        bh = max(1.0, y2 - y1)
        cx = (x1 + x2) / 2.0
        cy = (y1 + y2) / 2.0

        pad_w = max(bw * 1.8, 224.0)
        pad_h = max(bh * 1.8, 224.0)
        rx1 = max(0, int(round(cx - pad_w / 2.0)))
        ry1 = max(0, int(round(cy - pad_h / 2.0)))
        rx2 = min(w, int(round(cx + pad_w / 2.0)))
        ry2 = min(h, int(round(cy + pad_h / 2.0)))

        crop = image[ry1:ry2, rx1:rx2]
        if crop.size == 0 or crop.shape[0] < 32 or crop.shape[1] < 32:
            return None

        verify_floor = max(0.30, target_conf * 0.90)
        res = model.predict(
            source=crop,
            conf=verify_floor,
            classes=[self.PERSON_CLASS_ID],
            imgsz=self._settings.yolo_imgsz,
            device="cpu",
            verbose=False,
        )
        if not res or res[0].boxes is None or len(res[0].boxes) == 0:
            return None

        best_conf = max(float(b.conf[0].item()) for b in res[0].boxes)
        return best_conf if best_conf >= verify_floor else None

    def detect_objects(
        self,
        image: np.ndarray,
        confidence_threshold: float,
        tracked_classes: Optional[List[str]] = None,
        variant: Optional[str] = None,
    ) -> List[DetectionBox]:
        """Run multi-class detection + 2-Pass Zoom Re-check on borderline persons."""
        model = self._load_model(variant=variant)

        wanted_names = tracked_classes or ["person"]
        class_ids = sorted(
            {COCO_CLASSES[name] for name in wanted_names if name in COCO_CLASSES}
        )
        if self.PERSON_CLASS_ID not in class_ids:
            class_ids.insert(0, self.PERSON_CLASS_ID)

        twopass_on = self._settings.yolo_twopass_enabled
        low_conf = (
            min(confidence_threshold, self._settings.yolo_twopass_low_conf)
            if twopass_on
            else confidence_threshold
        )

        with self._infer_lock:
            results = model.predict(
                source=image,
                conf=low_conf,
                classes=class_ids,
                imgsz=self._settings.yolo_imgsz,
                device="cpu",
                verbose=False,
            )

            detections: List[DetectionBox] = []
            if not results or results[0].boxes is None:
                return detections

            borderline_checked = 0
            for box in results[0].boxes:
                cls_id = int(box.cls[0].item())
                label = ID_TO_LABEL.get(cls_id, "object")
                conf = float(box.conf[0].item())
                xyxy = [float(v) for v in box.xyxy[0].tolist()]

                if label == "person":
                    if conf >= confidence_threshold:
                        detections.append(
                            DetectionBox(label="person", confidence=conf, bbox=xyxy)
                        )
                    elif twopass_on and borderline_checked < 3:
                        borderline_checked += 1
                        verified_conf = self._verify_borderline_person(
                            model, image, xyxy, confidence_threshold
                        )
                        if verified_conf is not None:
                            detections.append(
                                DetectionBox(
                                    label="person",
                                    confidence=verified_conf,
                                    bbox=xyxy,
                                    metadata={"twopass_verified": True},
                                )
                            )
                else:
                    if conf >= confidence_threshold:
                        detections.append(
                            DetectionBox(label=label, confidence=conf, bbox=xyxy)
                        )

        return detections

    def detect_persons(
        self, image: np.ndarray, confidence_threshold: float
    ) -> List[DetectionBox]:
        """Backwards-compatible person-only helper."""
        return [
            d
            for d in self.detect_objects(
                image, confidence_threshold, tracked_classes=["person"]
            )
            if d.label == "person"
        ]

    @staticmethod
    def draw_detections(
        image: np.ndarray, detections: List[DetectionBox]
    ) -> np.ndarray:
        """Draw bounding boxes and labels with distinct colors for trust levels & objects."""
        annotated = image.copy()
        for det in detections:
            x1, y1, x2, y2 = [int(round(v)) for v in det.bbox]
            if det.label == "person":
                trust = det.metadata.get("trust_level")
                color = TRUST_COLORS.get(trust, (0, 69, 255))
                face_name = det.metadata.get("face_name")
                if face_name:
                    label_text = f"{face_name} ({trust}) {det.confidence:.2f}"
                elif trust:
                    label_text = f"person [{trust}] {det.confidence:.2f}"
                else:
                    label_text = f"person {det.confidence:.2f}"
            else:
                color = OBJECT_COLORS.get(det.label, (200, 180, 50))
                label_text = f"{det.label} {det.confidence:.2f}"

            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            (tw, th), _ = cv2.getTextSize(
                label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.52, 2
            )
            text_y = max(y1 - 6, th + 6)
            cv2.rectangle(
                annotated,
                (x1, text_y - th - 6),
                (x1 + tw + 8, text_y + 4),
                color,
                -1,
            )
            cv2.putText(
                annotated,
                label_text,
                (x1 + 4, text_y - 2),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.52,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
        return annotated

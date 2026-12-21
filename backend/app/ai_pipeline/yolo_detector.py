"""Lightweight CPU/ONNX YOLO person detector."""

import logging
import threading
from pathlib import Path
from typing import List

import cv2
import numpy as np

from app.ai_pipeline.interfaces import DetectionBox
from app.config import get_settings

logger = logging.getLogger(__name__)

TRUST_COLORS = {
    "GREEN": (46, 204, 113),
    "YELLOW": (0, 196, 255),
    "RED": (0, 69, 255),
}


class YoloPersonDetector:
    """Lazy-loaded YOLO11n/YOLOv8n detector optimized for low-RAM CPU VPS."""

    PERSON_CLASS_ID = 0

    def __init__(self) -> None:
        self._settings = get_settings()
        self._model = None
        self._init_lock = threading.Lock()
        self._infer_lock = threading.Lock()

    def _load_model(self):
        """Load ONNX model if enabled/available, otherwise load PyTorch weights."""
        if self._model is not None:
            return self._model

        with self._init_lock:
            if self._model is not None:
                return self._model

            from ultralytics import YOLO

            pt_path = Path(self._settings.yolo_model_path)
            onnx_path = pt_path.with_suffix(".onnx")

            if self._settings.yolo_use_onnx:
                if onnx_path.exists():
                    logger.info("Loading ONNX model from %s", onnx_path)
                    self._model = YOLO(str(onnx_path), task="detect")
                    return self._model

                logger.info(
                    "ONNX model not found at %s; loading %s and exporting to ONNX...",
                    onnx_path,
                    pt_path,
                )
                base_model = YOLO(str(pt_path))
                try:
                    exported = base_model.export(
                        format="onnx",
                        imgsz=self._settings.yolo_imgsz,
                        simplify=True,
                    )
                    exported_path = Path(exported)
                    logger.info("Exported ONNX model to %s", exported_path)
                    self._model = YOLO(str(exported_path), task="detect")
                    return self._model
                except Exception as exc:
                    logger.warning(
                        "ONNX export failed (%s); falling back to PyTorch weights %s",
                        exc,
                        pt_path,
                    )
                    self._model = base_model
                    return self._model

            logger.info("Loading PyTorch YOLO model from %s", pt_path)
            self._model = YOLO(str(pt_path))
            return self._model

    def detect_persons(
        self, image: np.ndarray, confidence_threshold: float
    ) -> List[DetectionBox]:
        """Run person-only detection on an OpenCV BGR image."""
        model = self._load_model()

        # Serialize inference to keep peak RAM bounded on 1-2GB VPS instances.
        with self._infer_lock:
            results = model.predict(
                source=image,
                conf=confidence_threshold,
                classes=[self.PERSON_CLASS_ID],
                imgsz=self._settings.yolo_imgsz,
                device="cpu",
                verbose=False,
            )

        detections: List[DetectionBox] = []
        if not results:
            return detections

        boxes = results[0].boxes
        if boxes is None:
            return detections

        for box in boxes:
            xyxy = box.xyxy[0].tolist()
            conf = float(box.conf[0].item())
            detections.append(
                DetectionBox(
                    label="person",
                    confidence=conf,
                    bbox=[float(v) for v in xyxy],
                )
            )
        return detections

    @staticmethod
    def draw_detections(
        image: np.ndarray, detections: List[DetectionBox]
    ) -> np.ndarray:
        """Return a copy of the image with bounding boxes and face/trust labels drawn."""
        annotated = image.copy()
        for det in detections:
            x1, y1, x2, y2 = [int(round(v)) for v in det.bbox]
            trust = det.metadata.get("trust_level")
            color = TRUST_COLORS.get(trust, (0, 69, 255))
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)

            face_name = det.metadata.get("face_name")
            if face_name:
                label_text = f"{face_name} ({trust}) {det.confidence:.2f}"
            elif trust:
                label_text = f"{det.label} [{trust}] {det.confidence:.2f}"
            else:
                label_text = f"{det.label} {det.confidence:.2f}"

            (tw, th), _ = cv2.getTextSize(
                label_text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2
            )
            text_y = max(y1 - 8, th + 6)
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
                0.55,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
        return annotated

"""Phase 5/6: Multi-class CPU ONNXRuntime YOLO detector (yolo11n / yolo11s) with 2-Pass Zoom Re-check.

Runtime uses `onnxruntime.InferenceSession` + OpenCV + NumPy directly so production
containers do not require PyTorch or Ultralytics (low RAM & small image footprint).
"""

import logging
import os
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import onnxruntime as ort

from app.ai_pipeline.interfaces import DetectionBox
from app.config import PROJECT_ROOT, get_settings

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


class _OrtYoloSession:
    """Lightweight YOLO11/YOLOv8 ONNXRuntime inference wrapper (zero PyTorch dependency)."""

    def __init__(
        self,
        onnx_path: Path,
        default_imgsz: int = 640,
        intra_threads: int = 2,
        inter_threads: int = 1,
    ) -> None:
        ort.set_default_logger_severity(3)
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = max(1, int(intra_threads))
        opts.inter_op_num_threads = max(1, int(inter_threads))
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        self.session = ort.InferenceSession(
            str(onnx_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        input_meta = self.session.get_inputs()[0]
        self.input_name = input_meta.name
        shape = input_meta.shape
        if (
            len(shape) == 4
            and isinstance(shape[2], int)
            and shape[2] > 0
            and isinstance(shape[3], int)
            and shape[3] > 0
        ):
            self.in_h = int(shape[2])
            self.in_w = int(shape[3])
        else:
            self.in_h = int(default_imgsz)
            self.in_w = int(default_imgsz)

    def _preprocess(self, image: np.ndarray) -> Tuple[np.ndarray, float, int, int, int, int]:
        h0, w0 = image.shape[:2]
        r = min(self.in_h / float(h0), self.in_w / float(w0))
        new_w = max(1, int(round(w0 * r)))
        new_h = max(1, int(round(h0 * r)))

        resized = (
            cv2.resize(image, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
            if (new_w != w0 or new_h != h0)
            else image
        )
        dw = (self.in_w - new_w) / 2.0
        dh = (self.in_h - new_h) / 2.0
        top = int(round(dh - 0.1))
        bottom = int(round(dh + 0.1))
        left = int(round(dw - 0.1))
        right = int(round(dw + 0.1))

        padded = cv2.copyMakeBorder(
            resized,
            top,
            bottom,
            left,
            right,
            cv2.BORDER_CONSTANT,
            value=(114, 114, 114),
        )
        rgb = padded[:, :, ::-1].astype(np.float32) * (1.0 / 255.0)
        blob = np.ascontiguousarray(np.transpose(rgb, (2, 0, 1))[None, ...])
        return blob, r, left, top, w0, h0

    def predict(
        self,
        image: np.ndarray,
        conf: float,
        class_ids: List[int],
        iou_threshold: float = 0.45,
    ) -> List[Tuple[int, float, List[float]]]:
        if image is None or image.size == 0:
            return []

        blob, scale, pad_left, pad_top, orig_w, orig_h = self._preprocess(image)
        raw = self.session.run(None, {self.input_name: blob})[0]
        preds = np.squeeze(raw, axis=0)
        if preds.ndim != 2 or preds.shape[0] == 0:
            return []

        allowed_set = set(class_ids)

        # Handle end2end NMS-exported ONNX (N, 6): [x1, y1, x2, y2, score, cls_id]
        if preds.shape[1] == 6:
            results: List[Tuple[int, float, List[float]]] = []
            for row in preds:
                score = float(row[4])
                cid = int(row[5])
                if score < conf or cid not in allowed_set:
                    continue
                x1 = float(np.clip((row[0] - pad_left) / scale, 0.0, orig_w))
                y1 = float(np.clip((row[1] - pad_top) / scale, 0.0, orig_h))
                x2 = float(np.clip((row[2] - pad_left) / scale, 0.0, orig_w))
                y2 = float(np.clip((row[3] - pad_top) / scale, 0.0, orig_h))
                if x2 > x1 and y2 > y1:
                    results.append((cid, score, [x1, y1, x2, y2]))
            results.sort(key=lambda item: item[1], reverse=True)
            return results

        # Standard YOLO11/YOLOv8 detect output: (4 + num_classes, num_anchors) -> transpose to (N, 4 + C)
        if preds.shape[0] < preds.shape[1]:
            preds = preds.T

        class_scores = preds[:, 4:]
        best_cls = np.argmax(class_scores, axis=1)
        best_conf = class_scores[np.arange(class_scores.shape[0]), best_cls]

        mask = (best_conf >= conf) & np.isin(best_cls, list(allowed_set))
        if not np.any(mask):
            return []

        kept_boxes = preds[mask, :4]
        kept_confs = best_conf[mask]
        kept_cls = best_cls[mask]

        cx = kept_boxes[:, 0]
        cy = kept_boxes[:, 1]
        bw = kept_boxes[:, 2]
        bh = kept_boxes[:, 3]

        x1 = np.clip(((cx - bw * 0.5) - pad_left) / scale, 0.0, float(orig_w))
        y1 = np.clip(((cy - bh * 0.5) - pad_top) / scale, 0.0, float(orig_h))
        x2 = np.clip(((cx + bw * 0.5) - pad_left) / scale, 0.0, float(orig_w))
        y2 = np.clip(((cy + bh * 0.5) - pad_top) / scale, 0.0, float(orig_h))

        # Per-class coordinate offset for standard multi-class NMS via OpenCV
        nms_boxes = [
            [
                float(x1[i] + float(kept_cls[i]) * 7680.0),
                float(y1[i] + float(kept_cls[i]) * 7680.0),
                float(max(1.0, x2[i] - x1[i])),
                float(max(1.0, y2[i] - y1[i])),
            ]
            for i in range(len(kept_confs))
        ]
        scores_list = [float(s) for s in kept_confs]
        indices = cv2.dnn.NMSBoxes(nms_boxes, scores_list, float(conf), float(iou_threshold))
        if len(indices) == 0:
            return []

        flat_idx = np.asarray(indices, dtype=np.int64).reshape(-1).tolist()
        results = []
        for idx in flat_idx:
            bx1, by1, bx2, by2 = float(x1[idx]), float(y1[idx]), float(x2[idx]), float(y2[idx])
            if bx2 > bx1 and by2 > by1:
                results.append((int(kept_cls[idx]), float(kept_confs[idx]), [bx1, by1, bx2, by2]))
        results.sort(key=lambda item: item[1], reverse=True)
        return results


class YoloObjectDetector:
    """Lazy-loaded YOLO11n/YOLO11s ONNX detector with 2-pass person verification."""

    PERSON_CLASS_ID = 0

    def __init__(self) -> None:
        self._settings = get_settings()
        self._models: Dict[str, Any] = {}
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
            PROJECT_ROOT / f"{variant}.onnx",
            Path(f"{variant}.onnx"),
            self._settings.models_dir / f"{variant}.pt",
            PROJECT_ROOT / f"{variant}.pt",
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
                PROJECT_ROOT / "yolo11n.onnx",
                Path("yolo11n.onnx"),
                Path(self._settings.yolo_model_path).with_suffix(".onnx"),
                PROJECT_ROOT / self._settings.yolo_model_path,
                Path(self._settings.yolo_model_path),
            ):
                if fb.is_file():
                    return fb

        root_pt = PROJECT_ROOT / self._settings.yolo_model_path
        return root_pt if root_pt.is_file() else Path(self._settings.yolo_model_path)

    def _load_model(self, variant: Optional[str] = None) -> _OrtYoloSession:
        req_variant = (variant or self._settings.yolo_model_variant or "yolo11n").strip().lower()
        target_path = self._resolve_model_candidate(req_variant)
        cache_key = str(target_path)

        if cache_key in self._models:
            return self._models[cache_key]

        with self._init_lock:
            if cache_key in self._models:
                return self._models[cache_key]

            # Tune CPU thread counts for low-RAM 1-2 vCPU VPS before ONNX init
            os.environ.setdefault("OMP_NUM_THREADS", str(max(1, self._settings.onnx_intra_threads)))
            os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

            onnx_path = target_path if target_path.suffix.lower() == ".onnx" else target_path.with_suffix(".onnx")
            if onnx_path.is_file():
                logger.info("Loading ONNX YOLO model via ONNXRuntime from %s", onnx_path)
                session = _OrtYoloSession(
                    onnx_path=onnx_path,
                    default_imgsz=self._settings.yolo_imgsz,
                    intra_threads=self._settings.onnx_intra_threads,
                    inter_threads=self._settings.onnx_inter_threads,
                )
                self._models[str(onnx_path)] = session
                self._models[cache_key] = session
                self._loaded_variant = onnx_path.stem
                return session

            raise FileNotFoundError(
                f"ONNX model not found for variant '{req_variant}' (checked {onnx_path}). "
                "Export it on PC with requirements-export.txt: "
                f"python backend/scripts/download_yolo_model.py --variant {req_variant}"
            )

    def _verify_borderline_person(
        self, model: _OrtYoloSession, image: np.ndarray, bbox: List[float], target_conf: float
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
        preds = model.predict(
            crop,
            conf=verify_floor,
            class_ids=[self.PERSON_CLASS_ID],
        )
        if not preds:
            return None

        best_conf = max(score for _, score, _ in preds)
        return best_conf if best_conf >= verify_floor else None

    def _class_confidence_threshold(self, label: str, camera_conf: float) -> float:
        """Per-class confidence threshold combining camera slider with class-specific floors."""
        if label == "person":
            return max(0.15, float(camera_conf))
        if label in {"car", "motorcycle", "bicycle", "truck"}:
            return max(0.20, min(0.85, max(float(self._settings.yolo_conf_vehicle), float(camera_conf) * 0.92)))
        if label in {"cat", "dog"}:
            return max(0.25, min(0.90, max(float(self._settings.yolo_conf_pet), float(camera_conf))))
        if label in {"backpack", "handbag", "suitcase"}:
            return max(0.20, min(0.85, max(float(self._settings.yolo_conf_package), float(camera_conf) * 0.88)))
        return max(0.20, float(camera_conf))

    def _is_valid_box_geometry(self, label: str, xyxy: List[float], img_w: int, img_h: int) -> bool:
        """Filter out tiny noise speckles and distorted sliver artifacts along frame borders."""
        if img_w <= 0 or img_h <= 0 or len(xyxy) < 4:
            return False
        x1, y1, x2, y2 = xyxy[:4]
        bw = max(0.0, x2 - x1)
        bh = max(0.0, y2 - y1)
        if bw < 8.0 or bh < 8.0:
            return False
        frame_area = float(img_w * img_h)
        area_ratio = (bw * bh) / max(frame_area, 1.0)
        min_area = float(self._settings.yolo_min_area_ratio)
        if label in {"backpack", "handbag", "suitcase", "cat", "dog"}:
            min_area *= 0.65
        if area_ratio < min_area:
            return False

        aspect = bh / max(bw, 1.0)
        touches_edge = (
            x1 <= img_w * 0.015
            or x2 >= img_w * 0.985
            or y1 <= img_h * 0.015
            or y2 >= img_h * 0.985
        )
        if touches_edge and (aspect > 6.5 or aspect < 0.15):
            return False
        return True

    def detect_objects(
        self,
        image: np.ndarray,
        confidence_threshold: float,
        tracked_classes: Optional[List[str]] = None,
        variant: Optional[str] = None,
    ) -> List[DetectionBox]:
        """Run multi-class ONNX detection with per-class thresholds, geometry filters & 2-Pass Zoom."""
        model = self._load_model(variant=variant)

        wanted_names = tracked_classes or ["person"]
        class_ids = sorted(
            {COCO_CLASSES[name] for name in wanted_names if name in COCO_CLASSES}
        )
        if self.PERSON_CLASS_ID not in class_ids:
            class_ids.insert(0, self.PERSON_CLASS_ID)

        twopass_on = self._settings.yolo_twopass_enabled
        min_class_thresh = min(
            self._class_confidence_threshold(ID_TO_LABEL.get(cid, "person"), confidence_threshold)
            for cid in class_ids
        )
        low_conf = (
            min(min_class_thresh, self._settings.yolo_twopass_low_conf)
            if twopass_on
            else min_class_thresh
        )

        img_h, img_w = image.shape[:2]
        with self._infer_lock:
            raw_preds = model.predict(
                image,
                conf=low_conf,
                class_ids=class_ids,
            )

            detections: List[DetectionBox] = []
            if not raw_preds:
                return detections

            borderline_checked = 0
            for cls_id, conf, xyxy in raw_preds:
                label = ID_TO_LABEL.get(cls_id, "object")
                if not self._is_valid_box_geometry(label, xyxy, img_w, img_h):
                    continue
                cls_thresh = self._class_confidence_threshold(label, confidence_threshold)
                if label == "person":
                    if conf >= cls_thresh:
                        detections.append(
                            DetectionBox(label="person", confidence=conf, bbox=xyxy)
                        )
                    elif twopass_on and borderline_checked < 3:
                        borderline_checked += 1
                        verified_conf = self._verify_borderline_person(
                            model, image, xyxy, cls_thresh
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
                    if conf >= cls_thresh:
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

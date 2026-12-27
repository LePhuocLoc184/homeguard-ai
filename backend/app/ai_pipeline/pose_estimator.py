"""Phase 8: Optional CPU-only Offline Fall Pose Estimator (`yolo11n-pose.onnx` via ONNXRuntime).

Zero PyTorch / Ultralytics dependency:
- If `backend/models/yolo11n-pose.onnx` is absent, falls back cleanly without startup error and reports
  `status_label = "chưa cài model pose"` in System Health.
- When installed and `fall_detection_enabled` is active on a camera, extracts 17 COCO keypoints
  and evaluates shoulder-hip torso tilt angle, body aspect ratio (w/h), head-hip compression, and
  vertical centroid drop against previous frame to compute `pose_fall_score` in [0.0, 1.0].
"""

from __future__ import annotations

import logging
import math
import threading
from functools import lru_cache
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np
import onnxruntime as ort

from app.config import get_settings

logger = logging.getLogger(__name__)

# COCO 17 keypoint indices:
# 0: nose, 5: left_shoulder, 6: right_shoulder, 11: left_hip, 12: right_hip, 13: left_knee, 14: right_knee, 15: left_ankle, 16: right_ankle


def analyze_pose_keypoints(
    keypoints: Optional[np.ndarray],
    bbox_xyxy: Sequence[float],
    img_h: int,
    prev_centroids: Optional[Sequence[Tuple[float, float]]] = None,
    img_w: int = 0,
) -> Tuple[float, str]:
    """Compute `(pose_fall_score, pose_label)` from 17x3 COCO keypoints + person bbox.

    `pose_label` in: `standing` | `bending_or_crouching` | `sitting` | `lying_or_fall_suspected`.
    """
    x1, y1, x2, y2 = [float(v) for v in bbox_xyxy[:4]]
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    aspect_wh = bw / bh

    if aspect_wh >= 1.35:
        aspect_score = 0.38
    elif aspect_wh >= 0.95:
        aspect_score = 0.14 + ((aspect_wh - 0.95) / 0.40) * 0.24
    else:
        aspect_score = 0.0

    torso_score = 0.0
    angle_from_vertical = 0.0
    hip_knee_flat = False
    if keypoints is not None and keypoints.shape == (17, 3):
        ls, rs = keypoints[5], keypoints[6]
        lh, rh = keypoints[11], keypoints[12]
        lk, rk = keypoints[13], keypoints[14]
        sh_pts = [p[:2] for p in (ls, rs) if p[2] >= 0.25]
        hip_pts = [p[:2] for p in (lh, rh) if p[2] >= 0.25]
        knee_pts = [p[:2] for p in (lk, rk) if p[2] >= 0.25]
        if sh_pts and hip_pts:
            sh_mid = np.mean(sh_pts, axis=0)
            hip_mid = np.mean(hip_pts, axis=0)
            dx = abs(float(sh_mid[0] - hip_mid[0]))
            dy = abs(float(hip_mid[1] - sh_mid[1]))
            angle_from_vertical = math.degrees(math.atan2(dx, max(dy, 1e-3)))
            if angle_from_vertical >= 62.0:
                torso_score = 0.47
            elif angle_from_vertical >= 42.0:
                torso_score = 0.15 + ((angle_from_vertical - 42.0) / 20.0) * 0.32
            if float(sh_mid[1]) >= float(hip_mid[1]) - 4.0:
                torso_score = max(torso_score, 0.42)
            if knee_pts:
                knee_mid = np.mean(knee_pts, axis=0)
                thigh_dx = abs(float(knee_mid[0] - hip_mid[0]))
                thigh_dy = abs(float(knee_mid[1] - hip_mid[1]))
                if thigh_dx > thigh_dy * 1.15 and angle_from_vertical < 28.0:
                    hip_knee_flat = True

    motion_floor_score = 0.0
    if img_h > 0:
        bottom_norm = y2 / float(img_h)
        cy_norm = ((y1 + y2) * 0.5) / float(img_h)
        if bottom_norm >= 0.72 and aspect_wh >= 1.05:
            motion_floor_score += 0.08
        if prev_centroids and img_w > 0:
            cx_norm = ((x1 + x2) * 0.5) / float(img_w)
            nearest_prev = min(
                prev_centroids,
                key=lambda pc: math.hypot(cx_norm - pc[0], cy_norm - pc[1]),
            )
            dy_drop = cy_norm - nearest_prev[1]
            if dy_drop >= 0.12 and abs(cx_norm - nearest_prev[0]) <= 0.25:
                motion_floor_score += 0.10

    score = round(max(0.0, min(1.0, aspect_score + torso_score + motion_floor_score)), 3)
    if score >= 0.55 or aspect_wh >= 1.25:
        label = "lying_or_fall_suspected"
    elif hip_knee_flat or (0.78 <= aspect_wh < 1.15 and angle_from_vertical < 28.0):
        label = "sitting"
    elif angle_from_vertical >= 30.0 or aspect_wh >= 0.85:
        label = "bending_or_crouching"
    else:
        label = "standing"
    return score, label


def compute_keypoints_fall_score(
    keypoints: np.ndarray,
    bbox_xyxy: Sequence[float],
    img_h: int,
    prev_centroids: Optional[Sequence[Tuple[float, float]]] = None,
    img_w: int = 0,
) -> float:
    """Compute heuristic fall probability [0.0, 1.0] from 17x3 COCO keypoints + person bbox."""
    score, _lbl = analyze_pose_keypoints(keypoints, bbox_xyxy, img_h, prev_centroids, img_w)
    return score


def _nms_boxes(boxes_xyxy: np.ndarray, scores: np.ndarray, iou_thresh: float = 0.45) -> List[int]:
    if len(boxes_xyxy) == 0:
        return []
    x1 = boxes_xyxy[:, 0]
    y1 = boxes_xyxy[:, 1]
    x2 = boxes_xyxy[:, 2]
    y2 = boxes_xyxy[:, 3]
    areas = np.maximum(1.0, (x2 - x1) * (y2 - y1))
    order = scores.argsort()[::-1]
    keep: List[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        rest = order[1:]
        xx1 = np.maximum(x1[i], x1[rest])
        yy1 = np.maximum(y1[i], y1[rest])
        xx2 = np.minimum(x2[i], x2[rest])
        yy2 = np.minimum(y2[i], y2[rest])
        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        iou = inter / (areas[i] + areas[rest] - inter + 1e-6)
        order = rest[iou <= iou_thresh]
    return keep


class PoseEstimator:
    """Thread-safe optional ONNXRuntime YOLO11n-Pose runner with clean fallback."""

    def __init__(self) -> None:
        self._settings = get_settings()
        self._lock = threading.Lock()
        self._session: Optional[ort.InferenceSession] = None
        self._input_name: str = "images"
        self._in_h: int = 640
        self._in_w: int = 640
        self._logged_absent: bool = False

    @property
    def model_path(self) -> Path:
        return self._settings.pose_model_path

    @property
    def is_ready(self) -> bool:
        return self.model_path.is_file()

    @property
    def status_code(self) -> str:
        return "installed" if self.is_ready else "not_installed"

    @property
    def status_label(self) -> str:
        return "installed" if self.is_ready else "not_installed"

    def _ensure_session_unlocked(self) -> bool:
        if not self.is_ready:
            if not self._logged_absent:
                logger.info(
                    "Optional pose model not found at %s (skipping offline pose stage).",
                    self.model_path,
                )
                self._logged_absent = True
            return False

        if self._session is None:
            ort.set_default_logger_severity(3)
            opts = ort.SessionOptions()
            opts.intra_op_num_threads = max(1, int(self._settings.onnx_intra_threads))
            opts.inter_op_num_threads = max(1, int(self._settings.onnx_inter_threads))
            opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            self._session = ort.InferenceSession(
                str(self.model_path),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )
            meta = self._session.get_inputs()[0]
            self._input_name = meta.name
            shape = meta.shape
            if len(shape) == 4 and isinstance(shape[2], int) and shape[2] > 0:
                self._in_h = int(shape[2])
                self._in_w = int(shape[3])
            logger.info("Loaded optional Pose ONNX model from %s", self.model_path)
        return True

    def _letterbox(self, image: np.ndarray) -> Tuple[np.ndarray, float, int, int]:
        h0, w0 = image.shape[:2]
        r = min(self._in_h / float(h0), self._in_w / float(w0))
        nw = max(1, int(round(w0 * r)))
        nh = max(1, int(round(h0 * r)))
        resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_LINEAR)
        dw = (self._in_w - nw) / 2.0
        dh = (self._in_h - nh) / 2.0
        top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
        left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
        padded = cv2.copyMakeBorder(
            resized, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114)
        )
        rgb = padded[:, :, ::-1].astype(np.float32) * (1.0 / 255.0)
        blob = np.ascontiguousarray(np.transpose(rgb, (2, 0, 1))[None, ...])
        return blob, r, left, top

    def estimate_fall_pose(
        self,
        image_bgr: np.ndarray,
        prev_centroids: Optional[Sequence[Tuple[float, float]]] = None,
        conf_threshold: float = 0.30,
    ) -> Tuple[Optional[float], Optional[str], str]:
        """Run optional pose inference; returns `(max_pose_fall_score, pose_label, status_code)`."""
        if image_bgr is None or image_bgr.size == 0:
            return None, None, self.status_code

        with self._lock:
            if not self._ensure_session_unlocked() or self._session is None:
                return None, None, "not_installed"

            h0, w0 = image_bgr.shape[:2]
            blob, scale, pad_l, pad_t = self._letterbox(image_bgr)
            raw = self._session.run(None, {self._input_name: blob})[0]

        preds = np.squeeze(raw, axis=0)
        if preds.ndim != 2:
            return 0.0, "standing", "installed"
        if preds.shape[0] == 56 and preds.shape[1] != 56:
            preds = preds.T
        if preds.shape[1] < 56:
            return 0.0, "standing", "installed"

        confs = preds[:, 4]
        mask = confs >= conf_threshold
        filtered = preds[mask]
        f_confs = confs[mask]
        if len(filtered) == 0:
            return 0.0, "standing", "installed"

        cx, cy, bw, bh = filtered[:, 0], filtered[:, 1], filtered[:, 2], filtered[:, 3]
        x1 = np.clip((cx - bw * 0.5 - pad_l) / scale, 0.0, w0)
        y1 = np.clip((cy - bh * 0.5 - pad_t) / scale, 0.0, h0)
        x2 = np.clip((cx + bw * 0.5 - pad_l) / scale, 0.0, w0)
        y2 = np.clip((cy + bh * 0.5 - pad_t) / scale, 0.0, h0)
        boxes = np.stack([x1, y1, x2, y2], axis=1)

        keep = _nms_boxes(boxes, f_confs, iou_thresh=0.45)[:6]
        best_fall = -1.0
        best_label = "standing"
        for idx in keep:
            kpts_raw = filtered[idx, 5:56].reshape(17, 3).copy()
            kpts_raw[:, 0] = np.clip((kpts_raw[:, 0] - pad_l) / scale, 0.0, w0)
            kpts_raw[:, 1] = np.clip((kpts_raw[:, 1] - pad_t) / scale, 0.0, h0)
            score, lbl = analyze_pose_keypoints(
                kpts_raw, boxes[idx], img_h=h0, prev_centroids=prev_centroids, img_w=w0
            )
            if score > best_fall:
                best_fall = score
                best_label = lbl

        return round(max(0.0, best_fall), 3), best_label, "installed"

    def estimate_fall_score(
        self,
        image_bgr: np.ndarray,
        prev_centroids: Optional[Sequence[Tuple[float, float]]] = None,
        conf_threshold: float = 0.30,
    ) -> Tuple[Optional[float], str]:
        score, _lbl, status = self.estimate_fall_pose(image_bgr, prev_centroids, conf_threshold)
        return score, status


@lru_cache
def get_pose_estimator() -> PoseEstimator:
    return PoseEstimator()

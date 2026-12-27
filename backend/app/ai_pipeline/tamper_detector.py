"""CPU-lightweight Camera Tamper Detection & Static Frame-Diff utilities (OpenCV + NumPy only)."""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

THUMB_W = 160
THUMB_H = 90


@dataclass
class TamperResult:
    flags: List[str] = field(default_factory=list)
    reason_vi: str = ""
    sharpness: float = 0.0
    occluded_streak: int = 0
    blur_streak: int = 0


def compute_tiny_gray(image_bgr: np.ndarray) -> np.ndarray:
    """Downscale and gently blur frame to 160x90 uint8 gray for fast CPU frame-diff & tamper checks."""
    gray = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2GRAY)
    small = cv2.resize(gray, (THUMB_W, THUMB_H), interpolation=cv2.INTER_AREA)
    return cv2.GaussianBlur(small, (5, 5), 0)


def compute_sharpness(image_bgr: np.ndarray) -> float:
    """Compute focus sharpness via Laplacian variance on a standardized 320px-wide frame."""
    h, w = image_bgr.shape[:2]
    if w > 320:
        nh = max(1, int(round(h * (320.0 / w))))
        small = cv2.resize(image_bgr, (320, nh), interpolation=cv2.INTER_AREA)
    else:
        small = image_bgr
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2)


def compute_edge_signature(gray_small: np.ndarray) -> np.ndarray:
    """Compute normalized Sobel gradient magnitude (illumination-invariant across day/night)."""
    gx = cv2.Sobel(gray_small, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray_small, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    mean_v = float(np.mean(mag))
    std_v = float(np.std(mag))
    if std_v < 1e-4:
        return np.zeros_like(mag, dtype=np.float32)
    normed = (mag - mean_v) / std_v
    return normed.astype(np.float32)


def evaluate_frame_diff(
    prev_gray: np.ndarray,
    curr_gray: np.ndarray,
    roi_polygons: Optional[List[Dict[str, Any]]] = None,
    threshold_pct: float = 0.8,
) -> Tuple[bool, float]:
    """Compare two 160x90 blurred grayscale frames ignoring masked zones.

    Returns (is_static, changed_percent).
    """
    if prev_gray is None or curr_gray is None or prev_gray.shape != curr_gray.shape:
        return False, 100.0

    diff = cv2.absdiff(prev_gray, curr_gray)
    mask = np.ones(diff.shape, dtype=np.uint8) * 255

    if roi_polygons:
        h, w = diff.shape[:2]
        for poly in roi_polygons:
            zt = str(poly.get("zone_type", "")).lower()
            if zt not in {"ignore", "privacy"}:
                continue
            pts_raw = poly.get("points") or []
            if len(pts_raw) < 3:
                continue
            pts = np.array(
                [[int(round(px * w)), int(round(py * h))] for px, py in pts_raw],
                dtype=np.int32,
            )
            cv2.fillPoly(mask, [pts], 0)

    valid_pixels = int(np.count_nonzero(mask))
    if valid_pixels <= 0:
        return False, 100.0

    changed = int(np.count_nonzero((diff > 20) & (mask > 0)))
    changed_pct = round((changed / float(valid_pixels)) * 100.0, 3)
    return changed_pct < float(threshold_pct), changed_pct


def evaluate_illumination_jump(
    prev_gray: Optional[np.ndarray],
    curr_gray: Optional[np.ndarray],
    roi_polygons: Optional[List[Dict[str, Any]]] = None,
) -> Tuple[bool, str]:
    """Illumination Guard (Phase 8): detect uniform IR switch / floodlight / headlight flash
    where global luminance shifts strongly while structural Sobel edges remain stable.
    """
    if prev_gray is None or curr_gray is None or prev_gray.shape != curr_gray.shape:
        return False, ""

    mask = np.ones(curr_gray.shape, dtype=bool)
    if roi_polygons:
        h, w = curr_gray.shape[:2]
        uint_mask = np.ones((h, w), dtype=np.uint8) * 255
        for poly in roi_polygons:
            zt = str(poly.get("zone_type", "")).lower()
            if zt not in {"ignore", "privacy"}:
                continue
            pts_raw = poly.get("points") or []
            if len(pts_raw) < 3:
                continue
            pts = np.array(
                [[int(round(px * w)), int(round(py * h))] for px, py in pts_raw],
                dtype=np.int32,
            )
            cv2.fillPoly(uint_mask, [pts], 0)
        mask = uint_mask > 0

    if int(np.count_nonzero(mask)) < 200:
        return False, ""

    p_f = prev_gray.astype(np.float32)
    c_f = curr_gray.astype(np.float32)
    mean_prev = float(np.mean(p_f[mask]))
    mean_curr = float(np.mean(c_f[mask]))
    lum_delta = abs(mean_curr - mean_prev)
    if lum_delta < 16.0:
        return False, ""

    # Check affine residual (after removing global gain & offset) so new localized person silhouettes are NOT skipped
    std_prev = max(float(np.std(p_f[mask])), 1.0)
    std_curr = max(float(np.std(c_f[mask])), 1.0)
    gain = min(2.4, max(0.4, std_curr / std_prev))
    aligned_prev = (p_f - mean_prev) * gain + mean_curr
    residual = np.abs(c_f - aligned_prev)[mask]
    # Fraction of pixels deviating sharply (> 22 intensity levels) from uniform illumination shift
    local_anomaly_pct = (float(np.count_nonzero(residual > 22.0)) / float(residual.size)) * 100.0
    if local_anomaly_pct > 2.2:
        return False, ""

    # Verify structural edge stability
    edge_prev = compute_edge_signature(prev_gray)
    edge_curr = compute_edge_signature(curr_gray)
    if float(np.linalg.norm(edge_prev)) > 1.0 and float(np.linalg.norm(edge_curr)) > 1.0:
        edge_sim = _best_edge_correlation(edge_prev, edge_curr, max_shift=2)
        if edge_sim < 0.78:
            return False, ""
    else:
        edge_sim = 1.0

    return (
        True,
        f"Đổi sáng toàn cảnh (ΔL={lum_delta:.1f}, cạnh giữ ổn định {edge_sim:.2f})",
    )


def _best_edge_correlation(edge_a: np.ndarray, edge_b: np.ndarray, max_shift: int = 4) -> float:
    """Normalized cosine similarity with slight +/- shift tolerance for wind vibration."""
    if edge_a.shape != edge_b.shape:
        return 0.0
    h, w = edge_a.shape
    margin = max_shift
    if h <= margin * 2 + 4 or w <= margin * 2 + 4:
        return 0.0

    core_a = edge_a[margin : h - margin, margin : w - margin].ravel()
    norm_a = float(np.linalg.norm(core_a))
    if norm_a < 1e-4:
        return 0.0

    best = -1.0
    for dy in (-max_shift, 0, max_shift):
        for dx in (-max_shift, 0, max_shift):
            sub_b = edge_b[
                margin + dy : h - margin + dy, margin + dx : w - margin + dx
            ].ravel()
            norm_b = float(np.linalg.norm(sub_b))
            if norm_b < 1e-4:
                continue
            sim = float(np.dot(core_a, sub_b) / (norm_a * norm_b))
            if sim > best:
                best = sim
    return max(0.0, best)


def detect_tamper(
    image_bgr: np.ndarray,
    gray_small: np.ndarray,
    baseline_sharpness: Optional[float],
    ref_edge_map: Optional[np.ndarray],
    occluded_streak: int = 0,
    blur_streak: int = 0,
) -> TamperResult:
    """Detect camera occlusion, extreme blur/defocus, or physical angle shift."""
    mean_lum = float(np.mean(gray_small))
    std_lum = float(np.std(gray_small))
    sharpness = compute_sharpness(image_bgr)

    flags: List[str] = []
    reasons: List[str] = []

    # 1. Occluded lens (spray paint / tape / pitch-black cap / bright flashlight flood)
    is_occluded_now = mean_lum < 14.0 or mean_lum > 246.0 or std_lum < 8.5
    next_occluded_streak = (occluded_streak + 1) if is_occluded_now else 0
    if next_occluded_streak >= 2:
        flags.append("tamper_occluded")
        reasons.append(f"che ống kính (độ sáng TB={mean_lum:.0f}, độ tương phản={std_lum:.1f})")

    # 2. Extreme blur relative to calibrated baseline sharpness
    is_blur_now = (
        not is_occluded_now
        and baseline_sharpness is not None
        and baseline_sharpness >= 30.0
        and sharpness < (baseline_sharpness * 0.22)
    )
    next_blur_streak = (blur_streak + 1) if is_blur_now else 0
    if next_blur_streak >= 2:
        flags.append("tamper_blur")
        reasons.append(f"mất nét/bị làm mờ (sharpness={sharpness:.1f} vs chuẩn {baseline_sharpness:.1f})")

    # 3. Physical rotation / angle shift relative to calibrated reference frame
    if not is_occluded_now and ref_edge_map is not None:
        curr_edge = compute_edge_signature(gray_small)
        if float(np.linalg.norm(curr_edge)) > 1.0 and float(np.linalg.norm(ref_edge_map)) > 1.0:
            sim = _best_edge_correlation(ref_edge_map, curr_edge, max_shift=4)
            if sim < 0.35:
                flags.append("tamper_shifted")
                reasons.append(f"lệch góc quay (tương đồng cạnh={sim:.2f})")

    reason_vi = (
        f"Nghi vấn phá hoại camera: {', '.join(reasons)}" if reasons else ""
    )
    return TamperResult(
        flags=flags,
        reason_vi=reason_vi,
        sharpness=sharpness,
        occluded_streak=next_occluded_streak,
        blur_streak=next_blur_streak,
    )

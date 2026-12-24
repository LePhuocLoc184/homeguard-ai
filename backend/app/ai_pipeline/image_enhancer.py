"""Phase 5: Adaptive Low-Light / Backlight / IR Enhancer (CLAHE + Gamma) & Privacy Masking."""

from typing import Any, Dict, List, Tuple

import cv2
import numpy as np


def apply_privacy_masks(
    image_bgr: np.ndarray, roi_polygons: List[Dict[str, Any]]
) -> Tuple[np.ndarray, int]:
    """Permanently blackout `privacy` zones BEFORE writing raw image to disk or calling AI/LLM."""
    if image_bgr is None or image_bgr.size == 0 or not roi_polygons:
        return image_bgr, 0

    privacy_polys = [
        p for p in roi_polygons if str(p.get("zone_type", "")).lower() == "privacy"
    ]
    if not privacy_polys:
        return image_bgr, 0

    h, w = image_bgr.shape[:2]
    masked = image_bgr.copy()
    applied = 0

    for poly in privacy_polys:
        raw_pts = poly.get("points") or []
        if len(raw_pts) < 3:
            continue
        pts = np.array(
            [[int(round(px * w)), int(round(py * h))] for px, py in raw_pts],
            dtype=np.int32,
        )
        cv2.fillPoly(masked, [pts], (12, 15, 23))
        applied += 1

    return masked, applied


def enhance_low_light_if_needed(
    image_bgr: np.ndarray, enabled: bool = True
) -> Tuple[np.ndarray, bool, str]:
    """Inspect luminance histogram and enhance ONLY dark, backlit, or flat IR frames."""
    if not enabled or image_bgr is None or image_bgr.size == 0:
        return image_bgr, False, ""

    lab = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2LAB)
    l_chan, a_chan, b_chan = cv2.split(lab)

    mean_l = float(np.mean(l_chan))
    std_l = float(np.std(l_chan))
    total_px = float(l_chan.size)
    dark_ratio = float(np.count_nonzero(l_chan < 48)) / total_px
    bright_ratio = float(np.count_nonzero(l_chan > 220)) / total_px

    too_dark = mean_l < 75.0
    harsh_backlight = dark_ratio > 0.38 and bright_ratio > 0.10
    flat_ir_haze = std_l < 30.0 and mean_l < 150.0

    if not (too_dark or harsh_backlight or flat_ir_haze):
        return image_bgr, False, ""

    reason = (
        "low_light_night"
        if too_dark
        else ("harsh_backlight" if harsh_backlight else "flat_ir_contrast")
    )

    # 1. CLAHE on L channel
    clahe = cv2.createCLAHE(clipLimit=2.4, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)

    # 2. Adaptive Gamma correction on L channel
    gamma = 0.72 if too_dark else (0.85 if harsh_backlight else 0.92)
    inv_gamma = gamma  # gamma < 1 lifts shadows: (x/255)^gamma * 255
    lut = np.array(
        [((i / 255.0) ** inv_gamma) * 255.0 for i in range(256)], dtype=np.uint8
    )
    l_gamma = cv2.LUT(l_enhanced, lut)

    merged_lab = cv2.merge((l_gamma, a_chan, b_chan))
    enhanced_bgr = cv2.cvtColor(merged_lab, cv2.COLOR_LAB2BGR)

    # 3. Mild unsharp mask to crisp up edges for YOLO & YuNet without amplifying noise
    blurred = cv2.GaussianBlur(enhanced_bgr, (0, 0), sigmaX=1.1)
    sharpened = cv2.addWeighted(enhanced_bgr, 1.14, blurred, -0.14, 0)

    return sharpened, True, reason

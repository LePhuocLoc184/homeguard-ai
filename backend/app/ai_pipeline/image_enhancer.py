"""Phase 5 & 6: Adaptive Low-Light Enhancer, Privacy Masking & Lightweight Thumbnails."""

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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


def compute_frame_quality(image_bgr: np.ndarray) -> Dict[str, Any]:
    """Fast CPU (<5ms) frame quality telemetry: sharpness (Laplacian), luminance, backlight & blur."""
    if image_bgr is None or image_bgr.size == 0:
        return {
            "laplacian_var": 0.0,
            "mean_luminance": 0.0,
            "std_luminance": 0.0,
            "dark_ratio": 1.0,
            "bright_ratio": 0.0,
            "is_blurry": True,
            "is_dark": True,
            "is_backlit": False,
            "lighting_label": "night_dark",
            "quality_score": 0.0,
        }

    h, w = image_bgr.shape[:2]
    max_side = max(h, w, 1)
    if max_side > 320:
        scale = 320.0 / float(max_side)
        small = cv2.resize(
            image_bgr,
            (max(16, int(round(w * scale))), max(16, int(round(h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        small = image_bgr

    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    lap_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    mean_lum = float(np.mean(gray))
    std_lum = float(np.std(gray))
    total_px = float(gray.size)
    dark_ratio = float(np.count_nonzero(gray < 48)) / total_px
    bright_ratio = float(np.count_nonzero(gray > 220)) / total_px

    sh, sw = gray.shape[:2]
    center = gray[int(sh * 0.2) : max(int(sh * 0.2) + 1, int(sh * 0.85)), int(sw * 0.2) : max(int(sw * 0.2) + 1, int(sw * 0.8))]
    center_mean = float(np.mean(center)) if center.size > 0 else mean_lum

    is_blurry = lap_var < 32.0
    is_dark = mean_lum < 62.0
    is_backlit = (bright_ratio >= 0.14 and center_mean < 75.0) or (dark_ratio > 0.38 and bright_ratio > 0.10)
    is_overexposed = mean_lum > 228.0 and bright_ratio > 0.45

    if is_dark:
        lighting_label = "night_dark"
    elif is_backlit:
        lighting_label = "backlit"
    elif is_overexposed:
        lighting_label = "overexposed"
    else:
        lighting_label = "day_clear"

    # Weighted 0..100 quality score
    sharp_pts = min(50.0, (lap_var / 140.0) * 50.0) if lap_var < 140.0 else 50.0
    lum_dist = abs(mean_lum - 128.0)
    lum_pts = max(5.0, 35.0 - (lum_dist / 128.0) * 30.0)
    contrast_pts = min(15.0, (std_lum / 48.0) * 15.0)
    if is_backlit:
        lum_pts *= 0.72
    quality_score = round(max(0.0, min(100.0, sharp_pts + lum_pts + contrast_pts)), 1)

    return {
        "laplacian_var": round(lap_var, 1),
        "mean_luminance": round(mean_lum, 1),
        "std_luminance": round(std_lum, 1),
        "dark_ratio": round(dark_ratio, 3),
        "bright_ratio": round(bright_ratio, 3),
        "is_blurry": is_blurry,
        "is_dark": is_dark,
        "is_backlit": is_backlit,
        "lighting_label": lighting_label,
        "quality_score": quality_score,
    }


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

    # Phase 8 Adaptive Backlight: bright background (>220) + dark central subject (<75)
    h, w = l_chan.shape[:2]
    cy1, cy2 = int(h * 0.20), max(int(h * 0.20) + 1, int(h * 0.85))
    cx1, cx2 = int(w * 0.20), max(int(w * 0.20) + 1, int(w * 0.80))
    center_roi = l_chan[cy1:cy2, cx1:cx2]
    center_mean_l = float(np.mean(center_roi)) if center_roi.size > 0 else mean_l

    too_dark = mean_l < 75.0
    center_backlit = bright_ratio >= 0.14 and center_mean_l < 75.0
    harsh_backlight = center_backlit or (dark_ratio > 0.38 and bright_ratio > 0.10)
    flat_ir_haze = std_l < 30.0 and mean_l < 150.0

    if not (too_dark or harsh_backlight or flat_ir_haze):
        return image_bgr, False, ""

    reason = (
        "low_light_night"
        if too_dark
        else (
            "adaptive_backlight"
            if center_backlit
            else ("harsh_backlight" if harsh_backlight else "flat_ir_contrast")
        )
    )

    # 1. CLAHE on L channel
    clahe = cv2.createCLAHE(clipLimit=2.2 if center_backlit else 2.4, tileGridSize=(8, 8))
    l_enhanced = clahe.apply(l_chan)

    # 2. Adaptive Gamma correction on L channel (gentler highlight preservation on backlight)
    gamma = 0.72 if too_dark else (0.78 if center_backlit else (0.85 if harsh_backlight else 0.92))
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


def generate_thumbnail(
    image_bgr: np.ndarray,
    out_dir: Path,
    stem: str,
    max_side: int = 480,
    quality: int = 72,
) -> Optional[Path]:
    """Save lightweight WebP (fallback JPEG) thumbnail for fast Timeline & Dashboard rendering."""
    if image_bgr is None or image_bgr.size == 0:
        return None
    h, w = image_bgr.shape[:2]
    scale = min(1.0, float(max_side) / float(max(h, w, 1)))
    resized = (
        cv2.resize(
            image_bgr,
            (max(1, int(round(w * scale))), max(1, int(round(h * scale)))),
            interpolation=cv2.INTER_AREA,
        )
        if scale < 1.0
        else image_bgr
    )
    out_dir.mkdir(parents=True, exist_ok=True)
    webp_path = out_dir / f"{stem}.webp"
    try:
        if cv2.imwrite(str(webp_path), resized, [int(cv2.IMWRITE_WEBP_QUALITY), quality]):
            return webp_path
    except Exception:
        pass
    jpg_path = out_dir / f"{stem}.jpg"
    if cv2.imwrite(str(jpg_path), resized, [int(cv2.IMWRITE_JPEG_QUALITY), quality]):
        return jpg_path
    return None


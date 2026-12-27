"""Phase 8: Lightweight Cross-Camera Person Appearance Re-ID (3-Stripe HSV + Aspect Ratio).

Pure OpenCV + NumPy (no deep Re-ID weights, < 200 bytes per person in RAM):
- Crops inner 74% horizontal band of a person bounding box to suppress background bleed.
- Splits vertically into 3 clothing stripes: Top (head/shoulders), Mid (shirt/torso), Bot (pants/legs).
- Computes L2-normalized HSV histograms per stripe + height/width aspect ratio.
- Compares appearance across different cameras within an active incident window.
"""

from __future__ import annotations

from typing import Optional, Sequence, Tuple

import cv2
import numpy as np


def _l2_vec(v: np.ndarray) -> np.ndarray:
    arr = v.astype(np.float32).flatten()
    n = float(np.linalg.norm(arr))
    return arr / n if n > 1e-8 else arr


def _stripe_joint_descriptor(stripe_hsv: np.ndarray) -> np.ndarray:
    """20-bin illumination-tolerant joint descriptor:
    - Achromatic mask (S < 42): 4 Value bins (black / dark-gray / light-gray / white)
    - Chromatic mask (S >= 42): 8 circularly-smoothed Hue bins x 2 Value bins = 16 bins
    """
    if stripe_hsv.size == 0:
        return np.zeros(20, dtype=np.float32)

    s_chan = stripe_hsv[:, :, 1]
    achrom_mask = (s_chan < 42).astype(np.uint8) * 255
    chrom_mask = (s_chan >= 42).astype(np.uint8) * 255

    achrom_v = cv2.calcHist([stripe_hsv], [2], achrom_mask, [4], [0, 256]).flatten()
    chrom_hv = cv2.calcHist([stripe_hsv], [0, 2], chrom_mask, [8, 2], [0, 180, 0, 256])
    # Circular smoothing along Hue axis so slight camera WB shifts stay strongly matched
    smoothed_hv = (
        0.18 * np.roll(chrom_hv, 1, axis=0)
        + 0.64 * chrom_hv
        + 0.18 * np.roll(chrom_hv, -1, axis=0)
    ).flatten()

    total_px = float(max(1, stripe_hsv.shape[0] * stripe_hsv.shape[1]))
    desc = np.concatenate([achrom_v, smoothed_hv]).astype(np.float32) / total_px
    return _l2_vec(desc)


def extract_appearance_signature(
    image_bgr: np.ndarray,
    bbox_xyxy: Sequence[float],
) -> Optional[Tuple[np.ndarray, float]]:
    """Return `(hsv_joint_vec_60d, aspect_hw)` for a person bbox, or None if too small."""
    if image_bgr is None or image_bgr.size == 0 or len(bbox_xyxy) < 4:
        return None

    h_img, w_img = image_bgr.shape[:2]
    x1, y1, x2, y2 = [float(c) for c in bbox_xyxy[:4]]
    bw = x2 - x1
    bh = y2 - y1
    if bw < 20.0 or bh < 36.0:
        return None

    # Trim 14% left/right border to focus on clothing torso/legs rather than background wall
    ix1 = max(0, int(round(x1 + 0.14 * bw)))
    ix2 = min(w_img, int(round(x2 - 0.14 * bw)))
    iy1 = max(0, int(round(y1 + 0.05 * bh)))
    iy2 = min(h_img, int(round(y2 - 0.04 * bh)))
    if (ix2 - ix1) < 10 or (iy2 - iy1) < 24:
        return None

    crop = image_bgr[iy1:iy2, ix1:ix2]
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    ch = hsv.shape[0]
    s1 = max(4, int(round(ch * 0.22)))
    s2 = max(s1 + 4, int(round(ch * 0.62)))

    stripes = (hsv[:s1, :], hsv[s1:s2, :], hsv[s2:, :])
    # Shirt (mid) and Pants (bot) dominate person appearance over head/hair (top)
    weights = (0.45, 1.35, 1.15)
    feats = [_stripe_joint_descriptor(st) * float(w_f) for st, w_f in zip(stripes, weights)]

    full_vec = _l2_vec(np.concatenate(feats))
    aspect_hw = round(float(bh) / max(float(bw), 1.0), 3)
    return full_vec, aspect_hw


def compare_appearance(
    vec_a: np.ndarray,
    aspect_a: float,
    vec_b: np.ndarray,
    aspect_b: float,
) -> float:
    """Compute similarity in [0.0, 1.0] combining 3-stripe HSV cosine + body aspect ratio."""
    if vec_a is None or vec_b is None or vec_a.size == 0 or vec_a.shape != vec_b.shape:
        return 0.0
    hsv_cos = float(np.dot(_l2_vec(vec_a), _l2_vec(vec_b)))
    hsv_sim = max(0.0, min(1.0, hsv_cos))
    ratio_diff = abs(float(aspect_a) - float(aspect_b)) / max(float(aspect_a), float(aspect_b), 0.5)
    ratio_sim = max(0.0, 1.0 - ratio_diff * 1.4)
    score = 0.88 * hsv_sim + 0.12 * ratio_sim
    return round(max(0.0, min(1.0, score)), 3)

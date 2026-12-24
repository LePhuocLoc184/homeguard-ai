"""Phase 5: Interactive Zone Studio filter & renderer (Forbidden / Warning / Ignore / Privacy)."""

from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineStage

ZONE_STYLE_BGR = {
    "forbidden": ((0, 45, 235), (0, 90, 255)),
    "warning": ((0, 165, 245), (0, 200, 255)),
    "ignore": ((110, 118, 129), (160, 170, 180)),
    "privacy": ((45, 20, 90), (140, 80, 220)),
    "tripwire": ((210, 130, 40), (245, 175, 55)),
}


def _ccw(ax: float, ay: float, bx: float, by: float, cx: float, cy: float) -> float:
    return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)


def _segments_intersect(
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    a: Tuple[float, float],
    b: Tuple[float, float],
) -> bool:
    d1 = _ccw(a[0], a[1], b[0], b[1], p1[0], p1[1])
    d2 = _ccw(a[0], a[1], b[0], b[1], p2[0], p2[1])
    d3 = _ccw(p1[0], p1[1], p2[0], p2[1], a[0], a[1])
    d4 = _ccw(p1[0], p1[1], p2[0], p2[1], b[0], b[1])
    return (d1 * d2 < 0) and (d3 * d4 < 0)


class ROIFilterStage(PipelineStage):
    """Applies Ignore Masks and Zone-based Rules (Forbidden / Warning / Active Modes / Package Watch)."""

    name = "roi_filter"

    @staticmethod
    def _point_in_poly(
        raw_pts: List[List[float]], pt_a: Tuple[float, float], pt_b: Tuple[float, float], w: int, h: int
    ) -> bool:
        if len(raw_pts) < 3:
            return False
        pts = np.array(
            [[int(round(px * w)), int(round(py * h))] for px, py in raw_pts],
            dtype=np.int32,
        )
        return (
            cv2.pointPolygonTest(pts, pt_a, False) >= 0
            or cv2.pointPolygonTest(pts, pt_b, False) >= 0
        )

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        if not context.roi_polygons or not detections:
            return detections, []

        h, w = image.shape[:2]
        ignore_zones = [
            p for p in context.roi_polygons if str(p.get("zone_type", "")).lower() == "ignore"
        ]
        # Active detection zones (forbidden / warning) enabled for current house_mode
        all_detect_zones = [
            p
            for p in context.roi_polygons
            if str(p.get("zone_type", "forbidden")).lower() in {"forbidden", "warning"}
        ]
        active_detect_zones = [
            p
            for p in all_detect_zones
            if not p.get("active_modes") or context.house_mode in p.get("active_modes", [])
        ]

        filtered: List[DetectionBox] = []
        ignored_count = 0
        outside_count = 0

        for det in detections:
            x1, y1, x2, y2 = det.bbox
            bottom_center = (float((x1 + x2) / 2.0), float(y2))
            center = (float((x1 + x2) / 2.0), float((y1 + y2) / 2.0))

            # 1. Check Ignore Mask first
            in_ignore = any(
                self._point_in_poly(iz.get("points") or [], bottom_center, center, w, h)
                for iz in ignore_zones
            )
            if in_ignore:
                ignored_count += 1
                continue

            # 2. If camera configured detection zones (forbidden/warning), enforce active ones
            if all_detect_zones:
                matched_poly = None
                # Prefer forbidden over warning if overlapping
                ordered_zones = sorted(
                    active_detect_zones,
                    key=lambda z: 0 if str(z.get("zone_type", "forbidden")) == "forbidden" else 1,
                )
                for poly in ordered_zones:
                    if self._point_in_poly(poly.get("points") or [], bottom_center, center, w, h):
                        matched_poly = poly
                        break

                if matched_poly is None:
                    outside_count += 1
                    continue

                z_type = str(matched_poly.get("zone_type", "forbidden")).lower()
                det.metadata["roi_zone"] = matched_poly.get("name") or "Zone"
                det.metadata["zone_type"] = z_type
                det.metadata["zone_priority"] = "RED" if z_type == "forbidden" else "YELLOW"
                if matched_poly.get("package_watch"):
                    det.metadata["zone_package_watch"] = True

            filtered.append(det)

        notes: List[str] = []
        if ignored_count > 0:
            notes.append(f"Ignore Mask dropped {ignored_count} static/masked object(s)")
        if outside_count > 0:
            notes.append(f"Zone rules filtered out {outside_count} outside-zone object(s)")

        # 3. Virtual Tripwire (directional line-crossing using normalized prev_centroids)
        tripwires = [
            p
            for p in context.roi_polygons
            if str(p.get("zone_type", "")).lower() == "tripwire"
            and len(p.get("points") or []) >= 2
            and (not p.get("active_modes") or context.house_mode in p.get("active_modes", []))
        ]
        if tripwires and context.prev_centroids and filtered:
            curr_norm_pts = [
                (
                    ((d.bbox[0] + d.bbox[2]) * 0.5) / max(w, 1),
                    ((d.bbox[1] + d.bbox[3]) * 0.5) / max(h, 1),
                )
                for d in filtered
                if d.label in {"person", "car", "motorcycle", "bicycle", "truck"}
            ]
            # Greedy nearest-neighbor matching from current centroids to previous frame centroids
            used_prev = set()
            matched_pairs: List[Tuple[Tuple[float, float], Tuple[float, float], DetectionBox]] = []
            moving_dets = [
                d
                for d in filtered
                if d.label in {"person", "car", "motorcycle", "bicycle", "truck"}
            ]
            for idx_c, c_pt in enumerate(curr_norm_pts):
                best_p_idx = -1
                best_dist = 0.45  # max normalized displacement within window
                for idx_p, p_pt in enumerate(context.prev_centroids):
                    if idx_p in used_prev:
                        continue
                    dist = ((c_pt[0] - p_pt[0]) ** 2 + (c_pt[1] - p_pt[1]) ** 2) ** 0.5
                    if dist < best_dist:
                        best_dist = dist
                        best_p_idx = idx_p
                if best_p_idx >= 0:
                    used_prev.add(best_p_idx)
                    matched_pairs.append((context.prev_centroids[best_p_idx], c_pt, moving_dets[idx_c]))

            for tw in tripwires:
                pts_raw = tw.get("points") or []
                ax, ay = float(pts_raw[0][0]), float(pts_raw[0][1])
                bx, by = float(pts_raw[1][0]), float(pts_raw[1][1])
                in_sign_is_pos = str(tw.get("tripwire_direction", "in")).lower() != "out"
                for p_prev, p_curr, det in matched_pairs:
                    if _segments_intersect(p_prev, p_curr, (ax, ay), (bx, by)):
                        side_curr = _ccw(ax, ay, bx, by, p_curr[0], p_curr[1])
                        crossed_in = (side_curr > 0) if in_sign_is_pos else (side_curr < 0)
                        det.metadata["tripwire_cross"] = "in" if crossed_in else "out"
                        det.metadata["tripwire_name"] = tw.get("name") or "Tripwire"
                        notes.append(
                            f"Tripwire '{det.metadata['tripwire_name']}': crossed_{det.metadata['tripwire_cross']}"
                        )

        return filtered, notes

    @staticmethod
    def draw_roi_overlays(
        image: np.ndarray, roi_polygons: List[Dict[str, Any]]
    ) -> np.ndarray:
        """Draw color-coded Zone Studio polygons onto annotated snapshot."""
        if not roi_polygons:
            return image

        h, w = image.shape[:2]
        overlay = image.copy()
        output = image.copy()

        for poly in roi_polygons:
            raw_pts = poly.get("points") or []
            z_type = str(poly.get("zone_type", "forbidden")).lower()
            if z_type == "tripwire":
                if len(raw_pts) < 2:
                    continue
                fill_bgr, stroke_bgr = ZONE_STYLE_BGR["tripwire"]
                p1 = (int(round(raw_pts[0][0] * w)), int(round(raw_pts[0][1] * h)))
                p2 = (int(round(raw_pts[1][0] * w)), int(round(raw_pts[1][1] * h)))
                cv2.line(output, p1, p2, stroke_bgr, 2, cv2.LINE_AA)
                # Draw normal direction arrow at midpoint
                mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
                dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                length = max((dx * dx + dy * dy) ** 0.5, 1.0)
                sign = 1.0 if str(poly.get("tripwire_direction", "in")).lower() != "out" else -1.0
                nx, ny = (-dy / length) * 24.0 * sign, (dx / length) * 24.0 * sign
                cv2.arrowedLine(
                    output,
                    (int(round(mx)), int(round(my))),
                    (int(round(mx + nx)), int(round(my + ny))),
                    stroke_bgr,
                    2,
                    cv2.LINE_AA,
                    tipLength=0.35,
                )
                cv2.putText(
                    output,
                    f"{poly.get('name') or 'Tripwire'} [IN]",
                    (p1[0] + 4, max(p1[1] - 8, 16)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.50,
                    stroke_bgr,
                    2,
                    cv2.LINE_AA,
                )
                continue

            if len(raw_pts) < 3:
                continue
            fill_bgr, stroke_bgr = ZONE_STYLE_BGR.get(z_type, ZONE_STYLE_BGR["forbidden"])

            pts = np.array(
                [[int(round(px * w)), int(round(py * h))] for px, py in raw_pts],
                dtype=np.int32,
            )
            if z_type == "privacy":
                cv2.fillPoly(output, [pts], (12, 15, 23))
                cv2.fillPoly(overlay, [pts], (12, 15, 23))
            else:
                cv2.fillPoly(overlay, [pts], fill_bgr)

            cv2.polylines(output, [pts], isClosed=True, color=stroke_bgr, thickness=2)
            label = f"{poly.get('name') or 'Zone'} [{z_type[:4].upper()}]"
            cv2.putText(
                output,
                label,
                (int(pts[0][0]) + 4, max(int(pts[0][1]) - 6, 16)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.50,
                stroke_bgr,
                2,
                cv2.LINE_AA,
            )

        cv2.addWeighted(overlay, 0.16, output, 0.84, 0, output)
        return output

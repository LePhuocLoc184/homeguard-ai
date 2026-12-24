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
}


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
            if len(raw_pts) < 3:
                continue
            z_type = str(poly.get("zone_type", "forbidden")).lower()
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

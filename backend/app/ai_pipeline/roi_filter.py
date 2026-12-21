"""Phase 2: Region of Interest (ROI) polygon filter & overlay renderer."""

from typing import Any, Dict, List, Tuple

import cv2
import numpy as np

from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineStage


class ROIFilterStage(PipelineStage):
    """Filters person detections against camera-configured normalized ROI polygons."""

    name = "roi_filter"

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        """Keep only detections inside at least one ROI polygon (or all if no ROI)."""
        if not context.roi_polygons or not detections:
            return detections, []

        h, w = image.shape[:2]
        filtered: List[DetectionBox] = []
        dropped = 0

        for det in detections:
            x1, y1, x2, y2 = det.bbox
            bottom_center = (float((x1 + x2) / 2.0), float(y2))
            center = (float((x1 + x2) / 2.0), float((y1 + y2) / 2.0))

            matched_zone = None
            for poly in context.roi_polygons:
                raw_pts = poly.get("points") or []
                if len(raw_pts) < 3:
                    continue
                pts = np.array(
                    [[int(round(px * w)), int(round(py * h))] for px, py in raw_pts],
                    dtype=np.int32,
                )
                if (
                    cv2.pointPolygonTest(pts, bottom_center, False) >= 0
                    or cv2.pointPolygonTest(pts, center, False) >= 0
                ):
                    matched_zone = poly.get("name") or "ROI"
                    break

            if matched_zone is not None:
                det.metadata["roi_zone"] = matched_zone
                filtered.append(det)
            else:
                dropped += 1

        notes: List[str] = []
        if dropped > 0:
            notes.append(f"ROI filtered out {dropped} outside-zone detection(s)")
        return filtered, notes

    @staticmethod
    def draw_roi_overlays(
        image: np.ndarray, roi_polygons: List[Dict[str, Any]]
    ) -> np.ndarray:
        """Draw semi-transparent ROI polygons onto an image."""
        if not roi_polygons:
            return image

        h, w = image.shape[:2]
        overlay = image.copy()
        output = image.copy()

        for poly in roi_polygons:
            raw_pts = poly.get("points") or []
            if len(raw_pts) < 3:
                continue
            pts = np.array(
                [[int(round(px * w)), int(round(py * h))] for px, py in raw_pts],
                dtype=np.int32,
            )
            cv2.fillPoly(overlay, [pts], (0, 69, 255))
            cv2.polylines(output, [pts], isClosed=True, color=(0, 140, 255), thickness=2)
            label = poly.get("name") or "ROI"
            cv2.putText(
                output,
                label,
                (int(pts[0][0]) + 4, max(int(pts[0][1]) - 6, 16)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (0, 190, 255),
                2,
                cv2.LINE_AA,
            )

        cv2.addWeighted(overlay, 0.16, output, 0.84, 0, output)
        return output

"""Core AI pipeline orchestrating YOLO, ROI filter, Face Recognition, and Phase 3 stub."""

import logging
from functools import lru_cache
from typing import Any, Dict, List

import cv2

from app.ai_pipeline.face_recognizer import FaceRecognizerStage
from app.ai_pipeline.interfaces import (
    DetectionBox,
    PipelineContext,
    PipelineResult,
    PipelineStage,
)
from app.ai_pipeline.roi_filter import ROIFilterStage
from app.ai_pipeline.vision_llm import VisionLLMStage
from app.ai_pipeline.yolo_detector import YoloPersonDetector

logger = logging.getLogger(__name__)

LEVEL_PRIORITY = {"GREEN": 1, "YELLOW": 2, "RED": 3}


class AIPipeline:
    """Runs on-demand AI inference and modular post-processing stages."""

    def __init__(self, stages: List[PipelineStage] | None = None) -> None:
        self._detector = YoloPersonDetector()
        self._stages: List[PipelineStage] = (
            stages
            if stages is not None
            else [
                ROIFilterStage(),
                FaceRecognizerStage(),
                VisionLLMStage(),
            ]
        )

    def run(self, context: PipelineContext) -> PipelineResult:
        """Execute detection and all registered stages on a snapshot."""
        image = cv2.imread(str(context.raw_image_path))
        if image is None or image.size == 0:
            raise ValueError(f"Invalid or corrupted image: {context.raw_image_path}")

        detections: List[DetectionBox] = self._detector.detect_persons(
            image=image,
            confidence_threshold=context.confidence_threshold,
        )

        notes: List[str] = []
        for stage in self._stages:
            detections, stage_notes = stage.process(context, detections, image)
            if stage_notes:
                notes.extend(stage_notes)

        annotated = ROIFilterStage.draw_roi_overlays(image, context.roi_polygons)
        annotated = self._detector.draw_detections(annotated, detections)
        context.annotated_image_path.parent.mkdir(parents=True, exist_ok=True)
        written = cv2.imwrite(str(context.annotated_image_path), annotated)
        if not written:
            raise IOError(
                f"Failed to write annotated image to {context.annotated_image_path}"
            )

        matched_faces: List[Dict[str, Any]] = []
        highest_trust: str | None = None
        notify_on_green = False

        for det in detections:
            trust = det.metadata.get("trust_level")
            if trust in LEVEL_PRIORITY:
                if highest_trust is None or LEVEL_PRIORITY[trust] > LEVEL_PRIORITY[highest_trust]:
                    highest_trust = trust
            if det.metadata.get("notify_on_green"):
                notify_on_green = True
            if "trust_level" in det.metadata or "face_name" in det.metadata:
                matched_faces.append(
                    {
                        "name": det.metadata.get("face_name"),
                        "trust_level": det.metadata.get("trust_level"),
                        "reason": det.metadata.get("face_reason"),
                        "similarity": det.metadata.get("similarity"),
                    }
                )

        return PipelineResult(
            person_count=len(detections),
            detections=detections,
            annotated_image_path=context.annotated_image_path,
            notes=notes,
            matched_faces=matched_faces,
            alert_override=highest_trust,
            notify_on_green=notify_on_green,
        )


@lru_cache
def get_ai_pipeline() -> AIPipeline:
    """Return singleton AIPipeline instance."""
    return AIPipeline()

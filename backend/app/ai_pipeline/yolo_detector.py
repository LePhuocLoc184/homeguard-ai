"""Backwards-compatible alias re-exporting YoloObjectDetector as YoloPersonDetector."""

from app.ai_pipeline.detector import COCO_CLASSES, YoloObjectDetector

YoloPersonDetector = YoloObjectDetector

__all__ = ["YoloObjectDetector", "YoloPersonDetector", "COCO_CLASSES"]

"""Shared data structures and plugin interfaces for the AI pipeline (Phase 1-5)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np


@dataclass
class DetectionBox:
    """Represents a single detected object in an image."""

    label: str
    confidence: float
    bbox: List[float]  # [x1, y1, x2, y2] in pixel coordinates
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "label": self.label,
            "confidence": round(self.confidence, 4),
            "bbox": [round(coord, 2) for coord in self.bbox],
            "metadata": self.metadata,
        }


@dataclass
class PipelineContext:
    """Contextual inputs passed through every stage of the AI pipeline."""

    camera_id: str
    camera_name: str
    house_mode: str
    confidence_threshold: float
    raw_image_path: Path
    annotated_image_path: Path
    source: str
    timestamp: datetime
    thumbnail_path: Optional[Path] = None
    roi_polygons: List[Dict[str, Any]] = field(default_factory=list)
    face_match_threshold: float = 0.363
    face_ambiguity_margin: float = 0.05
    anti_spoof_enabled: bool = True
    auto_enhance_low_light: bool = True
    yolo_model_variant: str = "yolo11n"
    tracked_classes: List[str] = field(default_factory=lambda: ["person"])
    package_watch_enabled: bool = False
    fall_detection_enabled: bool = False
    prev_centroids: List[Tuple[float, float]] = field(default_factory=list)


@dataclass
class PipelineResult:
    """Final output produced by the AI pipeline."""

    person_count: int
    detections: List[DetectionBox]
    annotated_image_path: Path
    thumbnail_path: Optional[Path] = None
    notes: List[str] = field(default_factory=list)
    matched_faces: List[Dict[str, Any]] = field(default_factory=list)
    alert_override: Optional[str] = None
    zone_priority_override: Optional[str] = None
    notify_on_green: bool = False
    enhanced_applied: bool = False
    detected_classes: List[str] = field(default_factory=list)
    package_detected: bool = False
    best_face_quality: float = 0.0
    vehicle_boxes: List[List[float]] = field(default_factory=list)
    crossed_in: int = 0
    crossed_out: int = 0
    curr_centroids: List[Tuple[float, float]] = field(default_factory=list)
    pose_fall_score: Optional[float] = None
    pose_label: Optional[str] = None
    suggested_face_id: Optional[int] = None
    suggested_face_name: Optional[str] = None
    suggested_face_score: Optional[float] = None
    spoof_risk_score: Optional[float] = None
    frame_quality: Dict[str, Any] = field(default_factory=dict)
    roi_zones_hit: List[str] = field(default_factory=list)


class PipelineStage(ABC):
    """Base interface for modular post-detection stages."""

    name: str = "base_stage"

    @abstractmethod
    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        """Process detections/image and return updated detections and notes."""

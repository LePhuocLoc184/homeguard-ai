"""Shared data structures and plugin interfaces for the AI pipeline."""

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
        """Serialize detection to a JSON-friendly dictionary."""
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
    roi_polygons: List[Dict[str, Any]] = field(default_factory=list)
    face_match_threshold: float = 0.363


@dataclass
class PipelineResult:
    """Final output produced by the AI pipeline."""

    person_count: int
    detections: List[DetectionBox]
    annotated_image_path: Path
    notes: List[str] = field(default_factory=list)
    matched_faces: List[Dict[str, Any]] = field(default_factory=list)
    alert_override: Optional[str] = None
    notify_on_green: bool = False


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

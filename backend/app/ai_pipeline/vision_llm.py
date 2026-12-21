"""Phase 2 stub: Vision LLM scene analysis and fall/anomaly description."""

from typing import List, Tuple

import numpy as np

from app.ai_pipeline.interfaces import DetectionBox, PipelineContext, PipelineStage


class VisionLLMStage(PipelineStage):
    """Calls a Vision LLM on high-priority frames for scene context (Phase 2).

    In Phase 2, this stage will:
    - Trigger only when person_count > 0 or during suspicious night/away events.
    - Send cropped/resized snapshot to a Vision LLM API to describe activity
      (e.g. delivery, loitering, person fallen) and append summary notes.
    """

    name = "vision_llm"

    def process(
        self,
        context: PipelineContext,
        detections: List[DetectionBox],
        image: np.ndarray,
    ) -> Tuple[List[DetectionBox], List[str]]:
        """Pass-through stub for Phase 1."""
        return detections, []

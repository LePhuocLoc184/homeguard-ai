"""Core AI pipeline orchestrating Privacy Mask, Low-Light Enhancer, 2-Pass YOLO, Zone Studio & Face ID."""

import logging
from functools import lru_cache
from typing import Any, Dict, List

import cv2

from app.ai_pipeline.detector import YoloObjectDetector
from app.ai_pipeline.face_recognizer import FaceRecognizerStage
from app.ai_pipeline.pose_estimator import get_pose_estimator
from app.ai_pipeline.image_enhancer import (
    apply_privacy_masks,
    compute_frame_quality,
    enhance_low_light_if_needed,
    generate_thumbnail,
)
from app.config import get_settings
from app.ai_pipeline.interfaces import (
    DetectionBox,
    PipelineContext,
    PipelineResult,
    PipelineStage,
)
from app.ai_pipeline.roi_filter import ROIFilterStage
from app.ai_pipeline.vision_llm import VisionLLMStage

logger = logging.getLogger(__name__)

LEVEL_PRIORITY = {"GREEN": 1, "YELLOW": 2, "RED": 3}
VEHICLE_LABELS = {"car", "motorcycle", "truck"}
PACKAGE_LABELS = {"backpack", "handbag", "suitcase"}


class AIPipeline:
    """Runs on-demand AI inference and modular post-processing stages (Phase 5 Pro)."""

    def __init__(self, stages: List[PipelineStage] | None = None) -> None:
        self._detector = YoloObjectDetector()
        self._stages: List[PipelineStage] = (
            stages
            if stages is not None
            else [
                ROIFilterStage(),
                FaceRecognizerStage(),
                VisionLLMStage(),
            ]
        )

    @property
    def active_yolo_model(self) -> str:
        return self._detector.active_model_name

    def run(self, context: PipelineContext) -> PipelineResult:
        """Execute privacy masking, adaptive enhancement, multi-class YOLO, zones, and face ID."""
        raw_img = cv2.imread(str(context.raw_image_path))
        if raw_img is None or raw_img.size == 0:
            raise ValueError(f"Invalid or corrupted image: {context.raw_image_path}")

        # 1. Permanent Privacy Mask BEFORE disk persistence or any AI/LLM inference
        masked_img, mask_count = apply_privacy_masks(raw_img, context.roi_polygons)
        if mask_count > 0:
            cv2.imwrite(str(context.raw_image_path), masked_img)

        # 1b. Fast Frame Quality Telemetry (<5ms: blur/Laplacian, luminance, backlight)
        frame_quality = compute_frame_quality(masked_img)

        # 2. Adaptive Low-Light / Backlight / IR Enhancer (keeps raw file untouched on disk)
        working_img, was_enhanced, enhance_reason = enhance_low_light_if_needed(
            masked_img, enabled=context.auto_enhance_low_light
        )

        # 3. Multi-class YOLO + 2-Pass Zoom Re-check
        detections: List[DetectionBox] = self._detector.detect_objects(
            image=working_img,
            confidence_threshold=context.confidence_threshold,
            tracked_classes=context.tracked_classes,
            variant=context.yolo_model_variant,
        )

        notes: List[str] = []
        if was_enhanced:
            notes.append(f"Auto-enhanced ({enhance_reason})")

        for stage in self._stages:
            detections, stage_notes = stage.process(context, detections, working_img)
            if stage_notes:
                notes.extend(stage_notes)

        annotated = ROIFilterStage.draw_roi_overlays(working_img, context.roi_polygons)
        annotated = self._detector.draw_detections(annotated, detections)
        context.annotated_image_path.parent.mkdir(parents=True, exist_ok=True)
        written = cv2.imwrite(str(context.annotated_image_path), annotated)
        if not written:
            raise IOError(f"Failed to write annotated image to {context.annotated_image_path}")

        thumb_path = None
        if context.thumbnail_path is not None:
            cfg = get_settings()
            thumb_path = generate_thumbnail(
                annotated,
                out_dir=context.thumbnail_path.parent,
                stem=context.thumbnail_path.stem,
                max_side=cfg.thumbnail_max_side,
                quality=cfg.thumbnail_webp_quality,
            )

        person_dets = [d for d in detections if d.label == "person"]
        detected_classes = sorted({d.label for d in detections})
        vehicle_boxes = [d.bbox for d in detections if d.label in VEHICLE_LABELS]

        pose_fall_score = None
        pose_label = None
        if context.fall_detection_enabled and person_dets:
            pose_score, p_lbl, _pose_status = get_pose_estimator().estimate_fall_pose(
                working_img, prev_centroids=context.prev_centroids
            )
            if pose_score is not None:
                pose_fall_score = pose_score
                pose_label = p_lbl
                if pose_score >= 0.45:
                    notes.append(f"Offline Pose fall score={pose_score:.2f} ({p_lbl})")

        has_parcel_obj = any(d.label in PACKAGE_LABELS for d in detections)
        in_pkg_zone = any(d.metadata.get("zone_package_watch") for d in detections)
        package_detected = bool(
            has_parcel_obj and (context.package_watch_enabled or in_pkg_zone)
        )

        matched_faces: List[Dict[str, Any]] = []
        highest_trust: str | None = None
        highest_zone_prio: str | None = None
        notify_on_green = False
        best_face_quality = 0.0
        max_spoof_risk: float | None = None
        suggested_face_id: int | None = None
        suggested_face_name: str | None = None
        suggested_face_score: float | None = None
        best_suggested_sim = -1.0
        crossed_in = 0
        crossed_out = 0
        roi_zones_hit: List[str] = []
        ih, iw = working_img.shape[:2]
        curr_centroids = [
            (
                ((d.bbox[0] + d.bbox[2]) * 0.5) / max(iw, 1),
                ((d.bbox[1] + d.bbox[3]) * 0.5) / max(ih, 1),
            )
            for d in detections
            if d.label in {"person", "car", "motorcycle", "bicycle", "truck"}
        ]
        for d in detections:
            tw_dir = d.metadata.get("tripwire_cross")
            if tw_dir == "in":
                crossed_in += 1
            elif tw_dir == "out":
                crossed_out += 1
            z_name = d.metadata.get("zone_name")
            if z_name and str(z_name) not in roi_zones_hit:
                roi_zones_hit.append(str(z_name))

        for det in person_dets:
            z_prio = det.metadata.get("zone_priority")
            if z_prio in LEVEL_PRIORITY:
                if (
                    highest_zone_prio is None
                    or LEVEL_PRIORITY[z_prio] > LEVEL_PRIORITY[highest_zone_prio]
                ):
                    highest_zone_prio = z_prio

            fq = float(det.metadata.get("face_quality") or 0.0)
            if fq > best_face_quality:
                best_face_quality = fq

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
                        "quality": det.metadata.get("face_quality"),
                        "suggested_face_id": det.metadata.get("suggested_face_id"),
                        "suggested_face_name": det.metadata.get("suggested_face_name"),
                    }
                )
            sr = det.metadata.get("spoof_risk_score")
            if sr is not None:
                sr_f = float(sr)
                if max_spoof_risk is None or sr_f > max_spoof_risk:
                    max_spoof_risk = sr_f
            cand_fid = det.metadata.get("suggested_face_id")
            cand_fname = det.metadata.get("suggested_face_name")
            cand_sim = float(det.metadata.get("suggested_face_similarity") or 0.0)
            if cand_fid and cand_fname and cand_sim > best_suggested_sim:
                best_suggested_sim = cand_sim
                suggested_face_id = int(cand_fid)
                suggested_face_name = str(cand_fname)
                suggested_face_score = round(cand_sim, 3)

        return PipelineResult(
            person_count=len(person_dets),
            detections=detections,
            annotated_image_path=context.annotated_image_path,
            thumbnail_path=thumb_path,
            notes=notes,
            matched_faces=matched_faces,
            alert_override=highest_trust,
            zone_priority_override=highest_zone_prio,
            notify_on_green=notify_on_green,
            enhanced_applied=was_enhanced,
            detected_classes=detected_classes,
            package_detected=package_detected,
            best_face_quality=best_face_quality,
            vehicle_boxes=vehicle_boxes,
            crossed_in=crossed_in,
            crossed_out=crossed_out,
            curr_centroids=curr_centroids,
            pose_fall_score=pose_fall_score,
            pose_label=pose_label,
            suggested_face_id=suggested_face_id,
            suggested_face_name=suggested_face_name,
            suggested_face_score=suggested_face_score,
            spoof_risk_score=max_spoof_risk,
            frame_quality=frame_quality,
            roi_zones_hit=roi_zones_hit,
        )


@lru_cache
def get_ai_pipeline() -> AIPipeline:
    return AIPipeline()

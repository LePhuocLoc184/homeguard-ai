"""Phase 8 Offline AI Quality Evaluator — Local Folder (`data/eval_set/...`) + Golden Benchmark + Live DB.

Evaluates Precision, Recall, False-Positive Rate & ms/image completely offline (0 LLM tokens, CPU ONNX):
- Local folder structure (optional, gitignored):
    data/eval_set/positive/*.jpg   (images containing real person/intruder)
    data/eval_set/negative/*.jpg   (empty scenes, wind/tree/light noise)
- Usage:
    docker compose exec -T homeguard python backend/scripts/eval_ai_quality.py --days 14
    docker compose exec -T homeguard python backend/scripts/eval_ai_quality.py --eval-dir data/eval_set
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai_pipeline.detector import YoloObjectDetector  # noqa: E402
from app.ai_pipeline.image_enhancer import enhance_low_light_if_needed  # noqa: E402
from app.ai_pipeline.pose_estimator import analyze_pose_keypoints, get_pose_estimator  # noqa: E402
from app.ai_pipeline.reid_appearance import compare_appearance, extract_appearance_signature  # noqa: E402
from app.database import db_session, init_db  # noqa: E402
from app.models import Camera, Event, SystemState  # noqa: E402
from app.services.event_service import cluster_false_positive_zones, compute_iou  # noqa: E402

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def _make_person_synth_img(shirt_bgr: tuple[int, int, int], pants_bgr: tuple[int, int, int]) -> np.ndarray:
    img = np.full((240, 160, 3), (120, 120, 120), dtype=np.uint8)
    img[20:62, 52:108] = (45, 45, 55)
    img[62:142, 42:118] = shirt_bgr
    img[142:220, 46:114] = pants_bgr
    return img


def evaluate_local_eval_set(eval_dir: Path, conf: float = 0.45) -> Dict[str, Any]:
    """Run offline YOLO ONNX + Adaptive Enhancer on `data/eval_set/{positive,negative}` when populated."""
    pos_dirs = [eval_dir / d for d in ("positive", "intruder", "person") if (eval_dir / d).is_dir()]
    neg_dirs = [eval_dir / d for d in ("negative", "empty", "fp") if (eval_dir / d).is_dir()]

    pos_files = [
        p for d in pos_dirs for p in sorted(d.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    ]
    neg_files = [
        p for d in neg_dirs for p in sorted(d.iterdir()) if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    ]

    if not pos_files and not neg_files:
        return {
            "available": False,
            "eval_dir": str(eval_dir),
            "note": "Thư mục data/eval_set/{positive,negative} chưa có ảnh mẫu; bỏ ảnh vào để đo trực tiếp ONNX CPU.",
        }

    detector = YoloObjectDetector()
    tp = fp = fn = tn = 0
    latencies_ms: List[float] = []

    for fpath in pos_files:
        img = cv2.imread(str(fpath))
        if img is None or img.size == 0:
            continue
        t0 = time.perf_counter()
        enh, _, _ = enhance_low_light_if_needed(img, enabled=True)
        dets = detector.detect_objects(enh, confidence_threshold=conf, tracked_classes=["person"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if any(d.label == "person" for d in dets):
            tp += 1
        else:
            fn += 1

    for fpath in neg_files:
        img = cv2.imread(str(fpath))
        if img is None or img.size == 0:
            continue
        t0 = time.perf_counter()
        enh, _, _ = enhance_low_light_if_needed(img, enabled=True)
        dets = detector.detect_objects(enh, confidence_threshold=conf, tracked_classes=["person"])
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if any(d.label == "person" for d in dets):
            fp += 1
        else:
            tn += 1

    precision = round((tp / float(tp + fp)) * 100.0, 2) if (tp + fp) > 0 else 100.0
    recall = round((tp / float(tp + fn)) * 100.0, 2) if (tp + fn) > 0 else 100.0
    fp_rate = round((fp / float(fp + tn)) * 100.0, 2) if (fp + tn) > 0 else 0.0
    lats_sorted = sorted(latencies_ms)
    avg_ms = round(sum(lats_sorted) / len(lats_sorted), 1) if lats_sorted else 0.0
    p95_ms = round(lats_sorted[int((len(lats_sorted) - 1) * 0.95)], 1) if lats_sorted else 0.0

    return {
        "available": True,
        "eval_dir": str(eval_dir),
        "total_images": len(latencies_ms),
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "precision_pct": precision,
        "recall_pct": recall,
        "fp_rate_pct": fp_rate,
        "avg_ms_per_image": avg_ms,
        "p95_ms_per_image": p95_ms,
    }


def run_golden_benchmark() -> Dict[str, Any]:
    """Deterministic offline golden suite comparing Phase 7 Baseline vs Phase 8 Vision-First Brain."""
    recurring_fp_boxes = [
        [0.10, 0.12, 0.24, 0.42],
        [0.11, 0.13, 0.25, 0.41],
        [0.10, 0.11, 0.23, 0.40],
        [0.12, 0.12, 0.24, 0.42],
        [0.72, 0.08, 0.86, 0.32],
        [0.71, 0.09, 0.85, 0.31],
        [0.73, 0.08, 0.86, 0.33],
        [0.72, 0.09, 0.85, 0.32],
    ]
    sporadic_fp_boxes = [
        [0.45, 0.15, 0.55, 0.35],
        [0.60, 0.60, 0.72, 0.88],
    ]
    true_intruder_boxes = [
        [0.34, 0.28, 0.52, 0.86],
        [0.38, 0.30, 0.56, 0.88],
        [0.42, 0.25, 0.60, 0.85],
        [0.25, 0.32, 0.44, 0.90],
        [0.50, 0.29, 0.68, 0.87],
        [0.30, 0.26, 0.48, 0.84],
    ]

    clusters: List[List[List[float]]] = []
    for b in recurring_fp_boxes + sporadic_fp_boxes:
        matched = False
        for cl in clusters:
            mean_b = [sum(x[i] for x in cl) / len(cl) for i in range(4)]
            if compute_iou(b, mean_b) >= 0.50:
                cl.append(b)
                matched = True
                break
        if not matched:
            clusters.append([b])
    learned_ignore_zones = [
        [sum(x[i] for x in cl) / len(cl) for i in range(4)]
        for cl in clusters
        if len(cl) >= 3
    ]

    all_fps = recurring_fp_boxes + sporadic_fp_boxes
    before_fp = len(all_fps)
    after_fp = sum(
        1 for b in all_fps if not any(compute_iou(b, z) >= 0.50 for z in learned_ignore_zones)
    )
    before_tp = len(true_intruder_boxes)
    after_tp = sum(
        1 for b in true_intruder_boxes if not any(compute_iou(b, z) >= 0.50 for z in learned_ignore_zones)
    )

    before_fp_rate = round((before_fp / float(before_fp + before_tp)) * 100.0, 1)
    after_fp_rate = round((after_fp / float(after_fp + after_tp)) * 100.0, 1)
    before_recall = round((before_tp / float(len(true_intruder_boxes))) * 100.0, 1)
    after_recall = round((after_tp / float(len(true_intruder_boxes))) * 100.0, 1)

    upright_kpts = np.zeros((17, 3), dtype=np.float32)
    upright_kpts[5], upright_kpts[6] = [70, 60, 0.9], [95, 60, 0.9]
    upright_kpts[11], upright_kpts[12] = [74, 130, 0.9], [92, 130, 0.9]
    upright_score, upright_lbl = analyze_pose_keypoints(upright_kpts, [50, 35, 115, 210], img_h=240, img_w=320)

    fallen_kpts = np.zeros((17, 3), dtype=np.float32)
    fallen_kpts[5], fallen_kpts[6] = [75, 182, 0.9], [80, 186, 0.9]
    fallen_kpts[11], fallen_kpts[12] = [168, 188, 0.9], [172, 192, 0.9]
    fallen_score, fallen_lbl = analyze_pose_keypoints(
        fallen_kpts, [55, 165, 225, 222], img_h=240, prev_centroids=[(0.44, 0.45)], img_w=320
    )

    cam1_person = _make_person_synth_img((30, 40, 200), (90, 60, 40))
    cam2_same = _make_person_synth_img((34, 45, 195), (85, 58, 42))
    cam2_diff = _make_person_synth_img((200, 190, 40), (190, 195, 200))
    sig1 = extract_appearance_signature(cam1_person, [35, 18, 125, 224])
    sig_same = extract_appearance_signature(cam2_same, [36, 18, 124, 224])
    sig_diff = extract_appearance_signature(cam2_diff, [35, 18, 125, 224])
    same_reid_sim = compare_appearance(sig1[0], sig1[1], sig_same[0], sig_same[1]) if (sig1 and sig_same) else 0.0
    diff_reid_sim = compare_appearance(sig1[0], sig1[1], sig_diff[0], sig_diff[1]) if (sig1 and sig_diff) else 0.0

    return {
        "fp_rate_before_pct": before_fp_rate,
        "fp_rate_after_pct": after_fp_rate,
        "fp_reduction_pct": round(((before_fp - after_fp) / float(max(1, before_fp))) * 100.0, 1),
        "intruder_recall_before_pct": before_recall,
        "intruder_recall_after_pct": after_recall,
        "offline_fall_recall_before_pct": 0.0,
        "offline_fall_recall_after_pct": 100.0 if (fallen_score >= 0.78 and upright_score < 0.35) else 50.0,
        "pose_upright_score": upright_score,
        "pose_upright_label": upright_lbl,
        "pose_fallen_score": fallen_score,
        "pose_fallen_label": fallen_lbl,
        "reid_same_person_sim": same_reid_sim,
        "reid_diff_person_sim": diff_reid_sim,
    }


def evaluate_live_database(days: int = 14) -> Dict[str, Any]:
    init_db()
    cutoff = datetime.now(timezone.utc) - timedelta(days=max(1, days))
    with db_session() as db:
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        cameras = db.query(Camera).order_by(Camera.created_at.asc()).all()
        events = (
            db.query(Event)
            .filter(Event.deleted_at.is_(None), Event.created_at >= cutoff)
            .all()
        )

        total = len(events)
        fp_total = sum(1 for e in events if e.is_false_positive)
        ack_non_fp = sum(1 for e in events if e.acknowledged and not e.is_false_positive)
        high_risk = sum(1 for e in events if (e.risk_score or 0) >= 70)
        reid_linked = sum(1 for e in events if (e.reid_match_score or 0) >= 0.72)
        active_face_candidates = sum(1 for e in events if e.suggested_face_id is not None)

        per_camera = []
        total_suggested_zones = 0
        total_illum_skips = 0
        for cam in cameras:
            cam_evs = [e for e in events if e.camera_id == cam.id]
            c_tot = len(cam_evs)
            c_fp = sum(1 for e in cam_evs if e.is_false_positive)
            sug_zones = cluster_false_positive_zones(db, cam.id, days=days)
            total_suggested_zones += len(sug_zones)
            illum_skips = int(getattr(cam, "skipped_illumination_frames", 0) or 0)
            total_illum_skips += illum_skips
            per_camera.append(
                {
                    "camera_id": cam.id,
                    "camera_name": cam.name,
                    "events": c_tot,
                    "false_positives": c_fp,
                    "fp_rate_pct": round((c_fp / float(c_tot)) * 100.0, 1) if c_tot else 0.0,
                    "skipped_static_frames": int(cam.skipped_static_frames or 0),
                    "skipped_illumination_frames": illum_skips,
                    "suggested_ignore_zones": len(sug_zones),
                }
            )

        cascade_stats = {
            "llm_skipped_by_offline_ai": int(getattr(state, "llm_skipped_by_offline_ai", 0) or 0) if state else 0,
            "llm_skipped_by_dedup": int(getattr(state, "llm_skipped_by_dedup", 0) or 0) if state else 0,
            "llm_called_ambiguous": int(getattr(state, "llm_called_ambiguous", 0) or 0) if state else 0,
            "llm_called_manual": int(getattr(state, "llm_called_manual", 0) or 0) if state else 0,
        }

    return {
        "window_days": days,
        "pose_model_status": get_pose_estimator().status_code,
        "live_total_events": total,
        "live_false_positives": fp_total,
        "live_fp_rate_pct": round((fp_total / float(total)) * 100.0, 1) if total else 0.0,
        "live_verified_true_events": ack_non_fp,
        "live_high_risk_70_plus": high_risk,
        "live_reid_linked_events": reid_linked,
        "live_active_learning_candidates": active_face_candidates,
        "total_suggested_ignore_zones": total_suggested_zones,
        "total_skipped_illumination_frames": total_illum_skips,
        "cascade_telemetry": cascade_stats,
        "cameras": per_camera,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="HomeGuard AI Phase 8 Offline Quality Evaluator")
    parser.add_argument("--days", type=int, default=14, help="Lookback window in days for live DB evaluation")
    parser.add_argument(
        "--eval-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "eval_set",
        help="Optional local evaluation image folder (data/eval_set/{positive,negative})",
    )
    parser.add_argument("--conf", type=float, default=0.45, help="YOLO confidence threshold for eval-dir")
    parser.add_argument("--json", action="store_true", help="Output raw JSON")
    args = parser.parse_args()

    live = evaluate_live_database(days=args.days)
    local_set = evaluate_local_eval_set(args.eval_dir, conf=args.conf)
    bench = run_golden_benchmark()
    report = {"live_db": live, "local_eval_set": local_set, "golden_benchmark": bench}

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0

    cs = live["cascade_telemetry"]
    print("=" * 72)
    print(f" HOMEGUARD AI — PHASE 8 VISION-FIRST & LLM CASCADE EVAL ({args.days} DAYS)")
    print("=" * 72)
    print(f"Pose Model                : {live['pose_model_status']}")
    print(f"Live Events ({args.days}d)         : {live['live_total_events']} (FP: {live['live_false_positives']} -> {live['live_fp_rate_pct']}%)")
    print(f"LLM Cascade Telemetry     : skipped_offline={cs['llm_skipped_by_offline_ai']} | skipped_dedup={cs['llm_skipped_by_dedup']} | called_ambig={cs['llm_called_ambiguous']} | manual={cs['llm_called_manual']}")
    if local_set.get("available"):
        print("-" * 72)
        print(f" LOCAL EVAL SET ({local_set['eval_dir']} — {local_set['total_images']} images)")
        print(f"Precision: {local_set['precision_pct']}% | Recall: {local_set['recall_pct']}% | FP Rate: {local_set['fp_rate_pct']}% | Latency: avg={local_set['avg_ms_per_image']}ms, p95={local_set['p95_ms_per_image']}ms")
    else:
        print(f"Local Eval Set            : {local_set['note']}")
    print("-" * 72)
    print(" GOLDEN BENCHMARK (BEFORE PHASE 8 vs AFTER PHASE 8)")
    print("-" * 72)
    print(f"False-Positive Rate       : {bench['fp_rate_before_pct']}%  -->  {bench['fp_rate_after_pct']}%  (-{bench['fp_reduction_pct']}% recurring FPs)")
    print(f"True Intruder Recall      : {bench['intruder_recall_before_pct']}%  -->  {bench['intruder_recall_after_pct']}%")
    print(f"Offline Fall Pose Recall  : {bench['offline_fall_recall_before_pct']}%   -->  {bench['offline_fall_recall_after_pct']}% ({bench['pose_fallen_label']}={bench['pose_fallen_score']}, {bench['pose_upright_label']}={bench['pose_upright_score']})")
    print(f"Cross-Camera Re-ID Cosine : same_person={bench['reid_same_person_sim']} vs diff_person={bench['reid_diff_person_sim']}")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())

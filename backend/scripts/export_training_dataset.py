"""Active Learning YOLO Dataset Exporter for HomeGuard AI (Admin Manual CLI).

Exports reviewed events from the database & local storage into standard YOLO format:
  <out-dir>/
    images/train/  images/val/
    labels/train/  labels/val/
    data.yaml
    export_manifest.json

Security & Privacy Invariants:
- ALWAYS applies camera `privacy` ROI masks (`apply_privacy_masks`) before writing any exported image.
- Events marked `is_false_positive=True` are exported with an EMPTY `.txt` label file (hard negatives)
  so fine-tuned models learn to ignore shadows, pets, curtains, or glare on that exact camera.
- Supports `--dry-run` to preview counts without writing any files to disk.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import cv2

PROJECT_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = PROJECT_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai_pipeline.detector import COCO_CLASSES
from app.ai_pipeline.image_enhancer import apply_privacy_masks
from app.database import SessionLocal
from app.models import Camera, Event

# Compact HomeGuard class mapping for fine-tuning (maps COCO labels -> contiguous 0..N-1)
EXPORT_CLASSES: List[str] = [
    "person",
    "bicycle",
    "car",
    "motorcycle",
    "truck",
    "cat",
    "dog",
    "backpack",
    "handbag",
    "suitcase",
]
LABEL_TO_EXPORT_ID: Dict[str, int] = {name: idx for idx, name in enumerate(EXPORT_CLASSES)}


def _deterministic_split(event_id: int, val_ratio: float) -> str:
    h = int(hashlib.md5(f"hg_split_{event_id}".encode("utf-8")).hexdigest()[:8], 16)
    bucket = (h % 10000) / 10000.0
    return "val" if bucket < val_ratio else "train"


def _to_yolo_lines(
    detections_json: str, img_w: int, img_h: int, min_conf: float
) -> List[str]:
    if img_w <= 0 or img_h <= 0:
        return []
    try:
        dets = json.loads(detections_json or "[]")
    except (ValueError, TypeError):
        return []
    if not isinstance(dets, list):
        return []

    lines: List[str] = []
    for d in dets:
        if not isinstance(d, dict):
            continue
        label = str(d.get("label") or "").strip().lower()
        if label not in LABEL_TO_EXPORT_ID:
            continue
        conf = float(d.get("confidence") or 0.0)
        if conf < min_conf:
            continue
        bbox = d.get("bbox")
        if not isinstance(bbox, list) or len(bbox) < 4:
            continue
        x1, y1, x2, y2 = [float(v) for v in bbox[:4]]
        x1 = max(0.0, min(float(img_w), x1))
        y1 = max(0.0, min(float(img_h), y1))
        x2 = max(0.0, min(float(img_w), x2))
        y2 = max(0.0, min(float(img_h), y2))
        bw = x2 - x1
        bh = y2 - y1
        if bw < 4.0 or bh < 4.0:
            continue
        cx = (x1 + x2) * 0.5 / float(img_w)
        cy = (y1 + y2) * 0.5 / float(img_h)
        nw = bw / float(img_w)
        nh = bh / float(img_h)
        cls_id = LABEL_TO_EXPORT_ID[label]
        lines.append(f"{cls_id} {cx:.6f} {cy:.6f} {nw:.6f} {nh:.6f}")
    return lines


def export_dataset(
    out_dir: Path,
    val_ratio: float = 0.2,
    min_conf: float = 0.40,
    include_unreviewed: bool = False,
    limit: int = 2000,
    dry_run: bool = False,
) -> Dict[str, Any]:
    db = SessionLocal()
    try:
        cam_rows = db.query(Camera.id, Camera.roi_polygons_json).all()
        cam_rois: Dict[str, str] = {str(cid): str(roi or "[]") for cid, roi in cam_rows}
        q = db.query(
            Event.id,
            Event.camera_id,
            Event.raw_image_path,
            Event.detections_json,
            Event.is_false_positive,
        ).filter(Event.deleted_at.is_(None))
        if not include_unreviewed:
            q = q.filter(
                (Event.acknowledged.is_(True))
                | (Event.is_false_positive.is_(True))
                | (Event.is_starred.is_(True))
                | (Event.alert_level == "RED")
            )
        events = q.order_by(Event.created_at.desc(), Event.id.desc()).limit(limit).all()
    finally:
        db.close()

    stats: Dict[str, Any] = {
        "dry_run": dry_run,
        "out_dir": str(out_dir),
        "candidates": len(events),
        "exported_total": 0,
        "train_count": 0,
        "val_count": 0,
        "positive_samples": 0,
        "hard_negatives_fp": 0,
        "privacy_masked_images": 0,
        "skipped_missing_file": 0,
        "skipped_empty_positive": 0,
        "total_boxes": 0,
        "classes": EXPORT_CLASSES,
    }

    if not dry_run:
        for sub in ("images/train", "images/val", "labels/train", "labels/val"):
            (out_dir / sub).mkdir(parents=True, exist_ok=True)

    manifest_items: List[Dict[str, Any]] = []
    for ev_id, ev_camera_id, ev_raw_image_path, ev_detections_json, ev_is_fp in events:
        raw_p = Path(ev_raw_image_path) if ev_raw_image_path else None
        if raw_p is None or not raw_p.is_file():
            stats["skipped_missing_file"] += 1
            continue

        img = cv2.imread(str(raw_p))
        if img is None or img.size == 0:
            stats["skipped_missing_file"] += 1
            continue

        h, w = img.shape[:2]
        roi_json_str = cam_rois.get(str(ev_camera_id), "[]")
        roi_polys = []
        if roi_json_str:
            try:
                roi_polys = json.loads(roi_json_str)
            except (ValueError, TypeError):
                roi_polys = []

        # Mandatory Privacy Mask before writing any training image
        masked_img, mask_cnt = apply_privacy_masks(img, roi_polys)
        if mask_cnt > 0:
            stats["privacy_masked_images"] += 1

        is_fp = bool(ev_is_fp)
        if is_fp:
            label_lines: List[str] = []
            stats["hard_negatives_fp"] += 1
        else:
            label_lines = _to_yolo_lines(ev_detections_json or "[]", w, h, min_conf=min_conf)
            if not label_lines:
                stats["skipped_empty_positive"] += 1
                continue
            stats["positive_samples"] += 1
            stats["total_boxes"] += len(label_lines)

        split = _deterministic_split(int(ev_id), val_ratio)
        stats["exported_total"] += 1
        stats[f"{split}_count"] += 1

        stem = f"ev{ev_id}_{ev_camera_id}"
        if not dry_run:
            img_out = out_dir / "images" / split / f"{stem}.jpg"
            lbl_out = out_dir / "labels" / split / f"{stem}.txt"
            cv2.imwrite(str(img_out), masked_img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            lbl_out.write_text("\n".join(label_lines) + ("\n" if label_lines else ""), encoding="utf-8")

        manifest_items.append(
            {
                "event_id": int(ev_id),
                "camera_id": str(ev_camera_id),
                "split": split,
                "hard_negative": is_fp,
                "boxes": len(label_lines),
                "privacy_masked": mask_cnt > 0,
            }
        )

    if not dry_run:
        names_yaml = "\n".join(f"  {idx}: {name}" for idx, name in enumerate(EXPORT_CLASSES))
        yaml_text = (
            f"path: {out_dir.resolve().as_posix()}\n"
            "train: images/train\n"
            "val: images/val\n"
            f"nc: {len(EXPORT_CLASSES)}\n"
            "names:\n"
            f"{names_yaml}\n"
        )
        (out_dir / "data.yaml").write_text(yaml_text, encoding="utf-8")
        (out_dir / "export_manifest.json").write_text(
            json.dumps({"stats": stats, "items": manifest_items}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return stats


def main() -> int:
    parser = argparse.ArgumentParser(description="Export HomeGuard AI Active Learning YOLO dataset")
    parser.add_argument("--out-dir", default=str(PROJECT_ROOT / "ml_training" / "dataset_export"))
    parser.add_argument("--val-ratio", type=float, default=0.2)
    parser.add_argument("--min-conf", type=float, default=0.40)
    parser.add_argument("--include-unreviewed", action="store_true")
    parser.add_argument("--limit", type=int, default=2000)
    parser.add_argument("--dry-run", action="store_true", help="Preview dataset counts without writing files")
    args = parser.parse_args()

    result = export_dataset(
        out_dir=Path(args.out_dir),
        val_ratio=max(0.05, min(0.5, float(args.val_ratio))),
        min_conf=max(0.1, min(0.95, float(args.min_conf))),
        include_unreviewed=bool(args.include_unreviewed),
        limit=max(1, int(args.limit)),
        dry_run=bool(args.dry_run),
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

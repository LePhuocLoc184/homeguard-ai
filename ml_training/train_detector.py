"""HomeGuard AI Detector Fine-Tuning & ONNX Export Script (GPU / Google Colab ONLY).

DO NOT run inside the HomeGuard production Docker container (no PyTorch in runtime).
Run on a GPU machine or Google Colab after exporting reviewed samples with:
  python backend/scripts/export_training_dataset.py --out-dir ml_training/dataset_export

Includes augmentations tailored for residential CCTV cameras:
- Night/IR brightness jitter (`hsv_v`), horizontal flip (`fliplr`), mosaic, random erasing
- Preserves empty `.txt` hard-negative background images (from `Báo nhầm` feedback)
- Exports opset 12/17 simplified ONNX directly loadable by HomeGuard `_OrtYoloSession`.
"""

from __future__ import annotations

import argparse
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Fine-tune HomeGuard CCTV detector & export ONNX")
    parser.add_argument("--data", required=True, help="Path to exported data.yaml")
    parser.add_argument(
        "--base-model",
        default="yolo11n.pt",
        help="Base weights (e.g., yolo11n.pt, yolo11s.pt, or rtdetr-l.pt for Apache-2.0 evaluation)",
    )
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--device", default="0", help="CUDA device id (0) or 'cpu'")
    parser.add_argument("--project", default="runs/homeguard")
    parser.add_argument("--name", default="cctv_finetune")
    parser.add_argument("--export-onnx", action="store_true", default=True)
    args = parser.parse_args()

    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise SystemExit(
            "Ultralytics is not installed in this environment. Install ml_training/requirements-train.txt on GPU/Colab."
        ) from exc

    data_yaml = Path(args.data)
    if not data_yaml.is_file():
        raise SystemExit(f"data.yaml not found: {data_yaml}")

    model = YOLO(args.base_model)
    results = model.train(
        data=str(data_yaml),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        project=args.project,
        name=args.name,
        # CCTV-friendly augmentations (night/IR exposure, partial occlusion, camera shake)
        hsv_h=0.015,
        hsv_s=0.55,
        hsv_v=0.45,
        degrees=5.0,
        translate=0.10,
        scale=0.35,
        fliplr=0.5,
        mosaic=0.8,
        erasing=0.25,
        patience=12,
        cos_lr=True,
        workers=4,
    )

    best_pt = Path(results.save_dir) / "weights" / "best.pt"
    print(f"[TRAIN DONE] Best checkpoint: {best_pt}")

    if args.export_onnx and best_pt.is_file():
        best_model = YOLO(str(best_pt))
        onnx_path = best_model.export(
            format="onnx",
            imgsz=args.imgsz,
            simplify=True,
            opset=17,
            dynamic=False,
        )
        print(f"[ONNX EXPORTED] Copy this file into backend/models/yolo11n.onnx: {onnx_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

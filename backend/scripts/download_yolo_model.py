"""Download and export YOLO11n or YOLO11s ONNX model into backend/models/ for CPU inference.

Usage:
    backend\\.venv\\Scripts\\python.exe backend/scripts/download_yolo_model.py --variant yolo11s
"""

import argparse
import shutil
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Download & export YOLO11 ONNX weights")
    parser.add_argument(
        "--variant",
        choices=["yolo11n", "yolo11s"],
        default="yolo11s",
        help="YOLO11 variant (yolo11n for 1GB VPS, yolo11s for higher accuracy on 2GB+ VPS)",
    )
    parser.add_argument(
        "--pose",
        action="store_true",
        help="Export optional yolo11n-pose.onnx for offline Fall Pose screening (Phase 8)",
    )
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument(
        "--models-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "models",
    )
    args = parser.parse_args()

    model_name = "yolo11n-pose" if args.pose else args.variant
    args.models_dir.mkdir(parents=True, exist_ok=True)
    dest_onnx = args.models_dir / f"{model_name}.onnx"
    if dest_onnx.is_file():
        print(f"[SKIP] {dest_onnx} already exists ({dest_onnx.stat().st_size / (1024*1024):.1f} MB)")
        return 0

    from ultralytics import YOLO

    pt_file = args.models_dir / f"{model_name}.pt"
    print(f"[LOAD] Downloading / loading {model_name}.pt ...")
    model = YOLO(str(pt_file))
    print(f"[ONNX] Exporting {model_name} to ONNX (imgsz={args.imgsz}) ...")
    exported = Path(model.export(format="onnx", imgsz=args.imgsz, simplify=True))
    if exported.resolve() != dest_onnx.resolve():
        shutil.move(str(exported), str(dest_onnx))
    print(f"[OK]   Saved {dest_onnx} ({dest_onnx.stat().st_size / (1024*1024):.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

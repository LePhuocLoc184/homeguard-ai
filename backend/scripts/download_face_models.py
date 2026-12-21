"""Download official OpenCV YuNet and SFace ONNX models for Phase 2 face recognition.

Usage:
    python backend/scripts/download_face_models.py
"""

import argparse
import sys
import urllib.request
from pathlib import Path

MODELS = {
    "face_detection_yunet_2023mar.onnx": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_detection_yunet/face_detection_yunet_2023mar.onnx"
    ),
    "face_recognition_sface_2021dec.onnx": (
        "https://github.com/opencv/opencv_zoo/raw/main/models/"
        "face_recognition_sface/face_recognition_sface_2021dec.onnx"
    ),
}


def download_file(url: str, dest: Path, force: bool = False) -> None:
    if dest.exists() and dest.stat().st_size > 0 and not force:
        print(f"[SKIP] {dest.name} already exists ({dest.stat().st_size / 1024:.1f} KB)")
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    print(f"[DOWN] Downloading {dest.name} ...")
    tmp_path = dest.with_suffix(".tmp")
    try:
        urllib.request.urlretrieve(url, tmp_path)
        tmp_path.replace(dest)
        print(f"[OK]   Saved {dest} ({dest.stat().st_size / 1024:.1f} KB)")
    except Exception as exc:
        tmp_path.unlink(missing_ok=True)
        print(f"[ERR]  Failed to download {dest.name}: {exc}", file=sys.stderr)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description="Download YuNet & SFace ONNX models")
    parser.add_argument(
        "--models-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "models",
        help="Target directory for ONNX models (default: backend/models)",
    )
    parser.add_argument("--force", action="store_true", help="Re-download existing files")
    args = parser.parse_args()

    for filename, url in MODELS.items():
        download_file(url, args.models_dir / filename, force=args.force)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

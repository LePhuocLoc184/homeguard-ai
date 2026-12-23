"""Standalone local camera simulator for HomeGuard AI (Phase 1 + Phase 2).

Supports sending snapshots from a local image file, a folder of images, or
a laptop webcam (with optional motion detection, heartbeat, and preview) to
HomeGuard AI via HTTP or FTP.
"""

import argparse
import ftplib
import io
import os
import platform
import sys
import time
from pathlib import Path
from typing import Iterable, Tuple

import requests

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def iter_folder_images(folder: Path) -> Iterable[Tuple[str, bytes]]:
    """Yield (filename, bytes) for every image in a folder."""
    if not folder.is_dir():
        raise FileNotFoundError(f"Folder not found: {folder}")
    files = sorted(
        p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS
    )
    if not files:
        raise RuntimeError(f"No images found in {folder}")
    for path in files:
        yield path.name, path.read_bytes()


def _open_webcam(index: int):
    import cv2

    if platform.system() == "Windows":
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW)
        if cap.isOpened():
            return cap
        cap.release()
    cap = cv2.VideoCapture(index)
    if not cap.isOpened():
        raise RuntimeError(f"Could not open webcam device index={index}")
    return cap


def run_webcam_loop(args: argparse.Namespace) -> None:
    """Stream from webcam with optional motion detection, heartbeat, and Space/q keys."""
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError(
            "opencv-python is required for --source webcam. Install via simulator/requirements.txt"
        ) from exc

    cap = _open_webcam(args.index)
    prev_gray = None
    last_motion_send = 0.0
    last_heartbeat = 0.0
    sent_count = 0

    print(
        f"[WEBCAM] Opened index={args.index} mode={args.mode} motion={args.motion} "
        f"cooldown={args.cooldown}s heartbeat={args.heartbeat}s preview={args.preview}"
    )
    if args.preview:
        print("[WEBCAM] Press SPACE to capture & send immediately, or 'q' to quit.")

    try:
        while args.limit <= 0 or sent_count < args.limit:
            ok, frame = cap.read()
            if not ok:
                print("[WARN] Failed to read frame from webcam", file=sys.stderr)
                time.sleep(0.2)
                continue

            now = time.time()
            should_send = False
            reason = ""

            if args.heartbeat > 0 and (now - last_heartbeat) >= args.heartbeat:
                should_send = True
                reason = "heartbeat"
                last_heartbeat = now

            if args.motion:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                gray = cv2.GaussianBlur(gray, (21, 21), 0)
                if prev_gray is not None:
                    diff = cv2.absdiff(prev_gray, gray)
                    thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)[1]
                    changed_ratio = float(cv2.countNonZero(thresh)) / float(thresh.size)
                    if (
                        changed_ratio >= args.motion_threshold
                        and (now - last_motion_send) >= args.cooldown
                    ):
                        should_send = True
                        reason = f"motion({changed_ratio:.3f})"
                        last_motion_send = now
                prev_gray = gray
            elif not args.preview and args.heartbeat <= 0:
                if (now - last_motion_send) >= args.interval:
                    should_send = True
                    reason = "interval"
                    last_motion_send = now

            if args.preview:
                display = frame.copy()
                cv2.putText(
                    display,
                    "SPACE: Snap | q: Quit",
                    (12, 28),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.7,
                    (0, 255, 0),
                    2,
                )
                cv2.imshow("HomeGuard Simulator", display)
                key = cv2.waitKey(30) & 0xFF
                if key == ord("q"):
                    break
                if key == 32:  # Space
                    should_send = True
                    reason = "manual-space"
            else:
                time.sleep(0.1)

            if should_send:
                ok_enc, buf = cv2.imencode(".jpg", frame)
                if not ok_enc:
                    continue
                sent_count += 1
                filename = f"webcam_{int(now)}_{sent_count}.jpg"
                print(f"[SEND #{sent_count}] trigger={reason} -> {filename}")
                if args.mode == "http":
                    send_via_http(args.url, args.camera_id, filename, buf.tobytes(), args.token)
                else:
                    send_via_ftp(
                        args.ftp_host,
                        args.ftp_port,
                        args.ftp_user,
                        args.ftp_pass,
                        filename,
                        buf.tobytes(),
                    )
    finally:
        cap.release()
        if args.preview:
            cv2.destroyAllWindows()


def send_via_http(
    base_url: str, camera_id: str, filename: str, data: bytes, token: str = ""
) -> None:
    """POST snapshot bytes to /api/ingest/{camera_id}."""
    endpoint = f"{base_url.rstrip('/')}/api/ingest/{camera_id}"
    headers = {"X-Camera-Token": token} if token else {}
    resp = requests.post(
        endpoint,
        headers=headers,
        files={"file": (filename, data, "image/jpeg")},
        data={"source": "simulator"},
        timeout=30,
    )
    if resp.status_code >= 400:
        print(f"[HTTP ERROR {resp.status_code}] {resp.text}")
        return
    payload = resp.json()
    ev = payload.get("event") or {}
    print(
        f"[HTTP OK] file={filename} status={payload.get('status')} "
        f"level={ev.get('alert_level')} persons={ev.get('person_count')} "
        f"faces={ev.get('matched_faces')} telegram={ev.get('telegram_sent')} "
        f"msg={payload.get('message')}"
    )


def send_via_ftp(
    host: str,
    port: int,
    username: str,
    password: str,
    filename: str,
    data: bytes,
) -> None:
    """Upload snapshot bytes to the HomeGuard AI FTP server."""
    with ftplib.FTP() as ftp:
        ftp.connect(host=host, port=port, timeout=15)
        ftp.login(user=username, passwd=password)
        ftp.storbinary(f"STOR {filename}", io.BytesIO(data))
    print(f"[FTP OK] Uploaded {filename} as user={username} to {host}:{port}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="HomeGuard AI Local Camera Simulator")
    parser.add_argument("--mode", choices=["http", "ftp"], default="http")
    parser.add_argument("--source", choices=["file", "folder", "webcam"], required=True)
    parser.add_argument("--path", type=Path, help="Image file or folder path")
    parser.add_argument("--index", "--webcam-index", dest="index", type=int, default=0)
    parser.add_argument("--camera-id", required=True, help="Target camera ID")
    parser.add_argument("--token", default=os.getenv("CAMERA_TOKEN", ""), help="Optional X-Camera-Token header")
    parser.add_argument(
        "--url",
        default=os.getenv("HOMEGUARD_URL", "http://localhost:8000"),
        help="Server base URL for HTTP mode",
    )
    parser.add_argument("--ftp-host", default=os.getenv("FTP_HOST", "localhost"))
    parser.add_argument("--ftp-port", type=int, default=int(os.getenv("FTP_PORT", "2121")))
    parser.add_argument("--ftp-user", default=os.getenv("FTP_USER", ""))
    parser.add_argument("--ftp-pass", default=os.getenv("FTP_PASS", ""))
    parser.add_argument("--interval", type=float, default=3.0, help="Seconds between sends")
    parser.add_argument("--motion", action="store_true", help="Enable pixel-diff motion gate in webcam mode")
    parser.add_argument("--motion-threshold", type=float, default=0.02, help="Changed pixel ratio (0.01-0.2)")
    parser.add_argument("--cooldown", type=float, default=5.0, help="Cooldown seconds between motion sends")
    parser.add_argument("--heartbeat", type=float, default=0.0, help="Periodic heartbeat seconds (0=off)")
    parser.add_argument("--preview", action="store_true", help="Show OpenCV preview window (Space=snap, q=quit)")
    parser.add_argument("--limit", type=int, default=0, help="Max frames for webcam mode (0=unlimited)")
    return parser.parse_args()


def main() -> int:
    args = parse_args()

    if args.mode == "ftp" and (not args.ftp_user or not args.ftp_pass):
        print("Error: --ftp-user and --ftp-pass are required for FTP mode.", file=sys.stderr)
        return 1

    if args.source == "webcam":
        run_webcam_loop(args)
        return 0

    if args.source == "file":
        if not args.path or not args.path.is_file():
            print("Error: --path must point to an existing image file.", file=sys.stderr)
            return 1
        stream = [(args.path.name, args.path.read_bytes())]
    else:
        if not args.path:
            print("Error: --path must point to an image directory.", file=sys.stderr)
            return 1
        stream = iter_folder_images(args.path)

    for idx, (filename, data) in enumerate(stream):
        if idx > 0 and args.interval > 0:
            time.sleep(args.interval)
        if args.mode == "http":
            send_via_http(args.url, args.camera_id, filename, data, args.token)
        else:
            send_via_ftp(
                args.ftp_host,
                args.ftp_port,
                args.ftp_user,
                args.ftp_pass,
                filename,
                data,
            )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

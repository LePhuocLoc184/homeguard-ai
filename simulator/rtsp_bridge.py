"""Lightweight RTSP / ONVIF / Snapshot Bridge for cameras without FTP upload (e.g. EZVIZ, Tapo, Imou, ESP32-CAM).

Runs standalone on LAN PC/Raspberry Pi or as an optional Docker Compose `bridge` profile.
- Uses OpenCV TCP RTSP transport (`OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp"`) or HTTP snapshot polling.
- Performs local 160x90 grayscale frame-diff motion gating so idle frames are NOT sent to Cloud AI.
- Sends periodic heartbeat frames (`heartbeat_seconds`, default 120s) and uses exponential backoff on reconnect.
- Never prints RTSP credentials or camera ingest tokens to stdout/logs.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import signal
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any, Dict, Optional

os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp|stimeout;10000000")

import cv2
import numpy as np

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("rtsp-bridge")

_STOP_EVENT = threading.Event()
_CREDENTIAL_URL_RE = re.compile(r"(rtsp|rtsps|http|https)://([^/@:\s]+):([^/@\s]+)@", re.IGNORECASE)


def mask_url(url: str) -> str:
    """Redact username:password inside RTSP/HTTP URLs before logging."""
    return _CREDENTIAL_URL_RE.sub(r"\1://***:***@", url or "")


def _build_multipart(image_bytes: bytes, filename: str, source: str) -> tuple[bytes, str]:
    boundary = f"----HomeGuardBridge{uuid.uuid4().hex}"
    parts = [
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="source"\r\n\r\n{source}\r\n'.encode("utf-8"),
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: image/jpeg\r\n\r\n".encode("utf-8"),
        image_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def post_snapshot(
    server_url: str,
    camera_id: str,
    token: str,
    image_bytes: bytes,
    source: str = "rtsp",
) -> tuple[int, str]:
    url = f"{server_url.rstrip('/')}/api/ingest/{camera_id}"
    body, content_type = _build_multipart(image_bytes, f"{camera_id}_bridge.jpg", source)
    headers = {
        "Content-Type": content_type,
        "Content-Length": str(len(body)),
    }
    if token:
        headers["X-Camera-Token"] = token
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.status, resp.read().decode("utf-8", errors="ignore")[:240]
    except urllib.error.HTTPError as exc:
        err_text = exc.read().decode("utf-8", errors="ignore")[:200]
        return exc.code, err_text
    except Exception as exc:
        return 0, str(exc)


def _compute_tiny_gray(frame: np.ndarray) -> np.ndarray:
    small = cv2.resize(frame, (160, 90), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (5, 5), 0)


def _diff_percent(prev_gray: Optional[np.ndarray], curr_gray: np.ndarray) -> float:
    if prev_gray is None:
        return 100.0
    delta = cv2.absdiff(prev_gray, curr_gray)
    changed = np.count_nonzero(delta > 22)
    return (changed * 100.0) / float(curr_gray.size)


def _resolve_secret(cfg: Dict[str, Any], env_key: str, direct_key: str) -> str:
    env_name = str(cfg.get(env_key) or "").strip()
    if env_name:
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    return str(cfg.get(direct_key) or "").strip()


def run_rtsp_worker(server_url: str, cam_cfg: Dict[str, Any]) -> None:
    cam_id = str(cam_cfg["camera_id"])
    mode = str(cam_cfg.get("mode", "rtsp")).lower()
    rtsp_url = _resolve_secret(cam_cfg, "rtsp_url_env", "rtsp_url")
    snap_url = _resolve_secret(cam_cfg, "snapshot_url_env", "snapshot_url")
    token = _resolve_secret(cam_cfg, "token_env", "ingest_token")
    diff_thresh = float(cam_cfg.get("diff_threshold_pct", 1.2))
    # Clamp continuous motion push cadence to >= 3.0s (default 4.0s) so falls/intruders are caught
    # promptly without flooding LAN bandwidth or backend ai_queue during continuous movement.
    cooldown_s = max(3.0, float(cam_cfg.get("cooldown_seconds", 4.0)))
    heartbeat_s = float(cam_cfg.get("heartbeat_seconds", 120.0))
    sample_ms = max(250, int(cam_cfg.get("sample_interval_ms", 600)))
    poll_s = max(1.0, float(cam_cfg.get("poll_seconds", 3.0)))

    if mode == "rtsp" and not rtsp_url:
        logger.warning("[%s] Missing RTSP URL env (%s); worker idle.", cam_id, cam_cfg.get("rtsp_url_env"))
        return
    if mode == "snapshot" and not snap_url:
        logger.warning("[%s] Missing Snapshot URL env (%s); worker idle.", cam_id, cam_cfg.get("snapshot_url_env"))
        return

    backoffs = [2, 5, 15, 30]
    err_idx = 0
    prev_gray: Optional[np.ndarray] = None
    last_sent_mono = 0.0

    while not _STOP_EVENT.is_set():
        if mode == "snapshot":
            try:
                req = urllib.request.Request(snap_url, method="GET")
                with urllib.request.urlopen(req, timeout=10) as resp:
                    raw_bytes = resp.read()
                arr = np.frombuffer(raw_bytes, dtype=np.uint8)
                frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                if frame is None:
                    raise RuntimeError("Invalid image decoded from snapshot URL")
                err_idx = 0
                now_m = time.monotonic()
                curr_gray = _compute_tiny_gray(frame)
                diff_pct = _diff_percent(prev_gray, curr_gray)
                prev_gray = curr_gray
                if (diff_pct >= diff_thresh and (now_m - last_sent_mono) >= cooldown_s) or (
                    (now_m - last_sent_mono) >= heartbeat_s
                ):
                    ok, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    if ok:
                        code, msg = post_snapshot(server_url, cam_id, token, enc.tobytes(), source="http")
                        last_sent_mono = now_m
                        logger.info("[%s] Snapshot push -> HTTP %s (diff=%.2f%%) %s", cam_id, code, diff_pct, msg)
                _STOP_EVENT.wait(poll_s)
            except Exception as exc:
                delay = backoffs[min(err_idx, len(backoffs) - 1)]
                err_idx += 1
                logger.warning("[%s] Snapshot error (%s): %s — retry in %ds", cam_id, mask_url(snap_url), exc, delay)
                _STOP_EVENT.wait(delay)
            continue

        # RTSP mode
        logger.info("[%s] Connecting RTSP stream: %s", cam_id, mask_url(rtsp_url))
        cap = cv2.VideoCapture(rtsp_url, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not cap.isOpened():
            delay = backoffs[min(err_idx, len(backoffs) - 1)]
            err_idx += 1
            logger.warning("[%s] Cannot open RTSP (%s) — retry in %ds", cam_id, mask_url(rtsp_url), delay)
            cap.release()
            _STOP_EVENT.wait(delay)
            continue

        err_idx = 0
        logger.info("[%s] RTSP connected (TCP).", cam_id)
        try:
            while not _STOP_EVENT.is_set():
                ok_read, frame = cap.read()
                if not ok_read or frame is None:
                    raise RuntimeError("RTSP stream interrupted / EOF")
                now_m = time.monotonic()
                curr_gray = _compute_tiny_gray(frame)
                diff_pct = _diff_percent(prev_gray, curr_gray)
                prev_gray = curr_gray

                motion_hit = diff_pct >= diff_thresh and (now_m - last_sent_mono) >= cooldown_s
                heartbeat_hit = (now_m - last_sent_mono) >= heartbeat_s
                if motion_hit or heartbeat_hit:
                    ok_enc, enc = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
                    if ok_enc:
                        code, msg = post_snapshot(server_url, cam_id, token, enc.tobytes(), source="rtsp")
                        last_sent_mono = now_m
                        kind = "motion" if motion_hit else "heartbeat"
                        logger.info("[%s] %s push -> HTTP %s (diff=%.2f%%) %s", cam_id, kind, code, diff_pct, msg)

                _STOP_EVENT.wait(sample_ms / 1000.0)
        except Exception as exc:
            delay = backoffs[min(err_idx, len(backoffs) - 1)]
            err_idx += 1
            logger.warning("[%s] RTSP disconnected: %s — reconnecting in %ds", cam_id, exc, delay)
            _STOP_EVENT.wait(delay)
        finally:
            cap.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="HomeGuard AI Lightweight RTSP/Snapshot Bridge")
    parser.add_argument(
        "--config",
        default=str(Path(__file__).with_name("rtsp_cameras.json")),
        help="Path to JSON bridge config file",
    )
    parser.add_argument("--server", default="", help="Override server_url")
    parser.add_argument("--rtsp-url", default="", help="Single-camera quick RTSP URL (reads from --camera-id)")
    parser.add_argument("--camera-id", default="", help="Camera ID for single-camera CLI run")
    parser.add_argument("--token-env", default="", help="Env var name containing X-Camera-Token")
    args = parser.parse_args()

    def _on_sig(_signum, _frame):
        logger.info("Stopping RTSP Bridge...")
        _STOP_EVENT.set()

    signal.signal(signal.SIGINT, _on_sig)
    signal.signal(signal.SIGTERM, _on_sig)

    if args.rtsp_url and args.camera_id:
        server = args.server or os.environ.get("HOMEGUARD_SERVER_URL", "http://localhost:8000")
        cam_cfg = {
            "camera_id": args.camera_id,
            "mode": "rtsp",
            "rtsp_url": args.rtsp_url,
            "token_env": args.token_env,
        }
        run_rtsp_worker(server, cam_cfg)
        return 0

    cfg_path = Path(args.config)
    if not cfg_path.is_file():
        logger.error("Bridge config not found: %s (copy rtsp_cameras.example.json -> rtsp_cameras.json)", cfg_path)
        return 1

    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    server = args.server or str(cfg.get("server_url") or os.environ.get("HOMEGUARD_SERVER_URL", "http://localhost:8000"))
    cams = [c for c in cfg.get("cameras", []) if c.get("enabled", True)]
    if not cams:
        logger.warning("No enabled cameras in %s", cfg_path)
        return 0

    threads: list[threading.Thread] = []
    for c in cams:
        t = threading.Thread(
            target=run_rtsp_worker,
            args=(server, c),
            name=f"bridge-{c.get('camera_id', 'cam')}",
            daemon=True,
        )
        t.start()
        threads.append(t)

    logger.info("RTSP Bridge started with %d camera worker(s) -> %s", len(threads), server)
    while not _STOP_EVENT.is_set():
        _STOP_EVENT.wait(1.0)
    for t in threads:
        t.join(timeout=3.0)
    return 0


if __name__ == "__main__":
    sys.exit(main())

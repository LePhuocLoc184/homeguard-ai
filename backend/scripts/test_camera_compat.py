"""Integration tests for Universal Camera Compatibility & Hardened Ingestion.

Runs cleanly inside the running `homeguard-ai` container or against PostgreSQL/SQLite DB:
  docker compose exec -T homeguard python backend/scripts/test_camera_compat.py
"""

from __future__ import annotations

import ftplib
import io
import os
import sys
import tempfile
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database import db_session, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Camera, Event, IpLockout  # noqa: E402
from app.schemas import CameraCreate  # noqa: E402
from app.services import camera_service  # noqa: E402
from app.services.crypto_service import decrypt_secret  # noqa: E402


def _make_jpeg_bytes(width: int = 320, height: int = 240, orientation: int = 1) -> bytes:
    img = Image.new("RGB", (width, height), (35, 55, 80))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 30, 140, 180], fill=(220, 180, 120))
    buf = io.BytesIO()
    exif = img.getexif()
    if orientation != 1:
        exif[274] = orientation
    img.save(buf, format="JPEG", quality=88, exif=exif)
    return buf.getvalue()


def _make_bmp_bytes(width: int = 200, height: int = 150) -> bytes:
    img = Image.new("RGB", (width, height), (70, 90, 60))
    buf = io.BytesIO()
    img.save(buf, format="BMP")
    return buf.getvalue()


def _ftp_mkd_chdir(ftp: ftplib.FTP, nested_parts: list[str]) -> None:
    for part in nested_parts:
        try:
            ftp.cwd(part)
        except ftplib.error_perm:
            ftp.mkd(part)
            ftp.cwd(part)


def main() -> int:
    init_db()
    settings = get_settings()

    suffix = uuid.uuid4().hex[:6]
    cam1_id = f"compat_cam1_{suffix}"
    cam2_id = f"compat_cam2_{suffix}"

    with db_session() as db:
        cam1 = camera_service.create_camera(
            db,
            CameraCreate(
                id=cam1_id,
                name=f"Compat Cam 1 {suffix}",
                frame_diff_enabled=False,
                min_ingest_interval_ms=0,
            ),
        )
        cam2 = camera_service.create_camera(
            db,
            CameraCreate(
                id=cam2_id,
                name=f"Compat Cam 2 {suffix}",
                frame_diff_enabled=False,
                min_ingest_interval_ms=0,
            ),
        )
        cam1_pw = decrypt_secret(cam1.ftp_password)
        cam1_tok = decrypt_secret(cam1.ingest_token)
        cam2_pw = decrypt_secret(cam2.ftp_password)
        assert cam1_pw.isalnum() and 12 <= len(cam1_pw) <= 16, f"Expected friendly FTP password, got {cam1_pw!r}"
        print("[PASS] 1. Friendly alphanumeric FTP password generated:", len(cam1_pw), "chars")

    client = TestClient(app)

    try:
        # 2. HTTP multipart with non-standard field name `"image"` + Bearer token
        r_multi = client.post(
            f"/api/ingest/{cam1_id}",
            headers={"Authorization": f"Bearer {cam1_tok}"},
            files={"image": ("Snapshot[1@0].JPG", _make_jpeg_bytes(orientation=6), "image/jpeg")},
            data={"source": "http", "force_analyze": "true"},
        )
        assert r_multi.status_code == 200, f"Multipart 'image' failed: {r_multi.status_code} {r_multi.text}"
        print("[PASS] 2. HTTP multipart field='image' + Bearer auth + EXIF Orientation 6 transposed")

        # Verify transposed image is saved upright (width=240, height=320 after 90-deg EXIF 6)
        with db_session() as db:
            ev_latest = (
                db.query(Event)
                .filter(Event.camera_id == cam1_id)
                .order_by(Event.id.desc())
                .first()
            )
            assert ev_latest is not None
            with Image.open(ev_latest.raw_image_path) as saved_img:
                assert saved_img.size == (240, 320), f"Expected EXIF rotated (240, 320), got {saved_img.size}"

        # 3. HTTP raw binary image/jpeg + BMP conversion
        r_bin = client.post(
            f"/api/ingest/{cam1_id}?source=http&force_analyze=true",
            headers={
                "X-Camera-Token": cam1_tok,
                "Content-Type": "image/jpeg",
            },
            content=_make_jpeg_bytes(320, 240),
        )
        assert r_bin.status_code == 200, f"Raw binary JPEG failed: {r_bin.status_code} {r_bin.text}"

        r_bmp = client.post(
            f"/api/ingest/{cam1_id}?force_analyze=true",
            headers={"X-Camera-Token": cam1_tok},
            files={"snapshot": ("cam_frame.BMP", _make_bmp_bytes(), "image/bmp")},
        )
        assert r_bmp.status_code == 200, f"BMP upload failed: {r_bmp.status_code} {r_bmp.text}"
        print("[PASS] 3. HTTP raw binary JPEG + snapshot='*.BMP' normalized cleanly")

        # 4. Truncated/corrupt JPEG gracefully rejected (400, never 500) + counter incremented
        truncated_jpg = _make_jpeg_bytes()[:120]
        r_bad = client.post(
            f"/api/ingest/{cam1_id}",
            headers={"X-Camera-Token": cam1_tok},
            files={"pic": ("broken.jpg", truncated_jpg, "image/jpeg")},
        )
        assert r_bad.status_code in (400, 422), f"Expected 400/422 for corrupt JPEG, got {r_bad.status_code}"
        with db_session() as db:
            c1 = db.query(Camera).filter(Camera.id == cam1_id).first()
            assert int(c1.rejected_corrupt_count or 0) >= 1, "rejected_corrupt_count did not increment"
            assert c1.last_ingest_status == "corrupt_image"
        print("[PASS] 4. Truncated/corrupt JPEG rejected gracefully + telemetry updated")

        # 5. Embedded FTP tests (connect only if local FTP server is listening in this process/container)
        ftp_port = settings.ftp_port
        try:
            with ftplib.FTP() as ftp:
                ftp.connect("127.0.0.1", ftp_port, timeout=5)
                ftp.login(cam1_id, cam1_pw)
                ftp.set_pasv(True)
                # 5a. Dahua/Hikvision nested directories + special chars
                _ftp_mkd_chdir(ftp, ["2026-12-25", "001", "jpg", "07", "30"])
                jpg_bytes = _make_jpeg_bytes()
                ftp.storbinary("STOR 12[M][0@0][0].JPG", io.BytesIO(jpg_bytes))
                # 5b. .txt FTP test file
                ftp.storbinary("STOR ftp_test.txt", io.BytesIO(b"Dahua FTP test ok"))
                # 5c. Non-image .dav + 0-byte file
                ftp.storbinary("STOR clip.dav", io.BytesIO(b"FAKEVIDEO"))
                ftp.storbinary("STOR empty.jpg", io.BytesIO(b""))
            # Verify FTP server processed test & non-image files cleanly
            import time
            time.sleep(1.0)
            with db_session() as db:
                c1 = db.query(Camera).filter(Camera.id == cam1_id).first()
                assert int(c1.ignored_non_image_count or 0) >= 2, (
                    f"Expected ignored_non_image_count >= 2, got {c1.ignored_non_image_count}"
                )
                assert c1.last_connection_test_at is not None
            print("[PASS] 5. Live FTP nested path, special chars, .txt test, .dav & 0-byte handling OK")

            # 6. FTP Lockout isolation per (IP, username)
            for _ in range(settings.ftp_max_failed_attempts + 1):
                try:
                    with ftplib.FTP() as bad_ftp:
                        bad_ftp.connect("127.0.0.1", ftp_port, timeout=4)
                        bad_ftp.login(cam1_id, "WRONG_PASS_1234")
                except ftplib.error_perm:
                    pass
            # cam2 on same 127.0.0.1 IP MUST still succeed!
            with ftplib.FTP() as good_ftp:
                good_ftp.connect("127.0.0.1", ftp_port, timeout=5)
                good_ftp.login(cam2_id, cam2_pw)
            print("[PASS] 6. FTP lockout isolated per (IP, username) — cam2 unaffected on same IP")
        except OSError as exc:
            print(f"[INFO] Embedded FTP socket not running inside test runner ({exc}); testing DB/handler directly.")
            from app.services.ftp_server import SQLiteCameraAuthorizer, _handle_received_ftp_file

            class _FakeHandler:
                remote_ip = "127.0.0.99"

            auth = SQLiteCameraAuthorizer(settings.ftp_root_dir)
            for _ in range(settings.ftp_max_failed_attempts + 1):
                try:
                    auth.validate_authentication(cam1_id, "WRONG_PASS", _FakeHandler())
                except Exception:
                    pass
            # cam2 on exact same IP MUST still authenticate!
            auth.validate_authentication(cam2_id, cam2_pw, _FakeHandler())

            with tempfile.TemporaryDirectory() as tmpd:
                nested = Path(tmpd) / "2026-12-25" / "001"
                nested.mkdir(parents=True, exist_ok=True)
                p_txt = nested / "test.txt"
                p_txt.write_text("ok", encoding="utf-8")
                _handle_received_ftp_file(cam1_id, str(p_txt))
                with db_session() as db:
                    c1 = db.query(Camera).filter(Camera.id == cam1_id).first()
                    assert c1.last_ingest_status == "ftp_test_ok"

                p_dav = nested / "clip.dav"
                p_dav.write_bytes(b"video")
                _handle_received_ftp_file(cam1_id, str(p_dav))

                p_zero = nested / "zero.jpg"
                p_zero.write_bytes(b"")
                _handle_received_ftp_file(cam1_id, str(p_zero))

                p_jpg = nested / "12[M][0@0][0].JPG"
                p_jpg.write_bytes(_make_jpeg_bytes())
                _handle_received_ftp_file(cam1_id, str(p_jpg))
                with db_session() as db:
                    c1 = db.query(Camera).filter(Camera.id == cam1_id).first()
                    assert int(c1.ignored_non_image_count or 0) >= 2
                    assert c1.last_ingest_status == "ok"
            print("[PASS] 5-6. Direct FTP authorizer isolation + nested/non-image/.txt handler verified")

    finally:
        # Clean up test cameras, events, storage artifacts & lockouts
        with db_session() as db:
            db.query(IpLockout).filter(
                IpLockout.username_key.in_([cam1_id.lower(), cam2_id.lower()])
            ).delete(synchronize_session=False)
            for cid in (cam1_id, cam2_id):
                cam = db.query(Camera).filter(Camera.id == cid).first()
                if cam is not None:
                    db.delete(cam)
            db.commit()
        import shutil
        for cid in (cam1_id, cam2_id):
            shutil.rmtree(settings.snapshots_dir / cid, ignore_errors=True)
            shutil.rmtree(settings.ftp_root_dir / cid, ignore_errors=True)

    print("ALL CAMERA COMPATIBILITY CHECKS PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

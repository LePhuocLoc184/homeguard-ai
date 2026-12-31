"""Deep regression & edge-case test suite for HomeGuard AI (isolated SQLite temp DB).

Run:
    backend\\.venv\\Scripts\\python.exe backend\\scripts\\test_deep_regression.py
"""

import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai_pipeline.interfaces import DetectionBox, PipelineResult
from app.ai_pipeline.tamper_detector import compute_tiny_gray, detect_tamper
from app.config import get_settings
from app.database import Base, get_db
from app.main import app
from app.models import AuditLog, Camera, Event, Notification, SystemState, User
from app.services.auth_service import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    hash_password,
    record_audit,
    verify_audit_chain,
)
from app.services.cache_service import get_hot_cache
from app.services.event_service import (
    acknowledge_incident,
    list_incidents,
)
from app.services.ingestion_service import process_snapshot_bytes
from app.services.rule_engine import (
    evaluate_alert,
    evaluate_camera_schedule,
    get_mode_profile,
)
from app.services.scheduler_service import evaluate_schedules_once
from app.services.security_utils import validate_outbound_url, validate_push_endpoint


def _encode_jpg(color=(180, 140, 90)) -> bytes:
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    cv2.rectangle(img, (20, 20), (300, 220), color, -1)
    cv2.line(img, (20, 20), (300, 220), (255, 255, 255), 3)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _make_isolated_env():
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    db_file = root / "deep_reg.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    storage_dir = root / "storage"
    snapshots_dir = storage_dir / "snapshots"
    storage_dir.mkdir(parents=True, exist_ok=True)
    snapshots_dir.mkdir(parents=True, exist_ok=True)

    settings = get_settings()
    orig_storage = settings.storage_dir
    orig_cookie_secure = settings.cookie_secure
    settings.storage_dir = storage_dir
    settings.cookie_secure = False

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    return tmp, engine, SessionLocal, settings, (orig_storage, orig_cookie_secure), storage_dir


def _cleanup_isolated_env(tmp, engine, settings, orig_tuple) -> None:
    orig_storage, orig_cookie_secure = orig_tuple
    app.dependency_overrides.clear()
    settings.storage_dir = orig_storage
    settings.cookie_secure = orig_cookie_secure
    try:
        engine.dispose()
    except Exception:
        pass
    tmp.cleanup()


def test_group_1_rbac_csrf_sudo_session() -> None:
    tmp, _eng, SessionLocal, settings, orig_storage, _sd = _make_isolated_env()
    try:
        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away", updated_by="test"))
            db.add(
                User(
                    username="admin1",
                    password_hash=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=True,
                )
            )
            db.add(
                User(
                    username="viewer1",
                    password_hash=hash_password("ViewerPass123!"),
                    role="viewer",
                    is_active=True,
                )
            )
            db.add(
                Camera(
                    id="cam_rbac",
                    name="Cam RBAC",
                    ftp_username="u_rbac",
                    ftp_password="enc_dummy_password",
                    ingest_token="enc_dummy_token",
                    is_active=True,
                )
            )
            db.commit()

        client = TestClient(app)

        # 1. Viewer blocked from admin routes
        r_v = client.post(
            "/api/auth/login",
            json={"username": "viewer1", "password": "ViewerPass123!"},
        )
        assert r_v.status_code == 200, r_v.text
        v_csrf = client.cookies.get(CSRF_COOKIE_NAME)
        r_adm_u = client.get("/api/admin/users")
        assert r_adm_u.status_code == 403, f"Expected 403, got {r_adm_u.status_code}: {r_adm_u.text}"
        assert client.get("/api/admin/system-health").status_code == 403
        assert (
            client.post(
                "/api/cameras",
                json={"id": "c_new", "name": "New"},
                headers={"X-CSRF-Token": v_csrf or ""},
            ).status_code
            == 403
        )

        # 2. Admin login + CSRF Double-Submit check
        client.cookies.clear()
        r_a = client.post(
            "/api/auth/login",
            json={"username": "admin1", "password": "AdminPass123!"},
        )
        assert r_a.status_code == 200
        a_csrf = client.cookies.get(CSRF_COOKIE_NAME)
        old_session_cookie = client.cookies.get(SESSION_COOKIE_NAME)
        assert old_session_cookie

        # Missing CSRF header -> 403
        r_nocsrf = client.put("/api/system/mode", json={"house_mode": "night"})
        assert r_nocsrf.status_code == 403

        # Valid CSRF header -> 200
        r_ok = client.put(
            "/api/system/mode",
            json={"house_mode": "night"},
            headers={"X-CSRF-Token": a_csrf or ""},
        )
        assert r_ok.status_code == 200

        # 3. Sudo 428 guard on rotate-credentials
        r_sudo_req = client.post(
            "/api/cameras/cam_rbac/rotate-credentials",
            headers={"X-CSRF-Token": a_csrf or ""},
        )
        assert r_sudo_req.status_code == 428

        r_reauth = client.post(
            "/api/auth/reauth",
            json={"password": "AdminPass123!"},
            headers={"X-CSRF-Token": a_csrf or ""},
        )
        assert r_reauth.status_code == 200

        r_rot = client.post(
            "/api/cameras/cam_rbac/rotate-credentials",
            headers={"X-CSRF-Token": a_csrf or ""},
        )
        assert r_rot.status_code == 200

        # 4. Change password must invalidate OLD session cookie
        r_chpw = client.post(
            "/api/auth/change-password",
            json={
                "current_password": "AdminPass123!",
                "new_password": "AdminPass456!",
            },
            headers={"X-CSRF-Token": a_csrf or ""},
        )
        assert r_chpw.status_code == 200

        old_client = TestClient(app)
        old_client.cookies.set(SESSION_COOKIE_NAME, old_session_cookie)
        assert old_client.get("/api/cameras").status_code == 401
    finally:
        _cleanup_isolated_env(tmp, _eng, settings, orig_storage)


def test_group_2_idor_path_traversal_ssrf() -> None:
    tmp, _eng, SessionLocal, settings, orig_storage, _sd = _make_isolated_env()
    try:
        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away", updated_by="test"))
            db.add(
                User(
                    username="admin2",
                    password_hash=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=True,
                )
            )
            db.add(
                Camera(
                    id="cam_alpha",
                    name="Cổng chung",
                    ftp_username="u_a",
                    ftp_password="p_a",
                    ingest_token="t_a",
                    is_active=True,
                )
            )
            db.add(
                Camera(
                    id="cam_beta",
                    name="Cổng chung",
                    ftp_username="u_b",
                    ftp_password="p_b",
                    ingest_token="t_b",
                    is_active=True,
                )
            )
            db.commit()

        client = TestClient(app)
        client.post(
            "/api/auth/login",
            json={"username": "admin2", "password": "AdminPass123!"},
        )
        csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""

        # Duplicate camera name: patching cam_alpha must not alter cam_beta
        r_patch = client.patch(
            "/api/cameras/cam_alpha",
            json={"location": "Zone A Only"},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_patch.status_code == 200, f"Expected 200, got {r_patch.status_code}: {r_patch.text}"
        with SessionLocal() as db:
            cam_b = db.query(Camera).filter(Camera.id == "cam_beta").first()
            assert cam_b is not None and (cam_b.location or "") != "Zone A Only"

        # Path traversal on media endpoints
        for bad_path in [
            "/api/media/../../.env",
            "/api/media/%2e%2e/%2e%2e/.env",
            "/storage/%2e%2e/.env",
        ]:
            resp = client.get(bad_path)
            if resp.status_code == 200:
                # httpx normalizes `..` client-side so SPA catch-all may return index.html (never .env)
                assert "text/html" in (resp.headers.get("content-type") or ""), bad_path
                assert "AUTH_SECRET_KEY" not in resp.text and "DATABASE_URL" not in resp.text
            else:
                assert resp.status_code in (400, 403, 404), f"Unexpected {resp.status_code} for {bad_path}"

        # SSRF on outbound webhook/LLM & Web Push
        for bad_url in [
            "http://169.254.169.254/latest/meta-data/",
            "http://127.0.0.1:8000/api/health",
            "file:///etc/passwd",
        ]:
            try:
                validate_outbound_url(bad_url, allow_local_http=False)
                raise AssertionError(f"SSRF url should be blocked: {bad_url}")
            except ValueError:
                pass

        for bad_push in [
            "https://evilpush.apple.com/3/device/abc",
            "https://10.0.0.5/push",
            "https://[::ffff:127.0.0.1]/push",
        ]:
            try:
                validate_push_endpoint(bad_push, resolve_dns=False)
                raise AssertionError(f"Push SSRF should be blocked: {bad_push}")
            except ValueError:
                pass
    finally:
        _cleanup_isolated_env(tmp, _eng, settings, orig_storage)


def test_group_3_business_logic_modes_incidents_tamper_storm_tz() -> None:
    tmp, _eng, SessionLocal, settings, orig_storage, _sd = _make_isolated_env()
    try:
        now = datetime.now(timezone.utc)
        cam = Camera(
            id="cam_logic",
            name="Cổng chính",
            ftp_username="u_l",
            ftp_password="p_l",
            cooldown_seconds=60,
            min_ingest_interval_ms=5000,
            last_alert_at=now - timedelta(seconds=120),
        )
        state = SystemState(id=1, house_mode="away")

        # 5 house modes evaluation
        assert evaluate_alert("home", 1, cam, now)[0] == "GREEN"
        assert evaluate_alert("away", 1, cam, now)[0] == "RED"
        assert evaluate_alert("night", 1, cam, now)[0] == "YELLOW"
        assert evaluate_alert("guest", 1, cam, now)[0] == "YELLOW"
        assert evaluate_alert("vacation", 1, cam, now)[0] == "RED"
        assert evaluate_alert("home", 1, cam, now, zone_priority_override="RED")[0] == "RED"

        # VN +07:00 across-midnight schedule (22:00 -> 06:00)
        sched_json = json.dumps([{"name": "Đêm", "start": "22:00", "end": "06:00", "enabled": True}])
        # 16:00 UTC = 23:00 VN (+07:00) -> inside window
        m_night = evaluate_camera_schedule(sched_json, datetime(2026, 12, 30, 16, 0, tzinfo=timezone.utc))
        assert m_night.rule_name == "Đêm"
        # 02:00 UTC = 09:00 VN (+07:00) -> outside window
        m_day = evaluate_camera_schedule(sched_json, datetime(2026, 12, 30, 2, 0, tzinfo=timezone.utc))
        assert m_day.rule_name is None

        # Tamper detection (black frame streak >= 2)
        black = np.zeros((240, 320, 3), dtype=np.uint8)
        gray_small = compute_tiny_gray(black)
        t_res = detect_tamper(black, gray_small, baseline_sharpness=120.0, ref_edge_map=None, occluded_streak=0)
        t_res2 = detect_tamper(
            black, gray_small, baseline_sharpness=120.0, ref_edge_map=None, occluded_streak=t_res.occluded_streak
        )
        assert "tamper_occluded" in t_res2.flags

        # Incident correlation (5-minute window) & ack + Panic SOS & clear + Storm Rate Limit
        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away", updated_by="test"))
            db.add(
                User(
                    username="admin3",
                    password_hash=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=True,
                )
            )
            db.add(cam)
            db.add(
                Camera(
                    id="cam_other",
                    name="Sân sau",
                    ftp_username="u_other",
                    ftp_password="p_other",
                    cooldown_seconds=0,
                    min_ingest_interval_ms=0,
                    is_active=True,
                )
            )
            db.commit()

            # Incident correlation (5-minute window via ingestion_service) + Storm rate limit
            fake_pipe = PipelineResult(
                detections=[DetectionBox(label="person", confidence=0.9, bbox=[10, 10, 80, 180])],
                person_count=1,
                annotated_image_path=_sd / "dummy_ann.jpg",
            )
            jpg_bytes = _encode_jpg()
            with patch("app.services.ingestion_service.get_ai_pipeline") as mock_pipe:
                mock_pipe.return_value.run.return_value = fake_pipe
                st1, _msg1, e1 = process_snapshot_bytes(db, "cam_logic", jpg_bytes, "f1.jpg", source="http")
                assert e1 is not None and e1.incident_id, f"First event missing incident_id (st={st1})"

                # Rapid 2nd frame on cam_logic triggers storm rate limit (<5000ms)
                st2, _msg2, _e2 = process_snapshot_bytes(db, "cam_logic", jpg_bytes, "f2.jpg", source="http")
                assert st2 == "rate_limited", f"Expected rate_limited, got {st2}"
                cam_ref = db.query(Camera).filter(Camera.id == "cam_logic").first()
                assert (cam_ref.dropped_rate_limit_count or 0) >= 1

                # Frame on cam_other within 5m must correlate into same incident_id
                st3, _msg3, e3 = process_snapshot_bytes(db, "cam_other", jpg_bytes, "f3.jpg", source="http")
                assert e3 is not None and e3.incident_id == e1.incident_id, (
                    f"Expected correlated incident_id {e1.incident_id}, got {getattr(e3, 'incident_id', None)} (st={st3})"
                )

            groups = list_incidents(db, limit=10)
            assert any(g.incident_id == e1.incident_id and g.event_count == 2 for g in groups)
            assert acknowledge_incident(db, e1.incident_id, "admin3") == 2
            db.commit()

        # Panic SOS + Clear & Exit Delay via API
        client = TestClient(app)
        client.post("/api/auth/login", json={"username": "admin3", "password": "AdminPass123!"})
        csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""

        r_panic = client.post("/api/system/panic", json={"note": "Test SOS"}, headers={"X-CSRF-Token": csrf})
        assert r_panic.status_code == 200
        r_clear = client.post("/api/system/panic/clear", headers={"X-CSRF-Token": csrf})
        assert r_clear.status_code == 200
        assert client.get("/api/system/status").json()["panic_active_until"] is None

        r_delay = client.put(
            "/api/system/mode",
            json={"house_mode": "vacation", "delay_seconds": 30},
            headers={"X-CSRF-Token": csrf},
        )
        assert r_delay.status_code == 200
        assert r_delay.json()["pending_house_mode"] == "vacation"
    finally:
        _cleanup_isolated_env(tmp, _eng, settings, orig_storage)


def test_group_4_audit_hash_chain_concurrency_and_tamper() -> None:
    tmp, _eng, SessionLocal, settings, orig_storage, _sd = _make_isolated_env()
    try:
        errors = []

        write_lock = threading.Lock()

        def _worker(idx: int) -> None:
            try:
                for j in range(5):
                    with write_lock:
                        with SessionLocal() as db:
                            record_audit(
                                db,
                                action="reg_test",
                                username=f"user_{idx}",
                                role="admin",
                                target=f"t_{j}",
                                ip_address="127.0.0.1",
                                detail=f"w={idx},i={j}",
                            )
                            db.commit()
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors, f"Concurrent audit write errors: {errors}"

        with SessionLocal() as db:
            res_ok = verify_audit_chain(db)
            assert res_ok["valid"] is True and res_ok["total_count"] == 20, res_ok

            # Simulate tampering in temp DB
            first_row = db.query(AuditLog).order_by(AuditLog.id.asc()).first()
            assert first_row is not None
            db.execute(
                text("UPDATE audit_logs SET detail = 'TAMPERED_DATA' WHERE id = :rid"),
                {"rid": first_row.id},
            )
            db.commit()

            res_bad = verify_audit_chain(db)
            assert res_bad["valid"] is False, f"Tampered audit chain must fail verify: {res_bad}"
    finally:
        _cleanup_isolated_env(tmp, _eng, settings, orig_storage)


def test_group_5_cleanup_and_purge_security() -> None:
    tmp, _eng, SessionLocal, settings, orig_tuple, storage_dir = _make_isolated_env()
    try:
        now = datetime.now(timezone.utc)
        snap_unstarred = storage_dir / "snapshots" / "cam_cl" / "unstarred.jpg"
        snap_starred = storage_dir / "snapshots" / "cam_cl" / "starred.jpg"
        snap_unstarred.parent.mkdir(parents=True, exist_ok=True)
        jpg = _encode_jpg()
        snap_unstarred.write_bytes(jpg)
        snap_starred.write_bytes(jpg)

        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away", updated_by="test"))
            db.add(
                User(
                    username="admin5",
                    password_hash=hash_password("AdminPass123!"),
                    role="admin",
                    is_active=True,
                )
            )
            db.add(
                User(
                    username="viewer5",
                    password_hash=hash_password("ViewerPass123!"),
                    role="viewer",
                    is_active=True,
                )
            )
            db.add(
                Camera(
                    id="cam_cl",
                    name="Cam Cleanup",
                    ftp_username="u_cl",
                    ftp_password="p_cl",
                    is_active=True,
                )
            )
            db.add(
                Event(
                    camera_id="cam_cl",
                    created_at=now - timedelta(days=40),
                    house_mode="away",
                    alert_level="RED",
                    person_count=1,
                    is_starred=False,
                    raw_image_path=str(snap_unstarred),
                    annotated_image_path=str(snap_unstarred),
                )
            )
            db.add(
                Event(
                    camera_id="cam_cl",
                    created_at=now - timedelta(days=40),
                    house_mode="away",
                    alert_level="RED",
                    person_count=1,
                    is_starred=True,
                    raw_image_path=str(snap_starred),
                    annotated_image_path=str(snap_starred),
                )
            )
            db.add(
                Notification(
                    category="alert",
                    severity="red",
                    title="N1 Unread",
                    body="body",
                    is_read=False,
                    created_at=now - timedelta(days=10),
                )
            )
            db.add(
                Notification(
                    category="digest",
                    severity="info",
                    title="N2 Read",
                    body="body",
                    is_read=True,
                    created_at=now - timedelta(days=10),
                )
            )
            db.commit()

        # 1. Viewer blocked 403
        v_client = TestClient(app)
        v_client.post("/api/auth/login", json={"username": "viewer5", "password": "ViewerPass123!"})
        v_csrf = v_client.cookies.get(CSRF_COOKIE_NAME) or ""
        assert v_client.get("/api/admin/storage-summary").status_code == 403
        assert (
            v_client.post(
                "/api/events/purge",
                json={"mode": "all", "dry_run": True},
                headers={"X-CSRF-Token": v_csrf},
            ).status_code
            == 403
        )
        assert (
            v_client.post(
                "/api/notifications/clear",
                json={"mode": "read", "dry_run": True},
                headers={"X-CSRF-Token": v_csrf},
            ).status_code
            == 403
        )

        # 2. Admin storage-summary + dry_run preview
        a_client = TestClient(app)
        a_client.post("/api/auth/login", json={"username": "admin5", "password": "AdminPass123!"})
        a_csrf = a_client.cookies.get(CSRF_COOKIE_NAME) or ""

        r_sum = a_client.get("/api/admin/storage-summary")
        assert r_sum.status_code == 200, r_sum.text
        assert r_sum.json()["events_total"] == 2 and r_sum.json()["events_starred"] == 1

        # dry_run=True succeeds without Sudo and deletes 0 rows
        r_dry = a_client.post(
            "/api/events/purge",
            json={"mode": "older_than_days", "older_than_days": 30, "include_starred": False, "dry_run": True},
            headers={"X-CSRF-Token": a_csrf},
        )
        assert r_dry.status_code == 200 and r_dry.json()["matched_events"] == 1
        assert snap_unstarred.exists() and snap_starred.exists()

        # dry_run=False without Sudo -> 428
        r_nosudo = a_client.post(
            "/api/events/purge",
            json={"mode": "older_than_days", "older_than_days": 30, "include_starred": False, "dry_run": False},
            headers={"X-CSRF-Token": a_csrf},
        )
        assert r_nosudo.status_code == 428

        # Reauth Sudo -> purge preserves starred event and unlinks only unstarred file
        assert (
            a_client.post(
                "/api/auth/reauth",
                json={"password": "AdminPass123!"},
                headers={"X-CSRF-Token": a_csrf},
            ).status_code
            == 200
        )
        r_purge = a_client.post(
            "/api/events/purge",
            json={"mode": "older_than_days", "older_than_days": 30, "include_starred": False, "dry_run": False},
            headers={"X-CSRF-Token": a_csrf},
        )
        assert r_purge.status_code == 200, r_purge.text
        pj = r_purge.json()
        assert pj["deleted_events"] == 1 and pj["preserved_starred"] == 1
        assert not snap_unstarred.exists() and snap_starred.exists()

        # 3. Audit log recorded `events_purged` and chain intact
        with SessionLocal() as db:
            assert db.query(AuditLog).filter(AuditLog.action == "events_purged").count() == 1
            assert verify_audit_chain(db)["valid"] is True

        # 4. Notifications clear read -> updates unread_count cleanly; clear all updates unread to 0
        r_cl_read = a_client.post(
            "/api/notifications/clear",
            json={"mode": "read", "dry_run": False},
            headers={"X-CSRF-Token": a_csrf},
        )
        assert r_cl_read.status_code == 200
        assert r_cl_read.json()["deleted_count"] == 1 and r_cl_read.json()["unread_count"] == 1

        r_cl_all = a_client.post(
            "/api/notifications/clear",
            json={"mode": "all", "dry_run": False},
            headers={"X-CSRF-Token": a_csrf},
        )
        assert r_cl_all.status_code == 200
        assert r_cl_all.json()["deleted_count"] == 1 and r_cl_all.json()["unread_count"] == 0
    finally:
        _cleanup_isolated_env(tmp, _eng, settings, orig_tuple)


def test_group_6_proxy_ip_ai_queue_exif_privacy_and_llm_refund() -> None:
    """Verify P0/P1 fixes: proxy IP isolation, ai_queue cancellation, EXIF/privacy mask, LLM quota refund."""
    import asyncio
    import io
    from unittest.mock import patch

    import cv2
    import numpy as np
    from PIL import Image
    from starlette.requests import Request

    from app.ai_pipeline.image_enhancer import apply_privacy_masks
    from app.ai_pipeline.vision_llm import VisionLLMService
    from app.routers.faces import _decode_bgr_with_exif
    from app.services.ai_queue import BoundedAIWorkerPool
    from app.services.auth_service import get_client_ip
    from app.services.ingestion_service import (
        _validate_extension,
        _validate_image_bytes_and_exif,
    )

    tmp, _eng, SessionLocal, settings, orig_tuple, _storage_dir = _make_isolated_env()
    try:
        # 1. Proxy IP isolation (Docker bridge 172.19.0.1 + Tailscale 100.x + anti-spoofing)
        def _fake_req(peer: str, headers_dict: dict) -> Request:
            scope = {
                "type": "http",
                "method": "POST",
                "path": "/api/auth/login",
                "headers": [(k.lower().encode(), v.encode()) for k, v in headers_dict.items()],
                "client": (peer, 12345),
            }
            return Request(scope)

        # Trusted Docker bridge -> Tailscale iPhone vs LAN PC must stay distinct
        ip_iphone = get_client_ip(_fake_req("172.19.0.1", {"X-Forwarded-For": "100.88.12.34"}))
        ip_pc = get_client_ip(_fake_req("172.19.0.1", {"X-Forwarded-For": "192.168.1.50"}))
        assert ip_iphone == "100.88.12.34", f"Expected iPhone Tailscale IP, got {ip_iphone}"
        assert ip_pc == "192.168.1.50", f"Expected PC LAN IP, got {ip_pc}"

        # Multi-hop XFF right-to-left anti-spoofing: attacker prepends 1.2.3.4, real edge is 198.51.100.7
        ip_rtl = get_client_ip(
            _fake_req("172.19.0.1", {"X-Forwarded-For": "1.2.3.4, 198.51.100.7, 172.19.0.1"})
        )
        assert ip_rtl == "198.51.100.7", f"Expected right-to-left hop 198.51.100.7, got {ip_rtl}"

        # Untrusted public peer spoofing X-Forwarded-For MUST be ignored
        ip_spoof = get_client_ip(_fake_req("203.0.113.9", {"X-Forwarded-For": "100.88.12.34"}))
        assert ip_spoof == "203.0.113.9", f"Spoofed XFF must be ignored, got {ip_spoof}"

        # Fallback X-Real-IP when peer is trusted proxy
        ip_real = get_client_ip(_fake_req("172.19.0.1", {"X-Real-IP": "100.77.55.11"}))
        assert ip_real == "100.77.55.11", f"Expected X-Real-IP, got {ip_real}"

        # Locking PC IP (5 failed attempts) must NOT cross-lock iPhone Tailscale IP
        from app.services.auth_service import check_persistent_lockout, record_persistent_failure

        with SessionLocal() as db:
            for _ in range(5):
                record_persistent_failure(db, ip_pc, scope="web", username="admin")
            assert check_persistent_lockout(db, ip_pc, scope="web", username="admin") > 0
            assert check_persistent_lockout(db, ip_iphone, scope="web", username="admin") == 0

        # 2. BoundedAIWorkerPool slot release on CancelledError before worker starts
        pool = BoundedAIWorkerPool()

        async def _check_cancel_slot():
            loop = asyncio.get_running_loop()
            with patch.object(loop, "run_in_executor", side_effect=asyncio.CancelledError()):
                try:
                    await pool.run(lambda: 42)
                except asyncio.CancelledError:
                    pass
            return pool.stats()

        stats = asyncio.run(_check_cancel_slot())
        pool.shutdown()
        assert stats["pending"] == 0 and stats["active"] == 0, f"Slot leaked: {stats}"

        # 3. Extensionless upload allowed, EXIF orientation 6 transposed upright in ingest & faces
        assert _validate_extension("snapshot") == ""
        pil_img = Image.new("RGB", (120, 80), color=(40, 120, 200))
        exif = pil_img.getexif()
        exif[274] = 6  # Rotate 90 CW -> upright should become 80x120 (W=80, H=120)
        buf = io.BytesIO()
        pil_img.save(buf, format="JPEG", exif=exif.tobytes())
        rot_bytes = buf.getvalue()

        clean_bytes, ext, _drift = _validate_image_bytes_and_exif(rot_bytes, datetime.now(timezone.utc))
        assert ext == ".jpg"
        with Image.open(io.BytesIO(clean_bytes)) as upright:
            assert upright.size == (80, 120), f"Ingest EXIF transpose failed: {upright.size}"

        face_bgr = _decode_bgr_with_exif(rot_bytes, max_pixels=25_000_000)
        assert face_bgr.shape[:2] == (120, 80), f"Face EXIF transpose failed: {face_bgr.shape}"

        # Privacy mask blacks out target zone pixels
        white_img = np.full((100, 100, 3), 255, dtype=np.uint8)
        masked_img, mask_cnt = apply_privacy_masks(
            white_img,
            [{"name": "neighbor", "zone_type": "privacy", "points": [[0.0, 0.0], [0.5, 0.0], [0.5, 0.5], [0.0, 0.5]]}],
        )
        assert (
            mask_cnt == 1
            and tuple(masked_img[10, 10].tolist()) == (12, 15, 23)
            and int(masked_img[90, 90].sum()) == 765
        )

        # 4. Vision LLM refunds daily quota on upstream HTTP/network error
        sample_path = _storage_dir / "sample_llm.jpg"
        cv2.imwrite(str(sample_path), white_img)
        with SessionLocal() as db:
            st = db.query(SystemState).filter(SystemState.id == 1).first()
            if st is None:
                st = SystemState(id=1, house_mode="away", updated_by="test")
                db.add(st)
                db.flush()
            st.vision_provider = "gemini"
            st.vision_model = "gemini-2.5-flash"
            st.vision_daily_calls = 0
            cam = db.query(Camera).first()
            if cam is None:
                cam = Camera(
                    id="cam_llm_test",
                    name="Test Cam",
                    ftp_username="u_llm",
                    ftp_password="p_llm",
                    ingest_token="tok",
                )
                db.add(cam)
                db.flush()

            svc = VisionLLMService()
            with patch.object(svc, "_resolve_api_key", return_value="fake-test-key"), patch.object(
                svc, "_call_provider", side_effect=RuntimeError("Gemini HTTP 429")
            ):
                res = svc.analyze_event_snapshot(
                    db=db,
                    state=st,
                    camera=cam,
                    image_path=sample_path,
                    person_count=1,
                    house_mode="away",
                    now=datetime.now(timezone.utc),
                    bypass_cooldown=True,
                )
                assert res is None
                assert st.vision_daily_calls == 0, f"Quota not refunded on vision error: {st.vision_daily_calls}"

                txt = svc.call_text_llm(db=db, state=st, prompt="hello")
                assert txt is None
                assert st.vision_daily_calls == 0, f"Quota not refunded on text LLM error: {st.vision_daily_calls}"
    finally:
        _cleanup_isolated_env(tmp, _eng, settings, orig_tuple)


def main() -> int:
    groups = [
        ("Group 1: RBAC, CSRF, Sudo 428 & Session Revocation", test_group_1_rbac_csrf_sudo_session),
        ("Group 2: Anti-IDOR Name, Path Traversal & SSRF Guards", test_group_2_idor_path_traversal_ssrf),
        ("Group 3: Modes, Incident 5m, Tamper, Storm Limit & VN TZ", test_group_3_business_logic_modes_incidents_tamper_storm_tz),
        ("Group 4: Audit Hash Chain Concurrency & Tamper Detection", test_group_4_audit_hash_chain_concurrency_and_tamper),
        ("Group 5: Safe Cleanup, Purge Sudo/Starred Guard & Notifications Clear", test_group_5_cleanup_and_purge_security),
        ("Group 6: Proxy IP Isolation, AI Queue, EXIF/Privacy & LLM Quota Refund", test_group_6_proxy_ip_ai_queue_exif_privacy_and_llm_refund),
    ]
    failed = 0
    for label, fn in groups:
        t0 = time.perf_counter()
        try:
            fn()
            dt = (time.perf_counter() - t0) * 1000.0
            print(f"[PASS] {label} ({dt:.1f} ms)")
        except Exception as exc:
            import traceback
            failed += 1
            print(f"[FAIL] {label}: {type(exc).__name__}: {exc}")
            traceback.print_exc()
    print(f"SUMMARY: {len(groups) - failed}/{len(groups)} groups PASSED")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())

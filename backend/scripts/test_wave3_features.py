"""Isolated Wave 3 feature smoke tests (no mutation of production DB or .env)."""

import json
import os
import shutil
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.ai_pipeline.interfaces import DetectionBox, PipelineResult
from app.config import get_settings
from app.database import Base, get_db
from app.models import ApiToken, Camera, Event, MemberPresence, SystemState, User
from app.routers import analytics as analytics_router
from app.routers import hooks as hooks_router
from app.routers import system as system_router
from app.schemas import MemberPresenceRequest, PanicRequest
from app.services.auth_service import require_auth
from app.services.cache_service import get_hot_cache
from app.services.event_service import acknowledge_incident, list_incidents
from app.services.ingestion_service import process_snapshot_bytes
from app.services.retention_service import cleanup_orphan_storage_files
from app.services.rule_engine import evaluate_alert, get_mode_profile
from app.services.scheduler_service import evaluate_schedules_once


def _encode_sample_jpg() -> bytes:
    img = np.zeros((240, 320, 3), dtype=np.uint8)
    cv2.rectangle(img, (40, 40), (260, 200), (200, 140, 80), -1)
    ok, buf = cv2.imencode(".jpg", img)
    assert ok
    return buf.tobytes()


def _make_temp_session():
    tmp = tempfile.TemporaryDirectory()
    db_file = Path(tmp.name) / "wave3_test.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    return tmp, engine, SessionLocal


def test_guest_vacation_and_profiles() -> None:
    now = datetime.now(timezone.utc)
    cam = Camera(
        id="c1",
        name="Cam 1",
        ftp_username="u1",
        ftp_password="p1",
        cooldown_seconds=60,
        last_alert_at=now - timedelta(seconds=40),
    )
    state = SystemState(
        id=1,
        house_mode="guest",
        mode_profiles_json=json.dumps(
            {
                "guest": {"cooldown_multiplier": 1.5, "notify_min_level": "YELLOW"},
                "vacation": {"cooldown_multiplier": 0.5, "notify_min_level": "YELLOW"},
            }
        ),
    )

    guest_prof = get_mode_profile(state, "guest")
    # Guest unknown face on general zone -> YELLOW (blocked by 90s effective cooldown)
    lvl_common, notify_common, _ = evaluate_alert(
        "guest", 1, cam, now, face_trust_level=None, zone_priority_override=None, mode_profile=guest_prof
    )
    assert lvl_common == "YELLOW" and not notify_common, f"Got {lvl_common}, {notify_common}"

    # Guest forbidden zone -> keeps strict RED!
    cam.last_alert_at = now - timedelta(seconds=100)
    lvl_forbid, notify_forbid, _ = evaluate_alert(
        "guest", 1, cam, now, face_trust_level="RED", zone_priority_override="RED", mode_profile=guest_prof
    )
    assert lvl_forbid == "RED" and notify_forbid, f"Got {lvl_forbid}, {notify_forbid}"

    # Vacation mode cooldown_multiplier=0.5 -> 40s elapsed > 30s effective cooldown -> fires RED
    cam.last_alert_at = now - timedelta(seconds=40)
    vac_prof = get_mode_profile(state, "vacation")
    lvl_vac, notify_vac, _ = evaluate_alert(
        "vacation", 1, cam, now, mode_profile=vac_prof
    )
    assert lvl_vac == "RED" and notify_vac, f"Expected RED+notify in vacation, got {lvl_vac}, {notify_vac}"
    print("[PASS] 1. Guest/Vacation Modes & Dynamic Mode Profiles")


def test_exit_delay_and_auto_revert() -> None:
    tmp, engine, SessionLocal = _make_temp_session()
    try:
        now = datetime.now(timezone.utc)
        with SessionLocal() as db:
            db.add(
                SystemState(
                    id=1,
                    house_mode="home",
                    pending_house_mode="away",
                    pending_mode_at=now - timedelta(seconds=2),
                    pending_mode_by="tester",
                    revert_to_mode="home",
                    revert_at=now + timedelta(minutes=30),
                )
            )
            db.commit()

        @contextmanager
        def _fake_db_session():
            s = SessionLocal()
            try:
                yield s
                s.commit()
            finally:
                s.close()

        with patch("app.services.scheduler_service.db_session", _fake_db_session), \
             patch("app.services.scheduler_service.get_telegram_service") as mock_tg:
            mock_tg.return_value.send_text_sync.return_value = False
            cnt = evaluate_schedules_once()
            assert cnt == 1

            with SessionLocal() as db:
                st = db.query(SystemState).filter(SystemState.id == 1).first()
                assert st.house_mode == "away" and st.pending_house_mode is None
                # Now expire revert_at -> should auto-revert to 'home'
                st.revert_at = now - timedelta(seconds=1)
                db.commit()

            cnt2 = evaluate_schedules_once()
            assert cnt2 == 1
            with SessionLocal() as db:
                st2 = db.query(SystemState).filter(SystemState.id == 1).first()
                assert st2.house_mode == "home" and st2.revert_at is None
        print("[PASS] 2. Exit Delay Activation & Temporary Auto-Revert")
    finally:
        engine.dispose()
        tmp.cleanup()


def test_panic_sos_and_cooldown() -> None:
    tmp, engine, SessionLocal = _make_temp_session()
    try:
        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away"))
            cam = Camera(id="c_sos", name="Cổng", ftp_username="csos", ftp_password="p")
            db.add(cam)
            db.flush()
            for i in range(6):
                db.add(
                    Event(
                        camera_id=cam.id,
                        created_at=datetime.now(timezone.utc) - timedelta(minutes=i),
                        house_mode="away",
                        alert_level="RED",
                        person_count=1,
                        raw_image_path=f"./storage/snapshots/c_sos/raw/r{i}.jpg",
                        annotated_image_path=f"./storage/snapshots/c_sos/annotated/a{i}.jpg",
                    )
                )
            db.commit()

            req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})
            admin_user = User(id=1, username="tester", password_hash="x", role="admin", is_active=True)

            with patch("app.routers.system.dispatch_multichannel_escalation") as mock_disp:
                mock_disp.return_value = {"telegram": False, "webhook": False, "smtp": False}
                res = system_router.trigger_panic_sos(PanicRequest(note="Khẩn cấp test"), req, admin_user, db)
                assert res["status"] == "panic_triggered"
                assert len(res["snapshot_urls"]) == 5

                raised_429 = False
                try:
                    system_router.trigger_panic_sos(PanicRequest(note="Spam"), req, admin_user, db)
                except HTTPException as exc:
                    raised_429 = exc.status_code == 429
                assert raised_429, "Expected HTTP 429 during panic cooldown"

                # Clear SOS manually -> clears active banner while preserving cooldown lock
                clr = system_router.clear_panic_sos(req, admin_user, db)
                assert clr["status"] == "panic_cleared"
                st_after = db.query(SystemState).filter(SystemState.id == 1).first()
                assert st_after.panic_active_until is None
                assert st_after.last_panic_at is not None
        print("[PASS] 3. Panic SOS + Signed 5 Snapshots + Clear + Cooldown 429")
    finally:
        engine.dispose()
        tmp.cleanup()


def test_multi_member_presence() -> None:
    tmp, engine, SessionLocal = _make_temp_session()
    try:
        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="home", presence_auto_switch=True))
            db.add(MemberPresence(member_key="bo", display_name="Bố", is_home=True))
            db.add(MemberPresence(member_key="me", display_name="Mẹ", is_home=True))
            db.commit()

            req = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})
            tok = ApiToken(id=1, name="Shortcuts", token_hash="h", scopes_json='["mode:write"]', created_by="admin")

            with patch("app.routers.hooks.verify_scoped_api_token", return_value=tok), \
                 patch("app.routers.hooks.get_telegram_service") as mock_tg:
                mock_tg.return_value.send_text_sync.return_value = False

                # Member 1 leaves -> still home because member 2 is home
                r1 = hooks_router.webhook_update_member_presence(
                    MemberPresenceRequest(member_key="bo", display_name="Bố", is_home=False), req, "Bearer x", db
                )
                assert r1["house_mode"] == "home" and not r1["mode_switched"]

                # Member 2 leaves -> all away -> auto switch to AWAY
                r2 = hooks_router.webhook_update_member_presence(
                    MemberPresenceRequest(member_key="me", display_name="Mẹ", is_home=False), req, "Bearer x", db
                )
                assert r2["house_mode"] == "away" and r2["mode_switched"]

                # Member 1 arrives home -> auto switch back to HOME
                r3 = hooks_router.webhook_update_member_presence(
                    MemberPresenceRequest(member_key="bo", display_name="Bố", is_home=True), req, "Bearer x", db
                )
                assert r3["house_mode"] == "home" and r3["mode_switched"]
        print("[PASS] 4. Multi-Member Presence (2 members -> auto AWAY / HOME)")
    finally:
        engine.dispose()
        tmp.cleanup()


def test_incident_correlation_and_orphan_gc() -> None:
    tmp, engine, SessionLocal = _make_temp_session()
    settings = get_settings()
    cam1_dir = settings.snapshots_dir / "w3_cam_1"
    cam2_dir = settings.snapshots_dir / "w3_cam_2"
    orphan_file = settings.storage_dir / "snapshots" / "_wave3_orphan_test.jpg"
    try:
        img_bytes = _encode_sample_jpg()
        ann_path = Path(tmp.name) / "ann.jpg"
        ann_path.write_bytes(img_bytes)

        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="away"))
            c1 = Camera(id="w3_cam_1", name="Cổng", ftp_username="w3u1", ftp_password="p", tamper_enabled=False, min_ingest_interval_ms=0)
            c2 = Camera(id="w3_cam_2", name="Sân", ftp_username="w3u2", ftp_password="p", tamper_enabled=False, min_ingest_interval_ms=0)
            db.add_all([c1, c2])
            db.commit()

            with patch("app.services.ingestion_service.get_ai_pipeline") as mock_pipe, \
                 patch("app.services.ingestion_service.get_telegram_service") as mock_tg:
                mock_tg.return_value.send_text_sync.return_value = False
                mock_tg.return_value.send_alert_sync.return_value = False
                mock_pipe.return_value.run.return_value = PipelineResult(
                    detections=[DetectionBox("person", 0.9, [20, 20, 120, 180])],
                    person_count=1,
                    annotated_image_path=ann_path,
                )

                _, _, e1 = process_snapshot_bytes(db, c1.id, img_bytes, "e1.jpg", source="test", force_analyze=True)
                _, _, e2 = process_snapshot_bytes(db, c2.id, img_bytes, "e2.jpg", source="test", force_analyze=True)
                assert e1.incident_id is not None and e1.incident_id == e2.incident_id

            incidents = list_incidents(db, limit=10)
            matched = [inc for inc in incidents if inc.incident_id == e1.incident_id]
            assert len(matched) == 1 and matched[0].event_count == 2 and len(matched[0].cameras) == 2
            ack_cnt = acknowledge_incident(db, e1.incident_id, "tester")
            assert ack_cnt == 2

            # Orphan GC check
            orphan_file.parent.mkdir(parents=True, exist_ok=True)
            orphan_file.write_bytes(img_bytes)
            old_ts = (datetime.now(timezone.utc) - timedelta(hours=30)).timestamp()
            os.utime(orphan_file, (old_ts, old_ts))

            dry = cleanup_orphan_storage_files(db, dry_run=True, min_age_hours=24)
            assert dry["orphan_count"] >= 1 and orphan_file.exists()
            wet = cleanup_orphan_storage_files(db, dry_run=False, min_age_hours=24)
            assert wet["deleted_count"] >= 1 and not orphan_file.exists()
        print("[PASS] 5. Cross-Camera Incident Correlation + Ack & Orphan Storage GC")
    finally:
        for d in (cam1_dir, cam2_dir):
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)
        orphan_file.unlink(missing_ok=True)
        engine.dispose()
        tmp.cleanup()


def test_etag_conditional_get() -> None:
    tmp, engine, SessionLocal = _make_temp_session()
    try:
        with SessionLocal() as db:
            db.add(SystemState(id=1, house_mode="home"))
            db.commit()

        app = FastAPI()
        app.include_router(system_router.router)
        app.include_router(analytics_router.router)

        def _override_db():
            s = SessionLocal()
            try:
                yield s
            finally:
                s.close()

        dummy_user = User(id=1, username="tester", password_hash="x", role="admin", is_active=True)
        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[require_auth] = lambda: dummy_user

        get_hot_cache().invalidate()
        client = TestClient(app)

        r1 = client.get("/api/system/status")
        assert r1.status_code == 200 and r1.headers.get("etag")
        r2 = client.get("/api/system/status", headers={"If-None-Match": r1.headers["etag"]})
        assert r2.status_code == 304

        a1 = client.get("/api/analytics/summary?days=7")
        assert a1.status_code == 200 and a1.headers.get("etag")
        a2 = client.get("/api/analytics/summary?days=7", headers={"If-None-Match": a1.headers["etag"]})
        assert a2.status_code == 304
        print("[PASS] 6. Micro-cache & Conditional GET ETag 304 (/system/status & /analytics/summary)")
    finally:
        get_hot_cache().invalidate()
        engine.dispose()
        tmp.cleanup()


if __name__ == "__main__":
    test_guest_vacation_and_profiles()
    test_exit_delay_and_auto_revert()
    test_panic_sos_and_cooldown()
    test_multi_member_presence()
    test_incident_correlation_and_orphan_gc()
    test_etag_conditional_get()
    print("\nALL WAVE 3 SMOKE TESTS PASSED SUCCESSFULLY!")

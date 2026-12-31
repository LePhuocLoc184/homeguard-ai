"""Automated Data Consistency & ETag Sync Audit for HomeGuard AI.

Modes:
  1. Isolated SQLite test suite (default — safe, zero impact on live PG/storage):
       backend\\.venv\\Scripts\\python.exe backend\\scripts\\test_data_sync_audit.py
  2. Read-only live database cross-check (inside container or local env, strictly SELECT):
       python backend/scripts/test_data_sync_audit.py --readonly-live
"""

import argparse
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.config import get_settings
from app.database import Base, db_session, get_db
from app.main import app
from app.models import Camera, Event, Notification, SystemState, User
from app.services.auth_service import (
    CSRF_COOKIE_NAME,
    hash_password,
    sign_media_url,
)
from app.services.cache_service import get_hot_cache
from app.services.event_service import get_events_summary, get_vn_day_bounds, list_events
from app.services.notification_service import create_notification, get_unread_count


def _make_isolated_env():
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    db_file = root / "sync_audit.db"
    engine = create_engine(f"sqlite:///{db_file}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    settings = get_settings()
    orig = (settings.storage_dir, settings.cookie_secure)
    storage_dir = root / "storage"
    storage_dir.mkdir(parents=True, exist_ok=True)
    settings.storage_dir = storage_dir
    settings.cookie_secure = False

    def _override_get_db():
        db = SessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    return tmp, engine, SessionLocal, settings, orig


def _cleanup_isolated_env(tmp, engine, settings, orig):
    app.dependency_overrides.clear()
    settings.storage_dir, settings.cookie_secure = orig
    try:
        engine.dispose()
    except Exception:
        pass
    tmp.cleanup()


def run_isolated_suite() -> None:
    tmp, engine, SessionLocal, settings, orig = _make_isolated_env()
    try:
        get_hot_cache().invalidate()
        today_str, start_utc, _end_utc = get_vn_day_bounds(None, settings.timezone)

        # Boundary timestamps relative to VN (+07:00) midnight:
        # 1) 03:00 +07:00 today (= 20:00 UTC yesterday) -> MUST count in today
        ts_vn_0300 = start_utc + timedelta(hours=3)
        # 2) 11:54:44 +07:00 today (= 04:54:44 UTC today) -> GREEN
        ts_vn_1154 = start_utc + timedelta(hours=11, minutes=54, seconds=44)
        # 3) 11:56:21 +07:00 today (= 04:56:21 UTC today) -> RED
        ts_vn_1156 = start_utc + timedelta(hours=11, minutes=56, seconds=21)
        # 4) 23:00 +07:00 yesterday (= 16:00 UTC yesterday) -> MUST NOT count in today
        ts_vn_yest = start_utc - timedelta(hours=1)

        with SessionLocal() as db:
            db.add(
                SystemState(
                    id=1,
                    house_mode="home",
                    vision_daily_calls=7,
                    vision_daily_date=today_str,
                    vision_provider="gemini",
                    updated_by="test",
                )
            )
            db.add(
                User(
                    username="admin_sync",
                    password_hash=hash_password("SyncPass123!"),
                    role="admin",
                    is_active=True,
                )
            )
            db.add(
                Camera(
                    id="c_ng_tr_c_983d",
                    name="công trước",
                    ftp_username="u_cam",
                    ftp_password="p_cam_dummy_value",
                    ingest_token="t_cam_dummy_value",
                    is_active=True,
                )
            )
            db.commit()

            events_seed = [
                Event(
                    camera_id="c_ng_tr_c_983d",
                    created_at=ts_vn_1156,
                    house_mode="home",
                    alert_level="RED",
                    person_count=1,
                    acknowledged=False,
                    raw_image_path="",
                    annotated_image_path="",
                    notes="test red daytime",
                ),
                Event(
                    camera_id="c_ng_tr_c_983d",
                    created_at=ts_vn_1154,
                    house_mode="home",
                    alert_level="GREEN",
                    person_count=1,
                    acknowledged=True,
                    raw_image_path="",
                    annotated_image_path="",
                    notes="test green daytime",
                ),
                Event(
                    camera_id="c_ng_tr_c_983d",
                    created_at=ts_vn_0300,
                    house_mode="night",
                    alert_level="RED",
                    person_count=1,
                    acknowledged=False,
                    fall_detected=True,
                    raw_image_path="",
                    annotated_image_path="",
                    notes="test 03:00 VN boundary",
                ),
                Event(
                    camera_id="c_ng_tr_c_983d",
                    created_at=ts_vn_yest,
                    house_mode="home",
                    alert_level="YELLOW",
                    person_count=1,
                    acknowledged=False,
                    raw_image_path="",
                    annotated_image_path="",
                    notes="test yesterday VN",
                ),
            ]
            for ev in events_seed:
                db.add(ev)
            db.commit()

        client = TestClient(app)
        login_res = client.post(
            "/api/auth/login",
            json={"username": "admin_sync", "password": "SyncPass123!"},
        )
        assert login_res.status_code == 200, login_res.text
        csrf = client.cookies.get(CSRF_COOKIE_NAME) or ""
        headers = {"X-CSRF-Token": csrf}

        # 1. Verify /api/events/summary matches /api/events across all filters
        r_sum = client.get("/api/events/summary")
        assert r_sum.status_code == 200, r_sum.text
        etag1 = r_sum.headers.get("ETag")
        assert etag1, "Missing ETag on /api/events/summary"
        s = r_sum.json()

        assert s["today_date"] == today_str
        assert s["active_total"] == 4, s
        assert s["today_total"] == 3, s
        assert s["today_red"] == 2, s
        assert s["today_red_unhandled"] == 2, s
        assert s["today_fall"] == 1, s
        assert s["unhandled_count"] == 3, s
        assert s["starred_count"] == 0, s
        assert s["trashed_count"] == 0, s

        # Heatmap sum == today_total, today_hourly sum == today_total
        rm = s["risk_matrix"]
        rm_sum = sum(rm["red"]) + sum(rm["yellow"]) + sum(rm["green"])
        hr_sum = sum(h["count"] for h in s["today_hourly"])
        assert rm_sum == s["today_total"], f"Heatmap sum {rm_sum} != today_total {s['today_total']}"
        assert hr_sum == s["today_total"], f"Hourly sum {hr_sum} != today_total {s['today_total']}"

        # Repeat with If-None-Match -> 304 Not Modified
        r_304 = client.get("/api/events/summary", headers={"If-None-Match": etag1})
        assert r_304.status_code == 304, f"Expected 304, got {r_304.status_code}"

        # Filter consistency checks via GET /api/events
        r_all = client.get("/api/events?limit=50").json()
        assert r_all["total"] == s["active_total"]

        r_today = client.get(f"/api/events?date={today_str}&limit=50").json()
        assert r_today["total"] == s["today_total"]

        r_today_red = client.get(f"/api/events?date={today_str}&alert_level=RED&limit=50").json()
        assert r_today_red["total"] == s["today_red"]

        r_unack = client.get("/api/events?unacknowledged_only=true&limit=50").json()
        assert r_unack["total"] == s["unhandled_count"]

        r_bucket_06_11 = client.get(
            f"/api/events?date={today_str}&hour_start=6&hour_end=11&limit=50"
        ).json()
        assert r_bucket_06_11["total"] == 2, r_bucket_06_11

        r_bucket_00_05 = client.get(
            f"/api/events?date={today_str}&hour_start=0&hour_end=5&limit=50"
        ).json()
        assert r_bucket_00_05["total"] == 1, r_bucket_00_05

        r_cam_real = client.get("/api/events?camera_id=c_ng_tr_c_983d&limit=50").json()
        assert r_cam_real["total"] == 4

        r_cam_stale = client.get("/api/events?camera_id=c_ng_tr_c_eb52&limit=50").json()
        assert r_cam_stale["total"] == 0

        # 2. Mutate: ack one RED event -> summary ETag must invalidate (NOT return stale 304!)
        red_id = r_today_red["items"][0]["id"]
        r_ack = client.post(
            "/api/events/bulk",
            json={"event_ids": [red_id], "action": "ack"},
            headers=headers,
        )
        assert r_ack.status_code == 200, r_ack.text

        r_sum2 = client.get("/api/events/summary", headers={"If-None-Match": etag1})
        assert r_sum2.status_code == 200, f"Stale 304 returned after ack! ({r_sum2.status_code})"
        etag2 = r_sum2.headers.get("ETag")
        assert etag2 != etag1
        s2 = r_sum2.json()
        assert s2["today_red_unhandled"] == 1
        assert s2["unhandled_count"] == 2

        # 3. Star + soft_delete + restore -> summary & list_events match at each step
        client.post("/api/events/bulk", json={"event_ids": [red_id], "action": "star"}, headers=headers)
        assert client.get("/api/events/summary").json()["starred_count"] == 1
        assert client.get("/api/events?starred_only=true").json()["total"] == 1

        client.post("/api/events/bulk", json={"event_ids": [red_id], "action": "soft_delete"}, headers=headers)
        s_trashed = client.get("/api/events/summary").json()
        assert s_trashed["active_total"] == 3
        assert s_trashed["trashed_count"] == 1
        assert client.get("/api/events?only_deleted=true").json()["total"] == 1

        r_rest = client.post(f"/api/events/{red_id}/restore", headers=headers)
        assert r_rest.status_code == 200
        assert client.get("/api/events/summary").json()["trashed_count"] == 0
        assert client.get("/api/events/summary").json()["active_total"] == 4

        # 4. Notifications & /api/system/status cache invalidation sync
        r_st1 = client.get("/api/system/status")
        assert r_st1.status_code == 200
        st1 = r_st1.json()
        assert st1["unread_notifications"] == 0
        assert st1["vision_daily_calls"] == 7
        assert st1["vision_max_daily_calls"] == settings.vision_llm_max_daily_calls
        assert "disk_total_gb" in st1 and "disk_used_percent" in st1

        with SessionLocal() as db:
            create_notification(
                db,
                category="alert",
                severity="red",
                title="Test Alert",
                body="Sync test",
                send_push=False,
            )

        r_st2 = client.get("/api/system/status")
        assert r_st2.status_code == 200
        assert r_st2.json()["unread_notifications"] == 1, "Status micro-cache returned stale unread_notifications!"

        r_read_all = client.post("/api/notifications/read-all", headers=headers)
        assert r_read_all.status_code == 200
        assert client.get("/api/system/status").json()["unread_notifications"] == 0

        # 5. Signed media URL bucket stability (does not change every second)
        u1 = sign_media_url("/storage/snapshots/example.jpg", ttl_seconds=3600)
        u2 = sign_media_url("/storage/snapshots/example.jpg", ttl_seconds=3600)
        assert u1 == u2 and "exp=" in u1 and "sig=" in u1

        # 6. Sudo purge invalidates summary too
        r_sudo = client.post(
            "/api/auth/reauth",
            json={"password": "SyncPass123!"},
            headers=headers,
        )
        assert r_sudo.status_code == 200, r_sudo.text
        r_purge = client.post(
            "/api/events/purge",
            json={"mode": "all", "include_starred": True, "dry_run": False},
            headers=headers,
        )
        assert r_purge.status_code == 200, r_purge.text
        assert client.get("/api/events/summary").json()["active_total"] == 0

        print("PASS [isolated]: All data sync, VN day boundary, ETag invalidation, media bucket, and notification badge tests passed.")
    finally:
        _cleanup_isolated_env(tmp, engine, settings, orig)


def run_readonly_live_audit() -> None:
    """Strictly read-only SELECT verification comparing live DB vs service layer counters."""
    with db_session() as db:
        summary = get_events_summary(db)
        total_active, _, _, _ = list_events(db, limit=1)
        total_unack, _, _, _ = list_events(db, unacknowledged_only=True, limit=1)
        total_starred, _, _, _ = list_events(db, starred_only=True, limit=1)
        total_fp, _, _, _ = list_events(db, false_positive_only=True, limit=1)
        total_fall, _, _, _ = list_events(db, fall_only=True, limit=1)
        total_trashed, _, _, _ = list_events(db, only_deleted=True, limit=1)
        total_today, _, _, _ = list_events(db, date_str=summary["today_date"], limit=1)
        total_today_red, _, _, _ = list_events(
            db, date_str=summary["today_date"], alert_level="RED", limit=1
        )
        unread_notifs = get_unread_count(db)
        notifs_total = int(db.query(Notification).count())
        cams = db.query(Camera).order_by(Camera.created_at.asc()).all()
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        settings = get_settings()

        matrix_rows = [
            ("active_total", summary["active_total"], total_active),
            ("unhandled_count", summary["unhandled_count"], total_unack),
            ("starred_count", summary["starred_count"], total_starred),
            ("false_positive_count", summary["false_positive_count"], total_fp),
            ("fall_count", summary["fall_count"], total_fall),
            ("trashed_count", summary["trashed_count"], total_trashed),
            ("today_total", summary["today_total"], total_today),
            ("today_red", summary["today_red"], total_today_red),
        ]

        print(f"TODAY_VN={summary['today_date']} CAMERAS={len(cams)} UNREAD_NOTIFS={unread_notifs}/{notifs_total}")
        if state:
            today_calls = (
                int(state.vision_daily_calls or 0)
                if getattr(state, "vision_daily_date", "") == summary["today_date"]
                else 0
            )
            print(f"AI_QUOTA={today_calls}/{settings.vision_llm_max_daily_calls} ({state.vision_provider or settings.vision_llm_provider})")

        mismatch = False
        for name, sum_val, list_val in matrix_rows:
            ok = "MATCH" if sum_val == list_val else "MISMATCH"
            if sum_val != list_val:
                mismatch = True
            print(f"  {name:22s}: summary={sum_val:<4d} | list_events={list_val:<4d} | {ok}")

        rm = summary["risk_matrix"]
        rm_sum = sum(rm.get("red", [])) + sum(rm.get("yellow", [])) + sum(rm.get("green", []))
        hr_sum = sum(h["count"] for h in summary["today_hourly"])
        print(f"  {'heatmap_sum':22s}: {rm_sum:<4d} | hourly_sum={hr_sum:<4d} | today={summary['today_total']}")
        assert not mismatch and rm_sum == summary["today_total"] and hr_sum == summary["today_total"]
        print("PASS [readonly-live]: Live DB, summary, and list_events counters are 100% synchronized.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HomeGuard AI Data Consistency Audit")
    parser.add_argument(
        "--readonly-live",
        action="store_true",
        help="Run strictly read-only verification against configured live database.",
    )
    args = parser.parse_args()
    if args.readonly_live:
        run_readonly_live_audit()
    else:
        run_isolated_suite()

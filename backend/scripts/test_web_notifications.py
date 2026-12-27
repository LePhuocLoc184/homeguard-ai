"""Test Suite for Web-First Notification Center, VAPID Web Push, SSRF & Telegram Disable Flag.

Zero external network calls. Run inside container:
  docker compose exec -T homeguard python backend/scripts/test_web_notifications.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.database import db_session, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import (  # noqa: E402
    AuditLog,
    Camera,
    Event,
    Notification,
    PushSubscription,
    SystemState,
    User,
)
from app.schemas import CameraCreate  # noqa: E402
from app.services import camera_service  # noqa: E402
from app.services.auth_service import (  # noqa: E402
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_session_token,
)
from app.services.notification_service import (  # noqa: E402
    create_notification,
    dispatch_web_push_sync,
    ensure_vapid_keys,
    get_unread_count,
)
from app.services.security_utils import validate_push_endpoint  # noqa: E402
from app.services.sse_service import get_sse_hub  # noqa: E402
from app.services.telegram_bot import TelegramBotService  # noqa: E402


def main() -> int:
    init_db()
    settings = get_settings()
    suffix = uuid.uuid4().hex[:6]
    cam_id = f"wn_cam_{suffix}"
    created_notif_ids: list[int] = []
    created_event_ids: list[int] = []
    created_sub_ids: list[int] = []
    temp_user_id: int | None = None

    with db_session() as db:
        st = db.query(SystemState).filter(SystemState.id == 1).first()
        orig_mode = st.house_mode
        orig_panic = st.panic_active_until
        orig_updated_by = st.updated_by

    try:
        # 1. Notification creation across alert, fall, night_watch, digest, sos + SSE broadcast + unread_count
        with db_session() as db:
            camera_service.create_camera(
                db,
                CameraCreate(id=cam_id, name=f"Cổng Push {suffix}", min_ingest_interval_ms=0),
            )
            ev = Event(
                camera_id=cam_id,
                created_at=datetime.now(timezone.utc),
                house_mode="away",
                alert_level="RED",
                person_count=1,
                raw_image_path="storage/snapshots/dummy_raw.jpg",
                annotated_image_path="storage/snapshots/dummy_ann.jpg",
                fall_detected=True,
                fall_confidence=0.91,
                source="http",
                notes="Nghi ngã ngoài cổng",
            )
            db.add(ev)
            db.flush()
            created_event_ids.append(ev.id)

            sse_events: list[tuple[str, dict]] = []
            with patch.object(
                get_sse_hub(),
                "publish_threadsafe",
                side_effect=lambda et, data: sse_events.append((et, data)),
            ):
                base_unread = get_unread_count(db)
                n_alert = create_notification(
                    db,
                    category="alert",
                    severity="yellow",
                    title="Người lạ trước cổng",
                    body="Phát hiện 1 người trước cổng",
                    camera_id=cam_id,
                    event_id=ev.id,
                    actions=["ack", "snooze_15m", "mark_fp", "star"],
                    send_push=False,
                )
                n_fall = create_notification(
                    db,
                    category="fall",
                    severity="red",
                    title="Cảnh báo Té ngã",
                    body="Nghi vấn té ngã 91%",
                    camera_id=cam_id,
                    event_id=ev.id,
                    actions=["ack", "star"],
                    send_push=False,
                )
                n_nw = create_notification(
                    db,
                    category="night_watch",
                    severity="yellow",
                    title="Night-Watch 23:00",
                    body="Chuyển sang Ngủ đêm?",
                    actions=["nw_night", "nw_skip"],
                    send_push=False,
                )
                n_dig = create_notification(
                    db,
                    category="digest",
                    severity="info",
                    title="Báo cáo ngày",
                    body="Tổng 4 sự kiện",
                    actions=[],
                    send_push=False,
                )
                n_sos = create_notification(
                    db,
                    category="sos",
                    severity="critical",
                    title="SOS khẩn cấp",
                    body="Bấm SOS từ điện thoại",
                    actions=["dismiss_sos"],
                    send_push=False,
                )
                created_notif_ids.extend([n_alert.id, n_fall.id, n_nw.id, n_dig.id, n_sos.id])
                n_alert_id, n_fall_id, n_nw_id, n_sos_id, ev_id = (
                    n_alert.id,
                    n_fall.id,
                    n_nw.id,
                    n_sos.id,
                    ev.id,
                )
                after_unread = get_unread_count(db)

            assert after_unread == base_unread + 5
            notif_sse = [p for et, p in sse_events if et == "new_notification"]
            assert len(notif_sse) == 5
            assert notif_sse[-1]["unread_count"] == after_unread
            assert notif_sse[-1]["notification"]["category"] == "sos"
        print("[PASS] 1. Unified Notifications (alert/fall/night_watch/digest/sos), SSE & unread_count")

        # 2. Inline actions via Authenticated API (ack, snooze_15m, nw_night, nw_skip, dismiss_sos) & audit_logs
        client = TestClient(app)
        csrf_tok = uuid.uuid4().hex
        with db_session() as db:
            admin_user = db.query(User).filter(User.role == "admin", User.is_active.is_(True)).first()
            if admin_user is None:
                admin_user = User(
                    username=f"wn_admin_{suffix}",
                    password_hash="scrypt$16384$8$1$00$00",
                    role="admin",
                    is_active=True,
                )
                db.add(admin_user)
                db.commit()
                db.refresh(admin_user)
                temp_user_id = admin_user.id
            raw_tok = create_session_token(admin_user)
            st = db.query(SystemState).filter(SystemState.id == 1).first()
            st.house_mode = "home"
            st.panic_active_until = datetime.now(timezone.utc) + timedelta(minutes=10)
            db.commit()

        client.cookies.set(SESSION_COOKIE_NAME, raw_tok)
        client.cookies.set(CSRF_COOKIE_NAME, csrf_tok)
        allowed_origin = (settings.allowed_origin_list or ["http://localhost:8000"])[0]
        hdrs = {"X-CSRF-Token": csrf_tok, "Origin": allowed_origin}

        r_ack = client.post(f"/api/notifications/{n_alert_id}/action", json={"action": "ack"}, headers=hdrs)
        assert r_ack.status_code == 200, r_ack.text
        assert "ack" in r_ack.json()["notification"]["actions_taken"]

        r_sn = client.post(f"/api/notifications/{n_alert_id}/action", json={"action": "snooze_15m"}, headers=hdrs)
        assert r_sn.status_code == 200, r_sn.text

        r_nw = client.post(f"/api/notifications/{n_nw_id}/action", json={"action": "nw_night"}, headers=hdrs)
        assert r_nw.status_code == 200, r_nw.text

        r_skip = client.post(f"/api/notifications/{n_nw_id}/action", json={"action": "nw_skip"}, headers=hdrs)
        assert r_skip.status_code == 200, r_skip.text

        r_sos = client.post(f"/api/notifications/{n_sos_id}/action", json={"action": "dismiss_sos"}, headers=hdrs)
        assert r_sos.status_code == 200, r_sos.text

        with db_session() as db:
            ev_db = db.query(Event).filter(Event.id == ev_id).first()
            cam_db = db.query(Camera).filter(Camera.id == cam_id).first()
            st_db = db.query(SystemState).filter(SystemState.id == 1).first()
            assert ev_db.acknowledged is True
            assert cam_db.snoozed_until is not None
            assert st_db.house_mode == "night"
            assert st_db.panic_active_until is None
            aud_nw = db.query(AuditLog).filter(AuditLog.action == "night_watch_enable_night").order_by(AuditLog.id.desc()).first()
            aud_sos = db.query(AuditLog).filter(AuditLog.action == "panic_clear").order_by(AuditLog.id.desc()).first()
            assert aud_nw is not None and aud_sos is not None
        print("[PASS] 2. Inline Notification Actions (ack/snooze/nw_night/nw_skip/dismiss_sos) & audit_logs")

        # 3. Web Push Endpoint SSRF Validator
        for bad_ep in (
            "http://fcm.googleapis.com/fcm/send/abc",
            "https://127.0.0.1/push/123",
            "https://169.254.169.254/latest/meta-data",
            "https://evil-attacker.example/hook",
        ):
            try:
                validate_push_endpoint(bad_ep)
                raise AssertionError(f"Expected SSRF rejection for {bad_ep}")
            except ValueError:
                pass

        for good_ep in (
            "https://web.push.apple.com/QMxTestToken123456",
            "https://fcm.googleapis.com/fcm/send/eTestSub123",
            "https://updates.push.services.mozilla.com/wpush/v2/abc123",
            "https://wns2-sg2p.notify.windows.com/w/?token=abc",
        ):
            assert validate_push_endpoint(good_ep) == good_ep
        print("[PASS] 3. Push Endpoint SSRF Guard (HTTPS + Apple/FCM/Mozilla/Windows allowlist)")

        # 4. TELEGRAM_ENABLED=false disables bot startup while keeping module intact
        tg = TelegramBotService()
        with patch.object(tg._settings, "telegram_enabled", False), patch.object(
            tg._settings, "telegram_bot_token", "123456:FAKE_TOKEN_FOR_TEST"
        ):
            assert tg.is_configured is False
            asyncio.run(tg.start())
            assert tg._started is False
            assert tg.send_text_sync("test suppressed") is False

        r_pub = client.get("/api/notifications/push/public-key")
        assert r_pub.status_code == 200, r_pub.text
        pub_data = r_pub.json()
        assert len(pub_data["vapid_public_key"]) > 30
        assert pub_data["telegram_ui_hidden"] is True
        assert pub_data["telegram_enabled"] is False
        print("[PASS] 4. TELEGRAM_ENABLED=false disables polling & exposes telegram_ui_hidden + VAPID public key")

        # 5. Web Push 410 Gone auto-deactivates subscription
        with db_session() as db:
            ensure_vapid_keys(db)
            user_row = db.query(User).filter(User.is_active.is_(True)).first()
            sub = PushSubscription(
                user_id=user_row.id,
                endpoint=f"https://web.push.apple.com/test_410_{suffix}",
                p256dh="BEl62iUYgUivxIkv69yViEuiBIa-Ib9-SkvMeAtA3LFgDzkrxZJjSgSnfckjBJuBkr3qBUYIHBQFLXYp5Nksh8U",
                auth="tBHItJI5svbpez7KI4CCXg",
                device_label="Test iPhone 410",
                platform="ios_pwa",
                is_active=True,
            )
            db.add(sub)
            db.commit()
            db.refresh(sub)
            sub_id = sub.id
            created_sub_ids.append(sub_id)

        from pywebpush import WebPushException

        exc_410 = WebPushException("Gone", response=SimpleNamespace(status_code=410))
        with patch("pywebpush.webpush", side_effect=exc_410):
            delivered = dispatch_web_push_sync(
                notification_id=n_fall_id,
                title="Test 410",
                body="Should deactivate",
                category="fall",
                severity="red",
                deep_link="/?open=notifications",
                unread_count=1,
                only_device_id=sub_id,
            )
            assert delivered == 0

        with db_session() as db:
            sub_after = db.query(PushSubscription).filter(PushSubscription.id == sub_id).first()
            assert sub_after is not None and sub_after.is_active is False
        print("[PASS] 5. Web Push 410 Gone automatically deactivates stale subscription")

    finally:
        with db_session() as db:
            st = db.query(SystemState).filter(SystemState.id == 1).first()
            if st is not None:
                st.house_mode = orig_mode
                st.panic_active_until = orig_panic
                st.updated_by = orig_updated_by
                db.add(st)
            if created_sub_ids:
                db.query(PushSubscription).filter(PushSubscription.id.in_(created_sub_ids)).delete(
                    synchronize_session=False
                )
            if created_notif_ids:
                db.query(Notification).filter(Notification.id.in_(created_notif_ids)).delete(
                    synchronize_session=False
                )
            if created_event_ids:
                db.query(Event).filter(Event.id.in_(created_event_ids)).delete(
                    synchronize_session=False
                )
            cam = db.query(Camera).filter(Camera.id == cam_id).first()
            if cam:
                db.delete(cam)
            if temp_user_id is not None:
                u = db.query(User).filter(User.id == temp_user_id).first()
                if u:
                    db.delete(u)
            db.commit()

    print("\nALL 5 WEB-FIRST NOTIFICATION & VAPID PUSH TESTS PASSED!")
    return 0


if __name__ == "__main__":
    sys.exit(main())

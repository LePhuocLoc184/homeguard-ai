# HomeGuard AI — Security Audit 2026 (Đối chiếu Frigate 2025–2026 & OWASP)

> **Ngày kiểm toán:** `2026-12-30` | **Phạm vi:** Read-only audit toàn bộ mã nguồn `backend/app/`, `backend/scripts/`, `frontend/src/`, `simulator/`, `deploy/`, `docker-compose.yml` tại `main` (`919be29`, đã merge `feat/ui-ux-v2` `246f749`).
> **Trạng thái kiến trúc:** `Single-Household Ready` | **Multi-Tenant SaaS:** `Chưa bật RLS`.

---

## 1. Tóm tắt điều hành (Executive Summary)

- Hệ thống đã có nền tảng phòng thủ tốt cho mô hình **1 hộ gia đình / 1 cửa hàng**: PostgreSQL 17 dual-role (`homeguard_migrator` vs `homeguard_app` với `audit_logs` Append-Only), `scrypt` + HMAC HttpOnly Cookie, CSRF Double-Submit, Sudo `428`, TOTP 2FA, SSRF Guard, và vừa vá cứng Web Push VAPID (kiểm tra khóa P-256 + allowlist subdomain + DNS công khai + `max_redirects=0`).
- **Không** tồn tại bề mặt tấn công sidecar `mediamtx`/`go2rtc` hoặc `exec:`/`ffprobe` backend như các lỗ hổng phổ biến trên NVR mã nguồn mở.
- Còn **5 điểm `MỘT PHẦN`** cần gia cố theo mức ưu tiên `P1` → `P2` trước khi mở rộng triển khai ngoài gia đình.

---

## 2. Ma trận đối chiếu theo lớp lỗ hổng (Frigate 2025–2026 & OWASP)

| # | Lớp lỗ hổng / Hạng mục | Đánh giá | Ưu tiên | Bằng chứng mã nguồn (`file:line`) |
|---|---|---|---|---|
| 1 | **RBAC theo ID thay vì tên camera & Sudo `428` trên API dọn dữ liệu** (Anti-IDOR / Destructive Ops Guard) | `ĐẠT` | — | `backend/app/routers/cameras.py:88-255`, `backend/app/routers/admin.py:664-765`, `backend/app/routers/events.py:514-550`, `backend/app/routers/notifications.py:159-208` |
| 2 | **Thu hồi Session khi đổi mật khẩu / 2FA / hạ quyền user** | `MỘT PHẦN` | `P1` | `backend/app/routers/auth.py:416-479, 574-606`, `backend/app/services/auth_service.py:460`, `backend/app/routers/admin.py:725-741` |
| 3 | **Lộ URL / Secret / Token trong Log & API** | `ĐẠT` | — | `backend/app/main.py`, `backend/app/routers/cameras.py:121-158`, `simulator/rtsp_bridge.py:35-41` |
| 4 | **Path Traversal (Media / Purge Storage / SPA Static / Export ZIP / Backup Restore / FTP)** | `MỘT PHẦN` | `P1` | `backend/app/routers/media.py:29-35`, `backend/app/services/event_service.py:597-688`, `backend/app/main.py:218-241`, `backend/app/routers/admin.py:535-596`, `backend/app/services/ingestion_service.py:119, 252, 295`, `backend/app/services/camera_service.py:67-76` |
| 5 | **Proxy API Sidecar (`mediamtx`/`go2rtc`) & `exec:`/`source` Injection** | `ĐẠT` | — | `docker-compose.yml:1-131`, `simulator/rtsp_bridge.py` |
| 6 | **CSRF / Origin / Host Header / Security Headers** | `MỘT PHẦN` | `P2` | `backend/app/services/auth_service.py:429-437`, `backend/app/main.py:160-191` |
| 7 | **SSRF trên toàn bộ Outbound Calls (Web Push, Webhook, Vision LLM)** | `MỘT PHẦN` | `P1` | `backend/app/services/notification_service.py:217, 252-253, 349-350`, `backend/app/services/security_utils.py:39-118, 150-248`, `backend/app/services/escalation_service.py:46-55`, `backend/app/ai_pipeline/vision_llm.py:440-445` |
| 8 | **Rate Limit / Persistent Lockout Brute-Force (Web, FTP, Sudo, Ingest)** | `MỘT PHẦN` | `P2` | `backend/app/routers/auth.py:238-286, 346-390`, `backend/app/services/ftp_server.py:60-105`, `backend/app/services/ingestion_service.py:423-428` |

---

## 3. Phân tích chi tiết từng hạng mục & Hướng vá

### 3.1. RBAC theo ID thay vì tên camera — `ĐẠT`
- **Hiện trạng:** Mọi endpoint thao tác camera (`PATCH /{camera_id}`, `POST /{camera_id}/rotate-credentials`, `PUT /{camera_id}/roi`, `POST /{camera_id}/add-ignore-zone`, `POST /{camera_id}/snooze`, `POST /{camera_id}/maintenance`, `DELETE /{camera_id}` tại `backend/app/routers/cameras.py:88-255`) đều tra cứu theo khóa chính `camera_id` qua `camera_service.get_camera(db, camera_id)`, không dùng `camera.name` có thể chỉnh sửa. Thao tác quản trị hệ thống/người dùng/token và API dọn dữ liệu (`POST /api/events/purge` tại `events.py:514-550`, `POST /api/notifications/clear` tại `notifications.py:159-208`) khóa bởi `require_admin`, CSRF Double-Submit và `is_sudo_active` (`HTTP 428`), đồng thời bảng `audit_logs` vẫn giữ **Append-Only** (role `homeguard_app` bị thu hồi `UPDATE`/`DELETE`/`TRUNCATE`).
- **Giới hạn đã ghi nhận:** Kiến trúc hiện là `Single-Household Ready` — mọi `viewer` đã đăng nhập trong hộ gia đình đều xem được camera/sự kiện chung vì chưa bật Row-Level Security (RLS) đa khách thuê.

### 3.2. Thu hồi Session khi đổi mật khẩu / 2FA / hạ quyền — `MỘT PHẦN` (`P1`)
- **Điểm đạt:** `change_password` (`backend/app/routers/auth.py:574-606`) tăng `user.token_version += 1`, đặt `revoked_at` cho toàn bộ `UserSession` cũ và cấp phiên mới; `auth_service.py:460` từ chối token có `tv != user.token_version`.
- **Điểm thiếu:**
  1. `enable_2fa` (`backend/app/routers/auth.py:416-453`) xoay phiên hiện tại nhưng không thu hồi các phiên khác đã đăng nhập từ trước.
  2. `disable_2fa` (`backend/app/routers/auth.py:456-479`) yêu cầu `require_sudo` nhưng không tăng `user.token_version` hay thu hồi phiên.
  3. `update_user` (`backend/app/routers/admin.py:725-741`) đã tăng `target.token_version += 1` khi khóa tài khoản (`is_active=False`), đổi `role`, hoặc `reset_password`, nhưng chưa cập nhật `UserSession.revoked_at` trong DB.
- **Hướng vá ngắn:** Viết helper `revoke_all_user_sessions(db, user, keep_session_id=None)` vừa tăng `user.token_version += 1` vừa set `revoked_at = now` trên `UserSession`, gọi trong `enable_2fa`, `disable_2fa`, và `update_user`.

### 3.3. Lộ URL / Secret / Token trong Log & API — `ĐẠT`
- `backend/app/main.py` giữ logger `httpx` ở mức `WARNING` để không ghi URL chứa `TELEGRAM_BOT_TOKEN` hoặc API key.
- `backend/app/routers/cameras.py:121-158` chỉ trả mật khẩu FTP và `ingest_token` đã giải mã khi `secrets_unlocked=True` (qua Sudo `428`).
- `simulator/rtsp_bridge.py:35-41` dùng `mask_url()` ẩn `user:pass@` trong mọi dòng log.
- `vapid_private_key_enc`, `vision_api_key_enc`, `webhook_escalation_url_enc`, `totp_secret_enc` đều mã hóa Fernet trong DB.

### 3.4. Path Traversal (Media / Export ZIP / Backup Restore / FTP) — `MỘT PHẦN` (`P1`)
- **Điểm đạt:**
  - `backend/app/routers/media.py:29-35`: từ chối `\x00` và ép `target.is_relative_to(base_dir)` + `target.is_file()`.
  - `backend/app/services/event_service.py:597-688` (`_collect_event_storage_paths` + `purge_events`): khi xóa sự kiện hàng loạt, chuẩn hóa `resolve()` và kiểm tra `is_relative_to(settings.storage_dir.resolve())` trước khi xóa tệp ảnh `raw`/`annotated`/`thumbnail` trên đĩa.
  - `backend/app/main.py:218-241` (`serve_spa`): kiểm tra `candidate.is_relative_to(dist_root)` và trả `404 Not Found` cho mọi đường dẫn `/assets/*`, `/api/*`, `/storage/*` hoặc file tĩnh (`.js`, `.css`, `.png`...) không tồn tại trên đĩa thay vì trả `index.html`.
  - `backend/app/routers/admin.py:535-596` (`restore_backup_archive`): chỉ đọc đúng 1 entry `zf.read("data/homeguard.db")` vào file tạm và kiểm tra `PRAGMA integrity_check` (không gọi `zf.extractall()`), tránh ZipSlip.
  - `backend/app/services/ingestion_service.py:119, 252, 295`: `_sanitize_filename` chuẩn hóa tên file upload HTTP/FTP; `ftp_server.py` chroot từng camera.
- **Điểm hở (`P1`):** `storage_url_to_path` tại `backend/app/services/camera_service.py:67-76` khi chuỗi không bắt đầu bằng `/storage/` sẽ resolve `(PROJECT_ROOT / p).resolve()` mà chưa kiểm tra `is_relative_to(storage_dir)`. Tuy hiện chỉ đọc đường dẫn do server ghi vào DB (`events.py:583-622`), vẫn cần ép `is_relative_to` làm chốt phòng thủ sâu.

### 3.5. Proxy API Sidecar (`mediamtx`/`go2rtc`) & `exec:`/`source` Injection — `ĐẠT`
- `docker-compose.yml:1-131` không chạy `mediamtx` hay `go2rtc`.
- `simulator/rtsp_bridge.py` chỉ dùng `cv2.VideoCapture` + `urllib.request.urlopen`, không chạy `subprocess`/shell `exec:`.
- Backend không có endpoint gọi `ffprobe`/mở socket RTSP từ URL người dùng nhập (`CameraSetupWizard.jsx` sinh RTSP URL 100% trên trình duyệt).

### 3.6. CSRF / Origin / Host Header / Security Headers — `MỘT PHẦN` (`P2`)
- **Điểm đạt:** `backend/app/services/auth_service.py:429-437` kiểm tra `Origin` (khi header có mặt) + CSRF Double-Submit Cookie (`X-CSRF-Token`). `backend/app/main.py:160-191` gắn `nosniff`, `DENY`, `Referrer-Policy`, `Permissions-Policy`, `CSP`, `HSTS`.
- **Điểm thiếu (`P2`):** `backend/app/main.py` chưa gắn `TrustedHostMiddleware` (nếu chạy trực tiếp không qua Caddy/Nginx reverse proxy có thể bị giả mạo header `Host` khi sinh liên kết/redirect).
- **Hướng vá ngắn:** Thêm `TrustedHostMiddleware` đọc danh sách host từ `PUBLIC_BASE_URL` / `ALLOWED_HOSTS` khi `APP_ENV=production`.

### 3.7. SSRF trên Outbound Calls (Web Push, Webhook, Vision LLM) — `MỘT PHẦN` (`P1`)
- **Web Push (`ĐẠT`):** `backend/app/services/notification_service.py:217, 252-253, 349-350` & `backend/app/services/security_utils.py:90-248` (`validate_web_push_keys` tại `:150`, `validate_vapid_subject` tại `:170`, `validate_push_endpoint` tại `:215`) đã vá kiểu `GHSA-6hh9-gv48-g8q6` và `GHSA-w3c4-957q-2jw4`: kiểm tra khóa P-256 (`65B 0x04`, `auth 16B`), allowlist đúng ranh giới nhãn domain push, kiểm tra IP công khai (`is_global`, chặn `ipv4_mapped`), `max_redirects=0`, và kiểm tra lại lúc gửi + cô lập lỗi từng thiết bị.
- **Webhook & Vision LLM (`MỘT PHẦN` — `P1`):** `escalation_service.py:46-55` và `vision_llm.py:440-445` gọi `validate_outbound_url` (`security_utils.py:39-87`) trước `httpx.Client` (mặc định `follow_redirects=False`), nhưng:
  1. `security_utils.py:78-80` bỏ qua `socket.gaierror` (`pass`) trong `validate_outbound_url`.
  2. Không ghim IP đã resolve khi mở kết nối (nguy cơ DNS rebinding TOCTOU).
- **Hướng vá ngắn:** Tách cờ `strict_dns=True` khi gửi thật cho `validate_outbound_url` và áp dụng transport/verify IP kết nối tương tự Web Push.

### 3.8. Rate Limit / Persistent Lockout Brute-Force — `MỘT PHẦN` (`P2`)
- **Điểm đạt:** `backend/app/routers/auth.py:238-286` (Web Login) và `backend/app/services/ftp_server.py:60-105` (FTP) dùng `check_persistent_lockout` theo `(ip, scope, username)` trả HTTP `429`; `ingestion_service.py:423-428` có rate-limit `min_ingest_interval_ms` theo camera.
- **Điểm thiếu (`P2`):** `POST /api/auth/reauth` (`auth.py:346-390`) chưa áp dụng `check_persistent_lockout` khi thử sai mật khẩu/OTP nhiều lần; `POST /api/ingest/{camera_id}` chưa chặn tạm IP khi spam `bad_token` liên tiếp.
- **Hướng vá ngắn:** Gắn `check_persistent_lockout(..., scope="sudo")` vào `/api/auth/reauth` và lockout nhẹ theo IP cho `bad_token` tại `ingest.py`.

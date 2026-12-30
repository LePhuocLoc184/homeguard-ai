# HomeGuard AI — Tech Debt & Reliability Backlog

> **Ngày kiểm kê:** `2026-12-30` | **Phạm vi:** Read-only code audit trên `backend/app/` & `frontend/src/` tại `main` (`919be29`, đã merge `feat/ui-ux-v2`).

---

## 0. Các hạng mục đã xử lý (`Đã xong` trong UI/UX v2 & Security Hardening)

| Hạng mục | Trạng thái | Kết quả thực tế trong mã nguồn |
|---|---|---|
| **Lỗi màn hình đen khi chuyển trang SPA** (`EventTimeline.jsx`, `App.jsx`, `main.jsx`, `sw.js`, `main.py`) | **Đã xong** | Gỡ 4 khối `uiProfile === 'family'` bị chèn nhầm vào `useEffect`/`map` trong `EventTimeline.jsx`; bọc `<main>` bằng [ErrorBoundary.jsx](../frontend/src/components/ui/ErrorBoundary.jsx); thêm `vite:preloadError` (`sessionStorage` 15s guard) trong `main.jsx`; nâng cấp `sw.js` lên `homeguard-shell-v2` (network-first HTML); FastAPI SPA trả `404` cho `/assets/*` & file tĩnh thiếu. |
| **Sidebar bị kéo dài đẩy nút `Đăng xuất` xuống đáy trang** (`App.jsx`) | **Đã xong** | Khóa wrapper desktop bằng `md:h-[100dvh] md:overflow-hidden` và cho riêng `<main>` cuộn dọc (`md:overflow-y-auto`), kiểm chứng giữ vị trí nút `Đăng xuất` qua `frontend/tests/ui-audit.mjs`. |
| **`AdminSystemView.jsx` cuộn quá dài & bảng audit không phân trang** | **Đã xong** | Tái cấu trúc thành 5 tab ngang (`Hệ thống`, `Người dùng & Bảo mật`, `Dọn dẹp & Dung lượng`, `Nhật ký kiểm toán` phân trang `20/trang`, `Công cụ & Giao diện` gồm `TestSimulator`). |
| **Thumbnail ảnh vỡ đè chữ `alt` & cảnh báo SSE/FTP Host** (`EventTimeline.jsx`, `CameraSetupWizard.jsx`) | **Đã xong** | Bổ sung state `brokenImgIds` fallback sang khung `VideoOff`; Wizard cảnh báo rõ `FTP_PUBLIC_HOST=localhost:2121`, hỗ trợ chọn nhanh `IP LAN`/`localhost`/`Tailscale`, xuất `curl.exe` Windows PowerShell và tính độ tươi SSE theo timestamp thật (`> 15 phút` / `OFFLINE`, kèm nguồn `WEBCAM`/`RTSP`/`FTP`/`HTTP`). |
| **Chốt bảo mật Web Push (`GHSA-6hh9-gv48-g8q6` & `GHSA-w3c4-957q-2jw4`)** (`security_utils.py`, `notification_service.py`, `notifications.py`) | **Đã xong** | Kiểm tra EC P-256 (`p256dh` `65B 0x04` + `auth` `16B`), allowlist subdomain push, public DNS + `max_redirects=0`, validation `VAPID_SUBJECT`, test PASS `5/5` trong `test_web_notifications.py`. |

---

## 1. Bảng tổng hợp Tech Debt còn mở (Xếp theo mức độ tác động)

| # | Mức tác động | Hạng mục & Vị trí (`file:line`) | Vấn đề thực tế trong mã nguồn | Hướng xử lý khuyến nghị |
|---|---|---|---|---|
| 1 | **Cao** | **God-service & khối xử lý dài** (`backend/app/services/ingestion_service.py` — `1.378` dòng; `vision_llm.py` — `966` dòng; `routers/admin.py` — `905` dòng; `assistant_service.py` — `881` dòng) | `_execute_pipeline` trong `ingestion_service.py` ôm trọn Storm Limit, Decode/EXIF, Tamper, Illumination Guard, AI Pipeline, Incident Correlation (`:784-802`), Burst Grouping, Smart LLM Cascade, lưu DB, SSE & Notification. Khó unit-test từng bước và dễ xung đột khi mở rộng Multi-Tenant. | Tách thành các module nhỏ single-purpose (`storm_guard.py`, `incident_correlator.py`, `cascade_dispatcher.py`) với interface rõ ràng. |
| 2 | **Cao** | **Thu hồi Session chưa đồng bộ khi đổi 2FA / cập nhật user** (`backend/app/routers/auth.py:416-479`, `admin.py:725-741`) | `enable_2fa` chỉ xoay session hiện tại (giữ nguyên các session cũ khác); `disable_2fa` không tăng `user.token_version`; `update_user` tăng `token_version` nhưng không đặt `UserSession.revoked_at` trong DB. | Tạo helper `revoke_all_user_sessions(db, user, keep_session_id=None)` vừa tăng `token_version` vừa set `revoked_at = now`. |
| 3 | **Cao** | **`storage_url_to_path` thiếu chặn `is_relative_to` cho path ngoài `/storage/`** (`backend/app/services/camera_service.py:67-76`) | Nếu chuỗi không bắt đầu bằng `/storage/`, hàm resolve `(PROJECT_ROOT / p).resolve()` mà không kiểm tra `is_relative_to(storage_dir)`. | Ép kiểm tra `is_relative_to(settings.storage_dir.resolve())` cho mọi nhánh resolve. |
| 4 | **Vừa** | **Edge-case lịch theo ngày qua nửa đêm** (`backend/app/services/rule_engine.py:114-128`) | `evaluate_camera_schedule` với `start="22:00"`, `end="06:00"`, `days=[4]` (Thứ 6) chỉ kiểm tra `weekday in days` của hiện tại; sang `01:00` sáng Thứ 7 (`weekday=5`), quy tắc bị tắt sớm thay vì nối tiếp cửa sổ tối Thứ 6. | Khi `start > end` và `hhmm <= end`, kiểm tra `(weekday - 1) % 7 in days`. |
| 5 | **Vừa** | **Tải toàn bộ bản ghi vào RAM thay vì SQL aggregate** (`backend/app/services/scheduler_service.py:32-44`) | `build_daily_digest_text` gọi `.all()` lấy toàn bộ `Event` trong ngày để đếm `RED`/`YELLOW`/`GREEN`/`fall`/`fp` bằng Python thay vì `COUNT(*) FILTER (...)` trên PostgreSQL. | Dùng 1 câu SQL `func.count()` + `case(...)` để giảm RAM khi có hàng nghìn sự kiện/ngày. |
| 6 | **Vừa** | **`validate_outbound_url` yếu hơn `validate_push_endpoint`** (`backend/app/services/security_utils.py:37-82` vs `:85-118`) | `validate_outbound_url` cho qua `socket.gaierror` (`pass`) và không kiểm tra `ipv4_mapped` hay ghim IP kết nối như `_build_safe_push_session` của Web Push. | Đồng bộ `_is_public_global_ip` + cờ `strict_dns=True` khi gửi Webhook / LLM thật. |
| 7 | **Vừa** | **`HotCache` & `SSEHub` singleton chưa gắn `tenant_id`** (`cache_service.py:72-95`, `sse_service.py:13-55`) | Key phẳng theo `camera_id`/`event_id` và `Set[asyncio.Queue]` dùng chung toàn cục — là blocker bắt buộc phải tách trước khi bật Multi-Tenant RLS. | Refactor key có tiền tố `tenant_id` theo [MULTI_TENANT_RLS_DESIGN.md](MULTI_TENANT_RLS_DESIGN.md). |
| 8 | **Thấp** | **Thiếu Lockout trên `/api/auth/reauth` & `TrustedHostMiddleware`** (`auth.py:346-390`, `main.py`) | `sudo_reauth` ghi `audit_logs` `sudo_failed` nhưng chưa khóa tạm theo IP khi đoán mật khẩu/2FA; `main.py` chưa có `TrustedHostMiddleware` nếu chạy không qua reverse proxy. | Gắn `check_persistent_lockout(..., scope="sudo")` và bật `TrustedHostMiddleware` ở `APP_ENV=production`. |
| 9 | **Thấp** | **Playwright / Chromium chưa cài sẵn trên máy Windows dev** (`frontend/tests/ui-audit.mjs`) | Script audit 3 viewport & visual regression đã hoàn thiện và thoát mã `0` kèm hướng dẫn cài khi thiếu browser, chưa chụp ảnh tự động trong CI. | Cài `playwright` + Chromium tạm hoặc thêm job CI headless chạy `ui-audit.mjs`. |

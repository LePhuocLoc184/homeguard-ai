# HomeGuard AI (Phase 1–8.5 + UI/UX v2 — Web-First & iPhone PWA)

> **Trạng thái kiến trúc:** `Single-Household Ready` | **Multi-Tenant SaaS:** `Chưa bật RLS` *(dành cho 1 hộ gia đình hoặc 1 cửa hàng quen dùng chung trên 1 server).*
> **Ngày đồng bộ tài liệu:** `2026-12-30` (nhánh `main` đã merge `feat/ui-ux-v2`).

Hệ thống giám sát an ninh gia đình thông minh chạy nhẹ 24/7 trên **Cloud VPS cấu hình thấp (1–2 vCPU, 1–2 GB RAM, không GPU)** theo kiến trúc **Event-Driven (Push)** qua **FTP/FTPS**, **HTTP Upload** hoặc **RTSP/Snapshot Bridge** tùy chọn, cập nhật real-time xuống giao diện qua **SSE (`GET /api/stream/events`, không dùng WebSocket)** và đẩy thông báo nền qua **W3C Web Push (VAPID)**. Tài liệu kiến trúc chi tiết nằm tại [docs/PROJECT_SNAPSHOT.md](docs/PROJECT_SNAPSHOT.md).

---

## Tính năng nổi bật (Đã kiểm chứng trong mã nguồn)

- **Đa nguồn nhận ảnh không khóa hãng camera:** Embedded FTP/FTPS (`pyftpdlib`, chroot từng camera, hỗ trợ thư mục con nhiều tầng, `.txt` FTP test, khóa brute-force theo `(IP, username)`), endpoint HTTP `POST /api/ingest/{camera_id}` (multipart nhiều tên field, raw binary, Bearer/`X-Camera-Token`, EXIF transpose, BMP→JPEG), kèm Bridge RTSP/HTTP Snapshot tùy chọn (`simulator/rtsp_bridge.py`).
- **Tuyến 1 — Thị giác Offline thuần CPU (`onnxruntime`, không PyTorch):**
  - Illumination Guard (bỏ qua đổi sáng đồng loạt do đèn IR/pha khi cạnh Sobel ổn định) + Static Frame-Diff Skip + Camera Tamper Detection (che ống kính, mờ, xê dịch góc).
  - Adaptive Backlight + CLAHE/Gamma ban đêm; `yolo11n` / `yolo11s` ONNX + 2-Pass Zoom Re-check; Multi-Frame IoU Tracker (lọc bóng ma 1 frame).
  - Zone Studio (`forbidden`, `warning`, `ignore`, `privacy`, vạch ảo `tripwire` đếm Vào/Ra, Heatmap 7 ngày `32x18`, Package Watch có trạng thái, tự gợi ý `ignore` từ cụm báo nhầm lặp 14 ngày).
  - Face ID (OpenCV YuNet + SFace TTA, Quality-Weighted Voting, Anti-Spoof 2D FFT/Moiré heuristic, gắn nhãn sáng mẫu `dark`/`normal`/`bright`, Active Learning gợi ý 1 chạm giữ nguyên `RED`).
  - Cross-Camera HSV Appearance Re-ID (`60-D`) nối chuỗi `incident_id`, Offline Fall Pose (`pose_estimator.py`, tùy chọn `yolo11n-pose.onnx`), và chấm điểm rủi ro offline (`0–100`).
- **Tuyến 2 — Smart LLM Cascade & Quản gia AI:**
  - Mặc định `VISION_LLM_GATE_MODE=ambiguous_only`: Tuyến 1 tự xử lý `0` token các ca rõ ràng, chỉ gọi Vision LLM (`gemini` / `openai_compatible` / `mock`) cho ca mập mờ/nguy cơ cao kèm ảnh crop + JSON ngữ cảnh 10 phút, khử trùng Burst & Re-ID, dự trữ lượt cuối ngày cho `RED`, và nút bấm tay **`Phân tích sâu bằng AI`**.
  - **Quản gia AI Hub (`AssistantChat.jsx`):** Hybrid Tool-Calling chỉ-đọc (5 tools an toàn, không sinh SQL), nhớ hội thoại 6 lượt, thanh chip lệnh nhanh (`Trạng thái`, `Ở nhà`, `Ban đêm`, `Báo cáo hôm nay`...) và rich cards bấm trực tiếp trong chat.
- **Web-First Notification Center & Web Push (iPhone PWA):**
  - Mặc định tắt & ẩn Telegram (`TELEGRAM_ENABLED=false`, `TELEGRAM_UI_HIDDEN=true`, giữ nguyên `telegram_bot.py` & cột DB để bật lại bất kỳ lúc nào).
  - Trung tâm Thông báo hợp nhất (`NotificationDrawer.jsx`) với nút xóa từng thông báo + menu **`Dọn gọn ▾`**, `sw.js` (`homeguard-shell-v2`, network-first HTML + không cache `/api/*`/`/assets/*`), W3C Web Push (VAPID), đồng bộ badge đỏ icon app (`setAppBadge`) và nút thao tác nhanh (`Đã xem`, `Tạm tắt 15p`, `Báo nhầm`, `Lưu sao`, `Bật Ban đêm`, `Tắt SOS`).
- **Giao diện UI/UX v2 (Electric Indigo, Dual-Theme & Chế độ `Gia đình` / `Quản trị`):**
  - **2 chế độ sử dụng (`ui_profile`):** **`Gia đình`** (mặc định tối giản cho người lớn tuổi: 3 tab lớn `Trang chủ`/`Nhật ký`/`Hỏi đáp`, nút to, nhãn đời thường, toast giữ `6.5s`, hỗ trợ **`Chữ: Vừa/To`**) và **`Quản trị`** (đầy đủ 8 mục; giữ sẵn cấu trúc preset `shop` trong `uiLabels.js` ở trạng thái chờ bật).
  - **`Quản trị & Cài đặt` 5 tab gọn gàng (`AdminSystemView.jsx`):** `Hệ thống`, `Người dùng & Bảo mật`, **`Dọn dẹp & Dung lượng`** (xem dung lượng đĩa, dọn sự kiện/thùng rác có xem trước `dry_run` + giữ sao mặc định + Sudo `428`, Orphan GC, dọn thông báo; giữ nguyên `audit_logs` Append-Only), `Nhật ký kiểm toán` (phân trang `20/trang`), `Công cụ & Giao diện` (gồm `TestSimulator`).
  - **Cứng hóa điều hướng SPA:** `ErrorBoundary` bọc vùng nội dung chính, tự reload 1 lần khi lệch hash chunk (`vite:preloadError`), FastAPI trả `404` cho `/assets/*` thiếu thay vì trả `index.html`, và Shell desktop `100dvh` giữ nút `Đăng xuất` cố định đáy cột trái.
- **Bảo mật & PostgreSQL 17 Dual-Role:** `homeguard_migrator` vs `homeguard_app` (**append-only `audit_logs`** nối chuỗi SHA-256), `scrypt`, HMAC HttpOnly Session Cookie, CSRF Double-Submit, TOTP 2FA + Recovery Codes, Sudo Re-Auth 5 phút, SSRF Guard (cho cả Webhook lẫn Web Push endpoint, kiểm tra khóa EC P-256 `p256dh`/`auth`, chặn redirect), Fernet Secrets, CSP/HSTS & Signed Media URLs.

---

## Tech Stack & Cấu trúc thư mục rút gọn

- **Backend:** Python 3.11.9, FastAPI, SQLAlchemy 2, PostgreSQL 17 (`psycopg[binary]`, SQLite fallback khi dev), `onnxruntime`, `opencv-python-headless`, `pyftpdlib`, `pywebpush`, `cryptography`, `httpx`.
- **Frontend:** React 18, Vite 6, Tailwind CSS 3 (`postcss 8.4.49`), Lucide Icons, Dual-Theme (*Warm Clean Paper* Sáng mặc định & *Carbon Obsidian* Tối), PWA Service Worker (`sw.js`) + icon PNG (`180/192/512`).

```text
homeguard-ai/
├── backend/
│   ├── app/              # FastAPI routers, services (AI queue, notifications, auth...), ai_pipeline (ONNX)
│   ├── models/           # yolo11n.onnx (+ tùy chọn yolo11s/yolo11n-pose), YuNet & SFace ONNX
│   ├── scripts/          # download_*, generate_*, migrate_sqlite_to_pg.py, backup_pg.py, security_check.py, test_*.py
│   ├── requirements.txt  # Runtime gọn (không PyTorch)
│   └── requirements-export.txt # Chỉ dùng trên PC để export YOLO .pt -> .onnx
├── frontend/
│   ├── public/           # sw.js, manifest.webmanifest, theme-init.js, icons/*.png
│   └── src/              # App.jsx, NotificationDrawer, AssistantChat, CommandCenter, EventTimeline, CameraManager...
├── deploy/               # Caddyfile.example & postgres/init-roles.sh
├── docs/                 # PROJECT_SNAPSHOT.md, CAMERA_SETUP_GUIDE.md, SECURITY_AUDIT_2026.md, TECH_DEBT_BACKLOG.md, THIRD_PARTY_NOTICES.md, MULTI_TENANT_RLS_DESIGN.md, BETA_AND_PRIVACY_PLAN.md
├── simulator/            # send_test.py (webcam/folder) & rtsp_bridge.py
├── Dockerfile
└── docker-compose.yml
```

---

## Khởi chạy nhanh bằng Full Docker Compose

> **Lưu ý an toàn:** Không chạy `docker compose down -v` vì sẽ xóa volume dữ liệu `pg_data` của PostgreSQL.

1. **Tạo file `.env` từ mẫu và sinh khóa bảo mật** (không ghi đè `.env` đang có):
   ```powershell
   Copy-Item .env.example .env
   .\backend\.venv\Scripts\python.exe backend\scripts\generate_env_secrets.py
   ```
   Dán các khóa (`AUTH_SECRET_KEY`, `SECRETS_ENCRYPTION_KEY`, mật khẩu `POSTGRES_*`) vào `.env`. Trỏ `DATABASE_URL` về `@postgres:5432` dùng role `homeguard_app` và `MIGRATION_DATABASE_URL` dùng role `homeguard_migrator`.

2. **Tải model AI ONNX vào `backend/models/`:**
   ```powershell
   .\backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py
   .\backend\.venv\Scripts\python.exe backend\scripts\download_yolo_model.py --variant yolo11n
   # Tùy chọn bật Offline Fall Pose (chạy 1 lần trên PC có gói requirements-export.txt):
   .\backend\.venv\Scripts\python.exe backend\scripts\download_yolo_model.py --pose
   ```

3. **Build và khởi chạy Full Stack (trên Linux VPS nhớ `chown` trước):**
   ```bash
   # Trên Linux VPS chạy 1 lần: sudo chown -R 1000:1000 data storage ftp_root backend/models
   docker compose up -d --build
   ```
   Mở trình duyệt tại **`http://localhost:8000`** để tạo tài khoản Admin đầu tiên.

*(Nếu nâng cấp từ SQLite `data/homeguard.db` cũ, xem hướng dẫn migrate read-only bằng `backend/scripts/migrate_sqlite_to_pg.py` trong mục CLI bên dưới hoặc `docs/PROJECT_SNAPSHOT.md`.)*

---

## Bộ lệnh vận hành hằng ngày

```powershell
# Xem trạng thái, log real-time & RAM thực tế (Windows PowerShell / Linux Bash)
docker compose ps
docker compose logs -f homeguard
docker stats --no-stream homeguard-ai homeguard-postgres

# Dừng / bật lại (KHÔNG dùng -v)
docker compose stop
docker compose up -d

# Chạy bộ kiểm thử & kiểm tra bảo mật bên trong container
docker compose exec -T homeguard python backend/scripts/test_deep_regression.py
docker compose exec -T homeguard python backend/scripts/test_web_notifications.py
docker compose exec -T homeguard python backend/scripts/test_phase8_vision_cascade.py
docker compose exec -T homeguard python backend/scripts/test_camera_compat.py
docker compose exec -T homeguard python backend/scripts/test_wave2_features.py
docker compose exec -T homeguard python backend/scripts/test_wave3_features.py
docker compose exec -T homeguard python backend/scripts/eval_ai_quality.py --days 14
docker compose exec -T homeguard python backend/scripts/security_check.py

# Sao lưu PostgreSQL mã hóa .hgbackup & kiểm tra file backup
docker compose exec -T homeguard python backend/scripts/backup_pg.py --keep 7
docker compose exec -T homeguard python backend/scripts/backup_pg.py --verify data/pg_backups/<ten_file>.hgbackup

# Giả lập camera từ webcam laptop & bật RTSP Bridge (tùy chọn)
.\backend\.venv\Scripts\python.exe simulator\send_test.py --source webcam --index 0 --mode http --motion --preview
docker compose --profile bridge up -d rtsp-bridge
```

---

## Kết nối Camera thật & Chế độ Gia đình / Quản trị

- **Kết nối đa camera:** Xem hướng dẫn từng hãng (Hikvision, Dahua, Imou/EZVIZ/Tapo/Yoosee/VIGI/Reolink/KBVision, ESP32-CAM HTTP Push, RTSP Bridge, sửa lỗi NAT/Passive FTP & đồng hồ lệch) tại [docs/CAMERA_SETUP_GUIDE.md](docs/CAMERA_SETUP_GUIDE.md) hoặc mở tab **`Kết nối`** trong **Camera & ROI** để chạy **Wizard 4 bước** kèm chẩn đoán SSE real-time.
- **Chuyển chế độ `Gia đình` ↔ `Quản trị` & Cỡ chữ:** Người dùng có quyền `admin` chuyển nhanh giữa **`Gia đình`** (dễ dùng cho ông bà/bố mẹ) và **`Quản trị`** (đầy đủ 8 mục) hoặc chỉnh **`Chữ lớn`** ngay trong **Quản trị & Cài đặt → `Công cụ & Giao diện`** (tài khoản `viewer` mặc định dùng giao diện đơn giản).
- **Dọn dữ liệu an toàn:** Vào **Quản trị & Cài đặt → `Dọn dẹp & Dung lượng`** để xem thống kê đĩa, dọn sự kiện theo Thùng rác/số ngày (có `Xem trước số lượng`, mặc định giữ sự kiện gắn sao, yêu cầu Sudo `428`), chạy Orphan GC hoặc xóa thông báo; bảng `audit_logs` luôn giữ Append-Only để chống xóa dấu vết.

---

## Test trên điện thoại iPhone (Wi-Fi LAN & HTTPS PWA Push)

### Cách A — Test nhanh qua Wi-Fi LAN (`http://<IP_PC>:8000`)
- Phù hợp để xem Live Dashboard, Notification Drawer, Chat Hub, nhận ảnh sự kiện real-time qua SSE.
- Đảm bảo `.env` đang để `COOKIE_SECURE=false` và thêm `http://<IP_PC>:8000` vào `ALLOWED_ORIGINS`, mở cổng TCP `8000` trên Windows Firewall (mạng Private), sau đó chạy `docker compose up -d`.
- **Giới hạn:** Safari trên iOS yêu cầu **HTTPS** mới cho phép `Add to Home Screen` nhận **Web Push** ra màn hình khóa và cấp quyền webcam trình duyệt.

### Cách B — Bật HTTPS thật để nhận Web Push trên iPhone (Tailscale Serve hoặc Cloudflare Tunnel)
1. **Tailscale Serve (khuyên dùng cho gia đình, không mở port Router):**
   ```powershell
   # Cài Tailscale trên PC/VPS & iPhone, đăng nhập cùng tài khoản, rồi chạy:
   tailscale serve --bg 8000
   ```
   *(Hoặc dùng `cloudflared tunnel --url http://localhost:8000` để lấy URL `https://...` tạm thời.)*
2. Cập nhật `.env` (ghi **URL thật, không giữ dấu `< >`**), ví dụ với Tailscale Serve `https://loc.tail5ad172.ts.net`:
   - `PUBLIC_BASE_URL=https://loc.tail5ad172.ts.net`
   - `ALLOWED_ORIGINS=https://loc.tail5ad172.ts.net,http://localhost:8000`
   - `COOKIE_SECURE=true` (khi truy cập qua HTTPS)
   - `VAPID_SUBJECT=https://loc.tail5ad172.ts.net` hoặc `mailto:ban@gmail.com` (**không** dùng `.local` vì Apple APNs có thể từ chối `403 BadJwtToken`).
   Sau đó chạy `docker compose up -d`.
3. Trên iPhone mở URL `https://...` bằng **Safari** → chạm **Chia sẻ (Share)** → **Thêm vào MH chính (Add to Home Screen)** → mở icon **HomeGuard** mới ngoài màn hình chính → vào biểu tượng **Chuông** → bánh răng **Cài đặt đẩy** → bấm **`Bật thông báo trên thiết bị này`** → **`Gửi thông báo thử`**.

---

## Bảng cổng mạng (Docker & VPS Firewall)

| Cổng | Giao thức | Dịch vụ | Quy tắc bảo mật |
|---|---|---|---|
| `80` / `443` | TCP | Reverse Proxy HTTPS (Caddy/Nginx) | Mở trên VPS nếu truy cập qua tên miền riêng |
| `8000` | TCP | FastAPI Web + API + SSE (`http://`) | Dùng local/LAN/Tailscale; trên VPS sau Caddy chỉ nên bind `127.0.0.1:8000:8000` |
| `2121` | TCP | Embedded FTP / FTPS Server | Mở cho camera đẩy snapshot (ưu tiên VPN Tailscale/WireGuard hoặc FTPS) |
| `30000-30010` | TCP | FTP Passive Data Ports | Mở kèm cổng `2121` nếu camera đẩy qua Internet/NAT |
| `5432` | TCP | PostgreSQL 17 | **KHÓA KÍN** trong `internal_net` (tuyệt đối không mở ra Internet) |

---

## Checklist triển khai Cloud VPS Production

1. Sinh mới toàn bộ bí mật bằng `generate_env_secrets.py`; xoay `TELEGRAM_BOT_TOKEN` nếu dùng lại Telegram (`TELEGRAM_ENABLED=true`, `TELEGRAM_UI_HIDDEN=false`).
2. Trong `.env`: đặt `APP_ENV=production`, `COOKIE_SECURE=true`, `REQUIRE_CAMERA_TOKEN=true`, `PUBLIC_BASE_URL=https://cam.yourdomain.com`, `ALLOWED_ORIGINS=https://cam.yourdomain.com`, `TRUSTED_PROXIES` đúng IP proxy/Caddy.
3. Tạo tài khoản Admin và bật **2FA TOTP** + lưu **8 Recovery Codes**.
4. Dùng [deploy/Caddyfile.example](deploy/Caddyfile.example) làm mẫu Caddy HTTPS (`flush_interval -1` cho SSE `/api/stream/*`).
5. Bảo vệ FTP bằng WireGuard/Tailscale hoặc mount chứng chỉ FTPS (`FTP_TLS_CERT`/`FTP_TLS_KEY`), và chỉnh quyền thư mục: `sudo chown -R 1000:1000 data storage ftp_root backend/models`.
6. Sau khi chạy `docker compose up -d --build`, xác nhận `security_check.py` đạt **`FAIL=0`**, kiểm tra backup phục hồi bằng `backup_pg.py --verify`, và giữ `YOLO_MODEL_VARIANT=yolo11n` nếu VPS chỉ có 1 GB RAM.

---

## Chạy Dev tách rời (Tùy chọn) & Dọn rác Docker trên Windows

- **Dev tách rời (`uvicorn` + Vite HMR `http://localhost:5173`):**
  ```powershell
  # Lưu ý nếu chạy uvicorn trên Windows vào Postgres Docker cần mở tạm 127.0.0.1:5432:5432 trong docker-compose.yml (hoặc dùng DATABASE_URL SQLite)
  $env:PYTHONPATH = "backend"; .\backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000 --reload
  cd frontend; npm run dev
  ```
- **Dọn Build Cache Docker an toàn (sau khi image chạy ổn, KHÔNG xóa volume `pg_data`):**
  ```powershell
  docker builder prune -f
  docker image prune -f
  ```
- **Thu gọn file đĩa ảo WSL2 (`docker_data.vhdx`) trên Windows** khi `docker system df` đã giảm nhưng ổ `C:` chưa trống lại: thoát Docker Desktop hoàn toàn (`wsl --shutdown`), sau đó mở PowerShell Admin chạy `Optimize-VHD -Path "$env:LOCALAPPDATA\Docker\wsl\disk\docker_data.vhdx" -Mode Full` (hoặc `diskpart` → `compact vdisk`).

---

## Lưu ý bản quyền & Quyền riêng tư

- **Giấy phép AI Model (`AGPL-3.0`):** Trọng số `yolo11n.onnx` / `yolo11s.onnx` (và `yolo11n-pose.onnx` nếu dùng) được export từ Ultralytics YOLO11 nên vẫn chịu ràng buộc giấy phép **`AGPL-3.0`** ngay cả khi container runtime chỉ dùng `onnxruntime` (không cài PyTorch). Phù hợp dùng nội bộ gia đình/cá nhân; nếu đóng gói bán thương mại dạng dịch vụ mạng mà không mở mã nguồn, cần cân nhắc giấy phép thương mại hoặc thay thế bằng model giấy phép mở (`Apache-2.0`/`MIT`). Các model khuôn mặt YuNet (`MIT`) / SFace (`Apache-2.0`) lấy từ `opencv/opencv_zoo`.
- **Quyền riêng tư & Dữ liệu hình ảnh:** Khi lắp đặt tại **cửa hàng, nhà có người giúp việc hoặc nhân viên**, hãy thông báo rõ khu vực có camera giám sát và chỉ bật nhận diện khuôn mặt / lưu bằng chứng khi có sự đồng thuận hợp pháp; bật vùng **Privacy Mask (che đen vĩnh viễn)** ở Zone Studio cho khu vực riêng tư hoặc cửa sổ nhà hàng xóm.

---

## Quy tắc `.gitignore` & Tài liệu liên quan

- **Tuyệt đối không commit lên Git:** `.env`, `data/`, `storage/`, `ftp_root/`, `.venv/`, `frontend/node_modules/`, `frontend/dist/`, `*.db`, `*.pt`, `*.onnx`, `*.hgbackup`.
- **Tài liệu kỹ thuật chi tiết (Schema, API, ENV, Design System, Changelog):** [docs/PROJECT_SNAPSHOT.md](docs/PROJECT_SNAPSHOT.md)
- **Hướng dẫn kết nối đa camera (10 hãng VN, FTP/FTPS, RTSP Bridge):** [docs/CAMERA_SETUP_GUIDE.md](docs/CAMERA_SETUP_GUIDE.md)
- **Kiểm toán bảo mật (Frigate 2025–2026 & OWASP):** [docs/SECURITY_AUDIT_2026.md](docs/SECURITY_AUDIT_2026.md)
- **Danh mục nợ kỹ thuật & độ tin cậy:** [docs/TECH_DEBT_BACKLOG.md](docs/TECH_DEBT_BACKLOG.md)
- **Kiểm kê giấy phép mã nguồn mở & AI Model:** [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md)
- **Thiết kế mở rộng Multi-Tenant PostgreSQL 17 RLS:** [docs/MULTI_TENANT_RLS_DESIGN.md](docs/MULTI_TENANT_RLS_DESIGN.md)
- **Kế hoạch Closed Beta (5–20 hộ/shop) & Quyền riêng tư VN:** [docs/BETA_AND_PRIVACY_PLAN.md](docs/BETA_AND_PRIVACY_PLAN.md)

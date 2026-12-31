# HomeGuard AI (Phase 1–8.5 + UI/UX v2 — Web-First & iPhone PWA)

<p align="center">
  <img src="branding/homeguard-logo-banner.png" alt="HomeGuard AI Logo" width="380" />
</p>

> **Trạng thái kiến trúc:** `Single-Household Ready` | **Multi-Tenant SaaS:** `Chưa bật RLS` *(dành cho 1 hộ gia đình hoặc 1 cửa hàng quen dùng chung trên 1 server).*
> **Ngày đồng bộ tài liệu:** `2026-12-31` (nhánh `main`).

Hệ thống giám sát an ninh gia đình thông minh chạy nhẹ 24/7 trên **Cloud VPS cấu hình thấp (1–2 vCPU, 1–2 GB RAM, không GPU)** theo kiến trúc **Event-Driven (Push)** qua **FTP/FTPS**, **HTTP Upload** hoặc **RTSP/Snapshot Bridge** tùy chọn, cập nhật real-time xuống giao diện qua **SSE (`GET /api/stream/events`, không dùng WebSocket)** và đẩy thông báo nền qua **W3C Web Push (VAPID)**. Tài liệu kiến trúc chi tiết nằm tại [docs/PROJECT_SNAPSHOT.md](docs/PROJECT_SNAPSHOT.md).

---

## Tính năng nổi bật (Đã kiểm chứng trong mã nguồn)

- **Đa nguồn nhận ảnh không khóa hãng camera:** Embedded FTP/FTPS (`pyftpdlib`, chroot từng camera, hỗ trợ thư mục con nhiều tầng, `.txt` FTP test, khóa brute-force theo `(IP, username)`), endpoint HTTP `POST /api/ingest/{camera_id}` (multipart nhiều tên field, raw binary, Bearer/`X-Camera-Token`, EXIF transpose, BMP→JPEG), kèm Bridge RTSP/HTTP Snapshot tùy chọn (`simulator/rtsp_bridge.py`).
- **Tuyến 1 — Thị giác Offline thuần CPU (`onnxruntime`, không PyTorch):**
  - **Per-Class YOLO & Geometry Filter (`detector.py`):** phân ngưỡng riêng theo từng lớp (`person`, xe, thú cưng, kiện hàng), lọc hộp nhiễu siêu nhỏ (`YOLO_MIN_AREA_RATIO`) & mảnh rìa ảnh, kết hợp 2-Pass Zoom Re-check và Multi-Frame IoU Tracker (lọc bóng ma 1 frame).
  - **Frame Quality Telemetry (`image_enhancer.py`, `p50 ≈ 2.6ms`):** đo độ nét Laplacian, độ sáng, ngược sáng để hạ rủi ro ảnh quá mờ/tối thay vì báo đỏ bừa; kết hợp Illumination Guard, Static Frame-Diff Skip và Camera Tamper Detection.
  - **Privacy Mask ưu tiên tuyệt đối:** che đen vĩnh viễn vùng `privacy` ngay trước khi chạy Tamper/Frame-Diff/AI và trước khi xuất dataset huấn luyện.
  - **Active Presence Session & Smart Cooldown (`presence_service.py`):** chống spam triệt để khi chủ nhà xem TV/đi lại liên tục trong khung hình (chế độ `home`/`guest` gộp 1 phiên `600s`/`240s`, chỉ reset sau `180s` vắng người; chế độ `away`/`night`/`vacation` gộp 1 sự kiện + tự nâng cờ `loitering` sau `60s` + nhắc định kỳ `105s`). **Safety Bypass phá cooldown ngay lập tức** khi phát hiện **té ngã**, **thêm người / người lạ mới**, **chạm vùng cấm ROI mới**, **tamper**, **đổi chế độ nhà**, hoặc bật cờ **Luôn chạy AI (`force_ai`)** khi test.
  - **Face ID (`face_recognizer.py`):** OpenCV YuNet + SFace TTA, tự xoay ảnh EXIF khi đăng ký/so khớp ảnh dọc iPhone, bỏ qua khuôn mặt quá nhỏ/quá mờ (`<28px` / `Laplacian < 18`), Quality-Weighted Voting, Anti-Spoof 2D FFT/Moiré heuristic, gắn nhãn sáng mẫu và Active Learning gợi ý 1 chạm.
  - **Zone Studio, Pose & Re-ID:** `forbidden`/`warning`/`ignore`/`privacy`, vạch ảo `tripwire`, Heatmap 7 ngày `32x18`, Package Watch, Cross-Camera HSV Re-ID (`60-D`) nối chuỗi `incident_id`, Offline Fall Pose (`pose_estimator.py`, tùy chọn `yolo11n-pose.onnx`).
- **Tuyến 2 — Smart Offline Engine, Gemini Vision Thích nghi & Quản gia AI:**
  - **Smart Offline Inference Engine (`offline_inference.py`):** chạy khi `VISION_LLM_PROVIDER=mock` và làm tuyến dự phòng tự động khi Gemini lỗi/hết quota (xuất đầy đủ `severity`, `risk_score`, `summary_vi`, `family_summary_vi` không thuật ngữ kỹ thuật).
  - **Gemini Vision Cascade Thích nghi (`vision_llm.py`, `ai_feedback_service.py`):** mặc định `ambiguous_only` + Quota Reserve (`25` lượt cho `RED`) + hoàn quota khi lỗi mạng/`429`; tiêm ngữ cảnh phiên hiện diện + tối đa 6 bài học từ các lần người dùng bấm `Báo nhầm`/`An toàn` (đã lọc chống Prompt Injection trong thẻ `<CAMERA_CONTEXT_DATA>`), ép Structured JSON + Safety Guardrails (không cho phép hạ `té ngã`/xâm nhập vùng cấm xuống `GREEN`).
  - **Quản gia AI Hub (`AssistantChat.jsx`):** Hybrid Tool-Calling chỉ-đọc (5 tools an toàn, không sinh SQL), tự điều chỉnh văn phong theo `ui_profile` (`Gia đình` vs `Quản trị`), nhớ hội thoại 6 lượt, chip lệnh nhanh và rich cards tương tác.
- **Active Learning & Pipeline Training tách khỏi Docker Runtime:**
  - `backend/scripts/export_training_dataset.py` xuất dataset chuẩn YOLO (`images`/`labels` + hard negatives rỗng cho `Báo nhầm`, tự che Privacy Mask, hỗ trợ `--dry-run`); `ml_training/train_detector.py` + `ml_training/requirements-train.txt` chạy riêng trên GPU/Google Colab; `backend/scripts/eval_ai_pipeline.py` benchmark ONNX CPU & kiểm chuẩn 15 kịch bản (`15/15 PASS`).
- **Web-First Notification Center & Web Push (iPhone PWA):**
  - Mặc định tắt & ẩn Telegram (`TELEGRAM_ENABLED=false`, `TELEGRAM_UI_HIDDEN=true`, giữ nguyên `telegram_bot.py` & cột DB để bật lại bất kỳ lúc nào).
  - Trung tâm Thông báo hợp nhất (`NotificationDrawer.jsx`) với nút xóa lẻ + `Dọn gọn ▾`, `sw.js` (`homeguard-shell-v3`, network-first HTML + không cache `/api/*`/`/assets/*`), bộ nhận diện thương hiệu mới (`BrandLogo`, `favicon.ico`, `icon-512-maskable.png`), W3C Web Push (VAPID), đồng bộ badge `setAppBadge` và nút thao tác nhanh.
- **Giao diện UI/UX v2 (Electric Indigo, Dual-Theme & Chế độ `Gia đình` / `Quản trị`):**
  - **2 chế độ sử dụng (`ui_profile`):** **`Gia đình`** (mặc định tối giản cho người lớn tuổi: 3 tab lớn `Trang chủ`/`Nhật ký`/`Hỏi đáp`, `FamilyEventCard` + Lightbox phóng to rõ nét, **3 nấc cỡ chữ `normal` / `large` / `xlarge`**, toast `6.5s`) và **`Quản trị`** (đầy đủ 8 mục; giữ sẵn khung preset `shop` trong `uiLabels.js` ở trạng thái chờ bật).
  - **`Quản trị & Cài đặt` 5 tab gọn gàng (`AdminSystemView.jsx`):** `Hệ thống`, `Người dùng & Bảo mật`, **`Dọn dẹp & Dung lượng`** (xem dung lượng đĩa, dọn sự kiện/thùng rác có `dry_run` + giữ sao mặc định + Sudo `428`, Orphan GC, dọn thông báo; giữ nguyên `audit_logs` Append-Only), `Nhật ký kiểm toán` (`20/trang`), `Công cụ & Giao diện` (`TestSimulator`).
  - **Camera Setup Wizard 4 bước (10 hãng) & Sổ tay kết nối 5 tab:** giải thích trực quan luồng dữ liệu 4 phương thức (`FTP/FTPS`, `RTSP Bridge`, `HTTP Push`, `Webcam PC`), cảnh báo `FTP_PUBLIC_HOST=localhost`, lệnh `curl.exe` PowerShell, badge SSE kiểm độ tươi thật.
  - **Cứng hóa điều hướng SPA & Đồng bộ dữ liệu:** `ErrorBoundary`, `vite:preloadError`, FastAPI `404` cho `/assets/*` thiếu, Shell desktop `100dvh` neo `Đăng xuất` đáy cột trái, đồng bộ số liệu qua `GET /api/events/summary` (ETag `304`), SSE kết nối ổn định không pin DB transaction và không ngắt khi đổi `Gia đình ↔ Quản trị`.
- **Bảo mật & PostgreSQL 17 Dual-Role:** `homeguard_migrator` vs `homeguard_app` (**append-only `audit_logs`** nối chuỗi SHA-256), `scrypt`, HMAC HttpOnly Cookie, CSRF Double-Submit, TOTP 2FA + Recovery Codes, Sudo `428`, cách ly IP đăng nhập theo Trusted Proxy (Docker Bridge `172.16/12` + Tailscale `100.64/10`, duyệt `X-Forwarded-For` từ phải sang trái chống khóa lây PC ↔ iPhone), SSRF Guard (Webhook + Web Push EC P-256 + `max_redirects=0`), Fernet Secrets, CSP/HSTS & Signed Media URLs.

---

## Tech Stack & Cấu trúc thư mục rút gọn

- **Backend:** Python 3.11.9, FastAPI, SQLAlchemy 2, PostgreSQL 17 (`psycopg[binary]`, SQLite fallback khi dev), `onnxruntime`, `opencv-python-headless`, `pyftpdlib`, `pywebpush`, `cryptography`, `httpx`.
- **Frontend:** React 18, Vite 6, Tailwind CSS 3 (`postcss 8.4.49`), Lucide Icons, Dual-Theme (*Warm Clean Paper* Sáng mặc định & *Carbon Obsidian* Tối), PWA Service Worker (`sw.js`) + icon PNG (`180/192/512`).

```text
homeguard-ai/
├── backend/
│   ├── app/              # FastAPI routers, services (Presence, Feedback, AI queue, notifications, auth...), ai_pipeline (ONNX, Smart Offline)
│   ├── models/           # yolo11n.onnx (+ tùy chọn yolo11s/yolo11n-pose), YuNet & SFace ONNX
│   ├── scripts/          # eval_ai_pipeline.py, export_training_dataset.py, download_*, generate_*, migrate_sqlite_to_pg.py, backup_pg.py, security_check.py, test_*.py
│   ├── requirements.txt  # Runtime gọn (không PyTorch)
│   └── requirements-export.txt # Chỉ dùng trên PC để export YOLO .pt -> .onnx
├── branding/             # homeguard-logo-source.png & homeguard-logo-banner.png
├── frontend/
│   ├── public/           # sw.js (v3), manifest.webmanifest, theme-init.js, favicon.*, icons/*.png
│   └── src/              # App.jsx, assets/logo-mark.png, components/ui/BrandLogo.jsx, NotificationDrawer, AssistantChat, CommandCenter, EventTimeline, CameraSetupWizard...
├── ml_training/          # train_detector.py & requirements-train.txt (GPU/Colab, tách khỏi Docker runtime)
├── deploy/               # Caddyfile.example & postgres/init-roles.sh
├── docs/                 # PROJECT_SNAPSHOT.md, AI_TRAINING_AND_TUNING.md, CAMERA_SETUP_GUIDE.md, SECURITY_AUDIT_2026.md, TECH_DEBT_BACKLOG.md, THIRD_PARTY_NOTICES.md, MULTI_TENANT_RLS_DESIGN.md, BETA_AND_PRIVACY_PLAN.md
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

# Chạy bộ kiểm thử, đánh giá AI & kiểm tra bảo mật bên trong container
docker compose exec -T homeguard python backend/scripts/eval_ai_pipeline.py
docker compose exec -T homeguard python backend/scripts/test_deep_regression.py
docker compose exec -T homeguard python backend/scripts/test_data_sync_audit.py --readonly-live
docker compose exec -T homeguard python backend/scripts/export_training_dataset.py --dry-run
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

- **Tuyệt đối không commit lên Git:** `.env`, `data/`, `storage/`, `ftp_root/`, `ml_training/dataset_export/`, `ml_training/runs/`, `.venv/`, `frontend/node_modules/`, `frontend/dist/`, `*.db`, `*.pt`, `*.onnx`, `*.hgbackup`.
- **Tài liệu kỹ thuật chi tiết (Schema, API, ENV, Design System, Changelog):** [docs/PROJECT_SNAPSHOT.md](docs/PROJECT_SNAPSHOT.md)
- **Hướng dẫn tinh chỉnh AI, Chống spam (`PRESENCE_*`) & Huấn luyện mô hình:** [docs/AI_TRAINING_AND_TUNING.md](docs/AI_TRAINING_AND_TUNING.md)
- **Hướng dẫn kết nối đa camera (10 hãng VN, FTP/FTPS, RTSP Bridge):** [docs/CAMERA_SETUP_GUIDE.md](docs/CAMERA_SETUP_GUIDE.md)
- **Kiểm toán bảo mật (Frigate 2025–2026 & OWASP):** [docs/SECURITY_AUDIT_2026.md](docs/SECURITY_AUDIT_2026.md)
- **Danh mục nợ kỹ thuật & độ tin cậy:** [docs/TECH_DEBT_BACKLOG.md](docs/TECH_DEBT_BACKLOG.md)
- **Kiểm kê giấy phép mã nguồn mở & AI Model:** [docs/THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md)
- **Thiết kế mở rộng Multi-Tenant PostgreSQL 17 RLS:** [docs/MULTI_TENANT_RLS_DESIGN.md](docs/MULTI_TENANT_RLS_DESIGN.md)
- **Kế hoạch Closed Beta (5–20 hộ/shop) & Quyền riêng tư VN:** [docs/BETA_AND_PRIVACY_PLAN.md](docs/BETA_AND_PRIVACY_PLAN.md)

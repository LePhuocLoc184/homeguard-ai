# HomeGuard AI — Project Snapshot (Single Source of Truth)

> Tài liệu này phản ánh **đúng trạng thái mã nguồn thực tế** sau khi hoàn tất **Phase 8 (Vision-First AI Brain + Smart LLM Cascade)**, **Phase 8.5 (Web-First Notification Center & iPhone PWA Web Push)** và **UI/UX v2 (Electric Indigo, Family/Admin Profiles, Safe Cleanup & SPA Navigation Fix)**. Không chứa giá trị bí mật thật.

---

## 1. Snapshot Header

| Thuộc tính | Giá trị thực tế |
|---|---|
| **Dự án** | HomeGuard AI — Cloud Event-Driven Family AI Surveillance |
| **Phiên bản / Phase** | `v5.0.0` runtime — **Phase 8.5 + UI/UX v2 + Branding + Full-Stack Audit + AI Intelligence & Active Presence** |
| **Ngày cập nhật** | `2026-12-31` |
| **Kiến trúc Tenant** | **Single-Household Ready** \| Multi-Tenant SaaS: **Chưa bật RLS** |
| **Real-time Transport** | **SSE (`GET /api/stream/events`, `sse_service.py`)** + W3C Web Push (VAPID) — **không sử dụng WebSocket** |
| **Git HEAD** | Nhánh `main` (đã merge `feat/ui-ux-v2`, tích hợp Camera Wizard Guide, Family UX fix, Branding, Audit & AI Upgrade) |
| **Python Runtime** | `Python 3.11.9` — Runtime Docker **không còn PyTorch/Ultralytics** (`detector.py` và `pose_estimator.py` chạy trực tiếp `onnxruntime.InferenceSession` + OpenCV + NumPy); gói export `.pt -> .onnx` tách riêng sang `backend/requirements-export.txt` |
| **Frontend Runtime** | `Node v24.12.0` • `react ^18.3.1` • `vite ^6.0.5` • `tailwindcss ^3.4.17` • `postcss ^8.4.49` • `lucide-react ^0.468.0` |
| **Database / Container** | Full Docker Compose: `homeguard-postgres` (`postgres:17-alpine`, khóa kín `5432/tcp` trong `internal_net`, RAM đo gần nhất `49.17 MiB / 384 MiB`), `homeguard-ai` (RAM sau boot `121.1 MiB / 1.367 GiB`, image `1.48 GB`), và service `[TÙY CHỌN]` `homeguard-rtsp-bridge` (`profiles: ["bridge"]`) |

### Trạng thái từng Module

| Module | Trạng thái | Ghi chú |
|---|---|---|
| Embedded FTP / FTPS Server | Hoạt động | `pyftpdlib` + lockout `(IP, username)`, nested dir, `.txt` test, `.dav`/0-byte ignore, `masquerade_address` |
| HTTP Ingest + Storm Guard + Bounded AI Queue | Hoạt động | `POST /api/ingest/{camera_id}` (`file`/`image`/`snapshot`/raw binary, Bearer/`X-Camera-Token`, EXIF transpose, BMP->JPEG) |
| RTSP / Snapshot Bridge | `[TÙY CHỌN]` | `simulator/rtsp_bridge.py` (`rtsp_transport;tcp`, motion gate `160x90`) + profile `bridge` trong Compose |
| AI Object + Enhancer + Frame-Diff + Tamper | Hoạt động | `yolo11n`/`yolo11s` ONNX CPU (ngưỡng per-class + geometry filter), `compute_frame_quality` (`p50=2.6ms`), Illumination Guard, Adaptive Backlight, Multi-Frame IoU Ghost Filter, Tamper |
| Active Presence Session & Smart Cooldown | Hoạt động | `presence_service.py` chống spam khi di chuyển liên tục (`home`/`guest` `600s`/`240s`, Absence Reset `180s`, `away` loitering `60s` + realert `105s`, Safety Bypass tức thì cho té ngã/người lạ mới/ROI/tamper/đổi chế độ/`force_ai`) |
| Zone Studio + Tripwire + Heatmap + Package Watch | Hoạt động | `forbidden`/`warning`/`ignore`/`privacy` (áp dụng trước cả Tamper/Frame-Diff & trước xuất dataset) + gợi ý `ignore` từ cụm FP 14d, Tripwire Vào/Ra, Heatmap `32x18`, Package Watch |
| Face ID (YuNet + SFace + TTA + Active Learning) | Hoạt động | EXIF transpose cho ảnh dọc iPhone, lọc mặt `<28px` / `Laplacian < 18`, Quality-Weighted Voting, Anti-Spoof FFT/Moiré (`spoof_risk_score`), nhãn sáng mẫu (`dark`/`normal`/`bright`), Active Learning gợi ý 1 chạm |
| Smart Offline Engine & Adaptive Gemini Cascade | Hoạt động / `[TÙY CHỌN]` | `offline_inference.py` thay Mock cứng & fallback tự động khi Gemini lỗi/hết quota; `ai_feedback_service.py` tiêm bài học `Báo nhầm`/`An toàn` lọc Prompt Injection trong `<CAMERA_CONTEXT_DATA>`, Structured JSON + Safety Guardrails + hoàn quota khi lỗi HTTP |
| Offline Fall Pose & Cross-Cam Appearance Re-ID | Hoạt động / `[TÙY CHỌN]` | `pose_estimator.py` (tự `[FALLBACK]` `not_installed` nếu chưa xuất `yolo11n-pose.onnx`) + Re-ID HSV 60-D nối `incident_id` (`>=0.72`) |
| Unified Notification Center & Web Push (VAPID) | Hoạt động | Bảng `notifications` & `push_subscriptions`, `pywebpush 2.5.0` VAPID, kiểm tra khóa EC P-256 (`65B 0x04`/`16B auth`), SSRF label-boundary + public DNS + chặn redirect + cô lập lỗi từng thiết bị, `VAPID_SUBJECT` validator (`vapid_subject_valid`) |
| Telegram Bot ("Quản gia AI") | `[TẠM NGẮT MẶC ĐỊNH]` | Giữ nguyên `telegram_bot.py`, biến `.env` & cột DB cũ; mặc định `TELEGRAM_ENABLED=false` & `TELEGRAM_UI_HIDDEN=true`, bật lại bất kỳ lúc nào |
| Surveillance Modes, Profiles, Delay & Panic SOS | Hoạt động | 5 chế độ (`home`/`away`/`night`/`guest`/`vacation`), `mode_profiles_json`, Exit Delay + Auto-Revert, SOS giữ `1.5s` & `Tắt SOS` (`/panic/clear`) |
| Multi-Member Presence, Night-Watch & Incidents | Hoạt động | `POST /api/hooks/presence` (`member_presences`), nhắc Night-Watch qua Notification Center (+ Telegram nếu bật), gộp `incident_id` đa camera |
| PostgreSQL Dual-Role, Orphan GC & Telemetry | Hoạt động (Verified Docker) | `homeguard-postgres` PG 17 migration `012_web_notifications_push`, `audit_logs` Append-Only `166/166`, Telemetry tiết kiệm token LLM + `p50`/`p95` |
| Web Dashboard Dual-Theme, UI Profiles & Chat Hub | Hoạt động | Electric Indigo (`60–30–10`, Light *Warm Clean Paper* + Dark *Carbon Obsidian*), bộ nhận diện `BrandLogo` + PWA v3, Shell `100dvh`, `ui_profile` (`family` 3 nấc cỡ chữ `normal`/`large`/`xlarge` + `FamilyEventCard` vs `admin`, sẵn preset `shop` disabled), `AdminSystemView` 5 tab, `ErrorBoundary` + `vite:preloadError` + `sw.js` `homeguard-shell-v3` |
| Multi-Channel Escalation | Hoạt động / `[TÙY CHỌN]` | Web Notification + Web Push chạy ngay; Webhook (`https://` + SSRF Guard), SMTP & Telegram kích hoạt khi cấu hình `.env` |

---

## 2. Cây thư mục dự án hiện tại (Actual Tree)

> Không quét `.venv/`, `node_modules/`, `frontend/dist/`, `package-lock.json`, `storage/`, `ftp_root/`, `data/`, `*.onnx`, `*.pt`, `*.db`, `*.jpg`, `*.png`.

```text
homeguard-ai/
├── .dockerignore                     # Loại .env, data/, storage/, .venv/, node_modules/, *.pt, *.onnx khỏi Docker context
├── .env.example                      # Mẫu biến môi trường đầy đủ (Phase 1–8.5)
├── .gitignore                        # Loại .env, data/, storage/, ftp_root/, *.db, *.pt, *.onnx
├── Dockerfile                        # Multi-stage Node 20 -> Python 3.11-slim + postgresql-client, user non-root
├── docker-compose.yml                # Services: postgres:17-alpine, homeguard, và rtsp-bridge (profile bridge)
├── README.md                         # Hướng dẫn Docker Compose, test iPhone LAN/HTTPS, camera & checklist VPS
├── branding/
│   ├── homeguard-logo-banner.png     # Banner logo ngang gắn trong README.md
│   └── homeguard-logo-source.png     # Ảnh logo gốc độ phân giải cao (nguồn tạo favicon/PWA/logo-mark)
├── deploy/
│   ├── Caddyfile.example             # Reverse proxy HTTPS + SSE flush_interval -1 + filter query log
│   └── postgres/
│       └── init-roles.sh             # Init scram-sha-256, dual-role homeguard_migrator/homeguard_app, pg_trgm
├── docs/
│   ├── AI_TRAINING_AND_TUNING.md     # Hướng dẫn tinh chỉnh PRESENCE_*, Active Learning Colab & bản quyền AGPL-3.0 vs Apache-2.0
│   ├── BETA_AND_PRIVACY_PLAN.md      # Kế hoạch Closed Beta (5–20 hộ/shop) & checklist quyền riêng tư VN
│   ├── CAMERA_SETUP_GUIDE.md         # Hướng dẫn kết nối đa camera (10 hãng VN, FTP/FTPS, RTSP Bridge, HTTP Push, Sửa lỗi)
│   ├── MULTI_TENANT_RLS_DESIGN.md    # Thiết kế mở rộng PostgreSQL 17 FORCE RLS cho tương lai Multi-Tenant
│   ├── PROJECT_SNAPSHOT.md           # Tài liệu nguồn sự thật duy nhất (file này)
│   ├── SECURITY_AUDIT_2026.md        # Kiểm toán bảo mật đối chiếu Frigate 2025–2026 & OWASP (file:line)
│   ├── TECH_DEBT_BACKLOG.md          # Danh mục nợ kỹ thuật & các lỗi đã xử lý
│   └── THIRD_PARTY_NOTICES.md        # Kiểm kê giấy phép dependency, AI model (AGPL-3.0/MIT/Apache-2.0) & lộ trình thay thế
├── ml_training/                      # Tách hoàn toàn khỏi Docker runtime (chỉ chạy trên GPU / Google Colab)
│   ├── requirements-train.txt        # ultralytics, onnx, onnxslim, pyyaml, albumentations
│   └── train_detector.py             # Fine-tune CCTV low-light/IR/blur & xuất .onnx tương thích _OrtYoloSession
├── simulator/
│   ├── requirements.txt              # Dependency tối giản cho script simulator client
│   ├── rtsp_bridge.py                # Bridge RTSP/HTTP Snapshot nhẹ (TCP + stimeout 10s + motion cooldown >=3s/4s + backoff)
│   ├── rtsp_cameras.example.json     # Cấu hình mẫu đa camera RTSP/Snapshot dùng biến môi trường
│   └── send_test.py                  # Giả lập camera local: webcam/folder + motion gate -> HTTP/FTP
├── backend/
│   ├── requirements.txt              # Dependencies runtime siêu nhẹ (không PyTorch/Ultralytics; gồm pywebpush VAPID)
│   ├── requirements-export.txt       # Dependencies PC-only để export YOLO .pt -> .onnx (ultralytics, torch, onnxscript)
│   ├── scripts/
│   │   ├── download_face_models.py   # Tải YuNet & SFace ONNX từ opencv_zoo vào backend/models/
│   │   ├── download_yolo_model.py    # Export/tải yolo11n / yolo11s / yolo11n-pose (--pose) sang ONNX
│   │   ├── eval_ai_pipeline.py       # Benchmark ONNX CPU (p50/p95) + 15 kịch bản AI & Presence Anti-Spam (15/15 PASS)
│   │   ├── eval_ai_quality.py        # Golden Benchmark + đánh giá data/eval_set & DB thực 14 ngày (FP Rate / Recall / LLM Savings)
│   │   ├── export_training_dataset.py # Xuất dataset YOLO + hard negatives rỗng (tự che Privacy Mask, hỗ trợ --dry-run)
│   │   ├── generate_env_secrets.py   # Sinh AUTH_SECRET_KEY, Fernet key & mật khẩu 2 role PostgreSQL
│   │   ├── generate_pwa_icons.py     # Sinh bộ PNG icon iPhone/Android (180x180, 192x192, 512x512) vào frontend/public/icons/
│   │   ├── generate_vapid_keys.py    # Sinh thủ công cặp khóa VAPID ECDSA P-256 cho .env nếu muốn cố định
│   │   ├── migrate_sqlite_to_pg.py   # Copy an toàn read-only SQLite -> PostgreSQL + đối chiếu Parity & Hash
│   │   ├── backup_pg.py              # pg_dump -Fc + mã hóa .hgbackup (scrypt+Fernet) + --verify + giữ N bản
│   │   ├── security_check.py         # Audit CLI xuất PASS/WARN/FAIL cho .env, DB role, append-only & hash chain
│   │   ├── test_camera_compat.py     # Smoke tests tương thích FTP/HTTP Ingest đa camera
│   │   ├── test_data_sync_audit.py   # Đối chiếu đồng bộ summary/list_events/heatmap/badge VN +07:00 (isolated & --readonly-live)
│   │   ├── test_deep_regression.py   # Kiểm thử hồi quy 6 nhóm (RBAC/CSRF/Sudo, SSRF/Traversal, Rule/TZ, Audit chain, Cleanup/Purge, Proxy IP/AI Queue/EXIF/LLM Refund)
│   │   ├── test_phase8_ai.py         # Smoke tests Phase 8 nền tảng (Pose, Re-ID, Active Learning, Tool-Calling)
│   │   ├── test_phase8_vision_cascade.py # 10 bài test Offline Vision-First & Smart LLM Cascade (0 token mạng)
│   │   ├── test_wave2_features.py    # Smoke tests Wave 2 (Frame-Diff, Tamper, Tripwire, Lịch cam, Heatmap, Package State)
│   │   ├── test_wave3_features.py    # Smoke tests Wave 3 (Guest/Vacation, Exit Delay, SOS, Presence, Incident, Orphan GC, ETag)
│   │   └── test_web_notifications.py # Smoke tests Web-First Notification Center, VAPID Push 410 Gone, SSRF & TELEGRAM_ENABLED=false
│   └── app/
│       ├── config.py                 # Pydantic Settings + tự neo path theo PROJECT_ROOT + PRESENCE_* + YOLO_CONF_* + Trusted Proxies
│       ├── database.py               # Engine PostgreSQL/SQLite, pool, slow-SQL, defensive close(), advisory migrations (006-012)
│       ├── models.py                 # 15 bảng ORM với JsonbText (JSONB/Text), FloatArrayText (DOUBLE[]/Text)
│       ├── schemas.py                # Request/Response Pydantic schemas (5 HouseModes, Notifications, Push, Assistant ui_profile/cards)
│       ├── main.py                   # FastAPI lifespan, GZip (bỏ /api/stream/*), Security Headers + CSP/HSTS, SPA fallback trả 404 cho /assets/* thiếu
│       ├── ai_pipeline/
│       │   ├── interfaces.py         # DetectionBox, PipelineContext, PipelineResult (frame_quality, roi_zones_hit, crossed_in/out)
│       │   ├── image_enhancer.py     # Privacy Mask, compute_frame_quality (<5ms), CLAHE+Gamma ban đêm/ngược sáng, Thumbnail WebP 480px
│       │   ├── detector.py           # YOLO11n/s thuần ONNXRuntime + per-class thresholds + geometry filter + 2-Pass Zoom
│       │   ├── offline_inference.py  # Smart Offline Inference Engine (thay Mock cứng & fallback Gemini tự động, có family_summary_vi)
│       │   ├── yolo_detector.py      # [COMPAT ALIAS] Re-export YoloObjectDetector từ detector.py
│       │   ├── pose_estimator.py     # Offline Fall Pose 17-keypoint (yolo11n-pose.onnx tùy chọn, 4 nhãn tư thế, fallback sạch)
│       │   ├── reid_appearance.py    # Cross-Camera 60-D HSV 3-stripe + aspect ratio appearance descriptor
│       │   ├── tamper_detector.py    # OpenCV+NumPy Tamper + Static Frame-Diff + Illumination Guard (Sobel edge stability)
│       │   ├── roi_filter.py         # Zone Studio: forbidden, warning, ignore, privacy, tripwire đếm Vào/Ra
│       │   ├── face_recognizer.py    # YuNet + SFace TTA, lọc mặt nhỏ/mờ, Quality-Weighted Voting, FFT/Moiré spoof risk, Active Learning hint
│       │   ├── vision_llm.py         # Adaptive Gemini Cascade (<CAMERA_CONTEXT_DATA>, Structured JSON, Guardrails, hoàn quota khi lỗi)
│       │   └── pipeline.py           # Điều phối Privacy -> FrameQuality -> Enhancer -> YOLO -> ROI/Tripwire -> Pose -> Face -> Thumbnail
│       ├── routers/
│       │   ├── admin.py              # Telemetry p50/p95 + LLM savings + PG tables, storage-summary, cleanup, orphans, backup, audit, users
│       │   ├── analytics.py          # Thống kê giờ/ngày, today_hourly 24h, Camera Reliability Score 7d (ETag micro-cache)
│       │   ├── assistant.py          # POST /api/assistant/ask (ui_profile family/admin) & POST /clear
│       │   ├── auth.py               # Setup Admin, Login+2FA, Re-Auth Sudo 5m, 2FA Setup(qr_matrix)/Enable/Disable, Sessions
│       │   ├── cameras.py            # CRUD camera, rotate credentials, ROI/Tripwire, /set-reference, /diagnostics, /heatmap, /suggested-ignore-zones
│       │   ├── events.py             # List, GET /summary (ETag 304), /incidents, /analyze-ai, enroll-face, restore, purge, bulk, CSV/ZIP
│       │   ├── faces.py              # CRUD thành viên, multi-sample EXIF upload (async thread), /compare
│       │   ├── hooks.py              # POST /api/hooks/mode & POST /api/hooks/presence (Bearer mode:write)
│       │   ├── ingest.py             # POST /api/ingest/{camera_id} (multipart mọi field/raw binary, Bearer & X-Camera-Token)
│       │   ├── media.py              # GET /storage/* & /api/media/* (auth cookie hoặc Signed Media URL HMAC)
│       │   ├── notifications.py      # GET/POST /api/notifications/* & Web Push VAPID /push/* (devices, subscribe, test, rotate)
│       │   ├── schedules.py          # CRUD lịch chuyển chế độ nhà tự động (F14)
│       │   ├── stream.py             # GET /api/stream/events (SSE real-time push, auth short-lived DB session)
│       │   └── system.py             # /status (ETag), PUT /mode (Exit Delay/Auto-Revert), /mode-profiles, /panic & /panic/clear, /presence
│       └── services/
│           ├── ai_feedback_service.py # Adaptive Feedback Memory (Báo nhầm/An toàn) + sanitize_prompt_text chống Prompt Injection
│           ├── ai_queue.py           # Bounded ThreadPoolExecutor (AI_QUEUE_MAX_SIZE=30, an toàn BaseException/CancelledError)
│           ├── assistant_service.py  # Rule-First + Hybrid Tool-Calling chỉ-đọc (5 tools), văn phong family/admin, rich cards & nhớ 6 lượt
│           ├── auth_service.py       # scrypt, HMAC session cookie, Trusted Proxy right-to-left XFF, CSRF, Sudo, IP Lockout, hash-chained audit
│           ├── cache_service.py      # HotCache: SFace quality weights, IoU Tracker, Re-ID HSV cache, Heatmap, Latency p50/p95
│           ├── camera_service.py     # Helper Camera, diagnostics, heatmap 32x18, set_reference, Sudo secret masking
│           ├── crypto_service.py     # Fernet secrets DB + .hgbackup mã hóa khóa dẫn xuất từ scrypt
│           ├── escalation_service.py # Nhắc lại RED/Té ngã theo Mode Profile qua Web Push (đúng unread_count) + Webhook + SMTP
│           ├── event_service.py      # Keyset cursor, summary ETag, trash 7d, purge canonical storage, Incident correlation, FP 14d IoU clustering
│           ├── ftp_server.py         # Embedded FTP/FTPS server (pyftpdlib), nested dir, .txt test, lockout (IP, username)
│           ├── health_service.py     # F05 Offline alert + HotCache invalidate, tự tắt Maintenance, cảnh báo đĩa <15%
│           ├── ingestion_service.py  # Privacy pre-tamper, Storm guard, Illumination Guard, Active Presence Session, Smart Offline + Cascade
│           ├── notification_service.py # Unified Notification DB + SSE + W3C Web Push (pywebpush VAPID, tự tắt 410 Gone)
│           ├── presence_service.py   # Active Presence Session & Smart Cooldown per-camera + Safety Bypass tức thì
│           ├── retention_service.py  # Tự dọn sự kiện (trừ Starred), Trash 7d, thông báo cũ & Orphan Storage GC (dry_run=true)
│           ├── rule_engine.py        # Mode Profiles động, đánh giá GREEN/YELLOW/RED, Offline Risk Score (0-100), Per-Cam Schedule
│           ├── scheduler_service.py  # Exit Delay, Auto-Revert, Lịch F14, Digest 21:00/07:30 & Night-Watch Check -> Web/TG
│           ├── security_utils.py     # validate_outbound_url + validate_push_endpoint + validate_web_push_keys + validate_vapid_subject
│           ├── sse_service.py        # Pub/Sub SSE (new_event, new_notification, notification_badge, tamper_alert, panic, camera_connection_event)
│           ├── telegram_bot.py       # [GIỮ NGUYÊN / TẠM NGẮT MẶC ĐỊNH] Bot Telegram bật lại được qua TELEGRAM_ENABLED=true
│           └── totp_service.py       # 100% stdlib RFC 6238 TOTP, Recovery Codes & Pure-Python ISO-18004 QR matrix/SVG
└── frontend/
    ├── index.html                    # Entry HTML + theme-init.js + favicon.ico/16/32 + apple-touch-icon-180?v=3 + manifest PWA
    ├── package.json                  # React 18, Vite 6, Tailwind 3, PostCSS 8.4.49, Lucide icons
    ├── tailwind.config.js            # Design tokens mapped từ CSS variables Dual-Theme
    ├── vite.config.js                # Proxy /api & /storage (SSE /api/stream timeout: 0) -> localhost:8000 trong dev
    ├── public/
    │   ├── favicon.ico / favicon-16x16.png / favicon-32x32.png
    │   ├── icons/                    # apple-touch-icon-180.png, icon-192.png, icon-512.png, icon-512-maskable.png
    │   ├── manifest.webmanifest      # PWA metadata standalone (#4F46E5) + icons PNG v3 + maskable
    │   ├── sw.js                     # Service Worker v3 (homeguard-shell-v3): network-first HTML, không cache /api/* & /assets/*, giữ Web Push VAPID & badge
    │   └── theme-init.js             # Script tĩnh gắn theme từ localStorage trước khi React render (an toàn CSP)
    ├── tests/
    │   └── ui-audit.mjs              # Playwright responsive/layout audit (1440x900, 768x1024, 390x844 + check neo Đăng xuất)
    └── src/
        ├── assets/                   # logo-mark.png (ảnh thương hiệu dùng trong BrandLogo.jsx)
        ├── main.jsx                  # ReactDOM root + vite:preloadError 15s reload guard + đăng ký /sw.js
        ├── index.css                 # Electric Indigo & Dual-Theme tokens, family/large/xlarge CSS, tabular-nums, print CSS
        ├── App.jsx                   # Fixed 100dvh Shell, BrandLogo, Topbar, ErrorBoundary, SSE ổn định qua refs + debounce 250ms, HoldSosButton, Bottom Nav
        ├── api/client.js             # Fetch wrapper + CSRF + auto-Sudo 428 retry + events/summary + Cleanup/Notifications/Assistant(uiProfile) APIs
        ├── data/
        │   ├── cameraBrands.js       # Dữ liệu cấu hình 10 hãng camera phổ biến VN & template URL RTSP client-side
        │   ├── cameraConnectionDocs.js # Sổ tay 5 tab giải thích luồng 4 kiểu kết nối, bảng so sánh & từ điển thuật ngữ
        │   └── uiLabels.js           # Bộ nhãn UI_PROFILES (`family`, `admin`, `shop` disabled) & formatFriendlyEvent
        ├── hooks/
        │   └── useUiProfile.js       # Quản lý uiProfile (`family`/`admin`) & 3 nấc fontScale (`normal`/`large`/`xlarge`)
        └── components/
            ├── AdminSystemView.jsx   # [LAZY] 5 tab: Hệ thống, Bảo mật, Dọn dẹp & Dung lượng, Nhật ký (20/trang), Công cụ & Giao diện (TestSimulator)
            ├── AnalyticsView.jsx     # [LAZY] Hourly/Daily charts, Camera Reliability Score, FP rates, Print PDF
            ├── AssistantChat.jsx     # [LAZY] Hub Chat Quản gia AI: truyền uiProfile, chip lệnh riêng family/admin, Xóa cuộc trò chuyện, rich cards
            ├── CameraBrandsGuideModal.jsx # Sổ tay tài liệu kết nối 5 tab & tra cứu nhanh 10 hãng camera ngay trên Web
            ├── CameraManager.jsx     # [LAZY] 5-tab SegmentedControl (Cơ bản/Kết nối/AI & Lọc/Lịch riêng/Chẩn đoán), group, sort_order
            ├── CameraSetupWizard.jsx # Trình hướng dẫn 4 bước kết nối camera (10 hãng VN, giải thích trực quan, IP LAN/Tailscale, curl.exe, SSE tươi thật)
            ├── CommandCenter.jsx     # Giao diện riêng Family (Hero + 3 chế độ lớn + FamilyEventCard + Lightbox) & Admin (KPI, Hatched chart, Risk matrix, Grid 16:9)
            ├── CommandPalette.jsx    # Phím tắt Ctrl+K điều hướng nhanh & đổi 5 chế độ nhà
            ├── EventTimeline.jsx     # [LAZY] Chế độ Family & Admin, đồng bộ bộ lọc sạch, nút Dọn lịch sử, fallback VideoOff, Incident, Phân tích AI, Lightbox
            ├── FaceManager.jsx       # [LAZY] Danh bạ F08/F09/F22, nhãn sáng mẫu mặt + cảnh báo thiếu mẫu tối, Threshold Lab
            ├── LoginScreen.jsx       # First-Run Admin Setup + Login + 2FA TOTP / Recovery Code + BrandLogo
            ├── NotificationDrawer.jsx # [LAZY] Thông báo + xóa lẻ (`Trash2`) + menu `Dọn gọn ▾` + Cài đặt đẩy iPhone PWA (VAPID)
            ├── RoiEditorModal.jsx    # [LAZY] Zone Studio (Polygon + Tripwire + gợi ý Ignore Zone cụm FP 14d + Heatmap 7 ngày 32x18)
            ├── ScheduleManager.jsx   # [LAZY] 3 tab SegmentedControl (Lịch & Vision LLM / Kịch bản 5 Modes / Hiện diện & Night-Watch)
            ├── SudoModal.jsx         # Modal Re-Auth 5 phút khi gặp HTTP 428
            ├── TestSimulator.jsx     # [LAZY] Giả lập Webcam (Motion Gate + Heartbeat) & Upload (`Luôn chạy AI` bypass Presence Cooldown)
            ├── WallboardModal.jsx    # [LAZY] Toàn màn hình treo tường + BrandLogo + đồng hồ + SOS + nút Tắt SOS + Marquee Ticker
            └── ui/                   # AnimatedNumber, Badge, BrandLogo, Button, Card, ConfirmDialog, DropdownMenu, EmptyState, ErrorBoundary, FamilyEventCard, HoldSosButton, ImageLightbox, Input, Modal, SegmentedControl, Skeleton, Switch, Toast
        └── utils/
            ├── datetime.js           # parseServerDate (auto-UTC 'Z'), formatTimeVN/DateTimeVN, getDateGroupLabelVN (+07:00)
            ├── theme.js              # Quản lý preference Sáng / Tối / Theo hệ thống & đồng bộ meta theme-color
            └── webpush.js            # urlBase64ToUint8Array, detectDeviceContext (iOS PWA), syncAppBadge, subtle Web Audio chime
```

---

## 3. Kiến trúc hệ thống & Luồng xử lý

```text
  +--------------------+     +--------------------------+     +------------------------+
  | Camera IP (FTP/S)  |     | Simulator / Webcam /     |     | iPhone Shortcuts / GPS |
  | pyftpdlib (:2121)  |     | POST /api/ingest/{id}    |     | POST /api/hooks/mode   |
  +---------+----------+     +------------+-------------+     +-----------+------------+
            |                             |                               |
            | Snapshot (.jpg/.png/.webp)  | Magic bytes + X-Camera-Token  | Bearer Scoped Token
            v                             v                               v
  +------------------------------------------------------------------------------------+
  | FastAPI Backend (Uvicorn 1 worker + GZip (trừ SSE) + CSP/HSTS + CSRF + Sudo)       |
  |  -> HTTP/FTP Ingest đẩy vào Bounded AI Worker Pool (ThreadPoolExecutor, queue=30)  |
  +---------------------------------------+--------------------------------------------+
                                          |
                                          v
  +------------------------------------------------------------------------------------+
  | Tuyến 1: AI Thị giác Offline (CPU / ONNX — 0 token LLM)                            |
  |  1. Privacy Mask (che đen vĩnh viễn) + Illumination Guard & Adaptive Backlight     |
  |  2. YOLO11n/s ONNX + 2-Pass Zoom Re-check + Multi-Frame IoU Tracker (chống bóng ma)|
  |  3. ROIFilterStage (Ignore/Forbidden/Warning, Tripwire, PackageWatch)              |
  |  4. Offline Pose (yolo11n-pose.onnx [TÙY CHỌN]) + Cross-Cam HSV Appearance Re-ID   |
  |  5. FaceRecognizerStage (YuNet + SFace Quality-Weighted, Anti-Spoof, Active Learn) |
  |  6. Chấm risk_score (0–100) + behavior_tag + Sinh Thumbnail WebP <=480px           |
  +---------------------------------------+--------------------------------------------+
                                          |
                                          v
  +------------------------------------------------------------------------------------+
  | Tuyến 2: Rule Engine, Smart LLM Cascade & Notification Center                      |
  |  - Check House Mode + Maintenance + Snooze + Cooldown + Loitering + Burst Grouping |
  |  - Smart LLM Gate (ambiguous_only + Quota Reserve + Deep Model + Phân tích tay)    |
  |  - Lưu PG 17 -> SSE Live -> Notification Center + Web Push VAPID (iPhone PWA)      |
  |  - Telegram Bot: [TẠM NGẮT MẶC ĐỊNH] qua TELEGRAM_ENABLED=false                    |
  +------------------------------------------------------------------------------------+
```

### Background Tasks trong FastAPI Lifespan
| Task | Module | Chu kỳ mặc định | Trách nhiệm chính |
|---|---|---|---|
| `retention_worker` | `services/retention_service.py` | `RETENTION_INTERVAL_HOURS=6` | Xóa sự kiện không gắn sao > `RETENTION_DAYS` (14d), xóa hẳn Trash > `TRASH_RETENTION_DAYS` (7d) & dọn thông báo cũ |
| `health_check_worker` | `services/health_service.py` | `HEALTH_CHECK_INTERVAL_SECONDS=60` | Phát hiện camera Offline (F05), tự tắt Maintenance Mode hết hạn, cảnh báo đĩa VPS < `15%` |
| `schedule_worker` | `services/scheduler_service.py` | `5s` | Exit Delay, Auto-Revert, Lịch F14, Digest `21:00`/Vacation `07:30`, Night-Watch Check (`Asia/Ho_Chi_Minh`) |
| `escalation_worker` | `services/escalation_service.py` | `30s` cố định | Nhắc lại sự kiện `RED`/Té ngã chưa xác nhận theo `escalation_delay_minutes` của Mode Profile |

---

## 4. Database Schema & Bảo mật PostgreSQL

### Các bảng hiện có (`backend/app/models.py` — 15 bảng)
1. `schema_migrations`: `version` (PK), `description`, `checksum`, `applied_at` (`TIMESTAMPTZ`).
2. `users`: `id`, `username` (UNIQUE), `password_hash` (`scrypt`), `role` (`admin`/`viewer`), `is_active`, `token_version`, `totp_secret_enc`, `totp_enabled`, `recovery_codes_json` (`JSONB`), `created_at`, `last_login_at`.
3. `user_sessions`: `id`, `token_hash` (`SHA-256`, UNIQUE), `user_id` (FK `users.id` CASCADE), `ip_address`, `user_agent`, `device_label`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at`, `sudo_until`.
4. `ip_lockouts`: `id`, `ip_address`, `scope` (`web`/`ftp`), `username_key`, `failed_count`, `locked_until`, `last_failed_at`.
5. `api_tokens`: `id`, `name`, `token_prefix`, `token_hash` (`SHA-256`, UNIQUE), `scopes_json` (`JSONB`), `created_by`, `expires_at`, `revoked_at`, `last_used_at`, `created_at`.
6. `audit_logs` (**Append-Only**): `id` (`BIGINT` PG / `INTEGER` SQLite), `created_at`, `username`, `role`, `action`, `target`, `ip_address`, `detail`, `success`, `prev_hash`, `entry_hash` (`SHA-256` nối chuỗi).
7. `system_state`: Singleton `id=1` lưu `house_mode` (`home`/`away`/`night`/`guest`/`vacation`), `mode_profiles_json` (`JSONB`), `pending_house_mode/mode_at/mode_by`, `revert_to_mode/at`, `last_panic_at`, `panic_active_until`, `presence_auto_switch`, `night_watch_enabled/time`, `last_night_watch_date`, `last_vacation_morning_date`, `face_match_threshold`, `face_ambiguity_margin`, `anti_spoof_enabled`, `yolo_model_variant`, `vehicle_plate_hint_enabled`, `vision_*` (gồm `vision_provider`, `vision_model`, `vision_enable_on_yellow`, `vision_daily_date`, `vision_daily_calls`, `vision_api_key_enc`), `llm_skipped_by_offline_ai`, `llm_skipped_by_dedup`, `llm_called_ambiguous`, `llm_called_manual`, `daily_digest_*`, `session_idle_timeout_minutes`, `escalation_delay_minutes`, `loitering_threshold_seconds`, `webhook_escalation_url_enc`, `low_disk_alerted_date`, `maintenance_until/note`, `vapid_public_key`, `vapid_private_key_enc`.
8. `cameras`: `id` (PK), `name`, `location`, `group_name`, `sort_order`, `alert_override_note`, `ftp_username` (UNIQUE), `ftp_password` (Fernet), `ingest_token` (Fernet), `is_active`, `confidence_threshold`, `cooldown_seconds`, `roi_polygons_json` (`JSONB`), `camera_schedule_json` (`JSONB`), `frame_diff_enabled/threshold`, `skipped_static_frames`, `min_ingest_interval_ms`, `dropped_rate_limit_count`, `tamper_enabled/baseline_sharpness/reference_path`, `last_tamper_alert_at`, `package_watch_enabled`, `package_state`, `package_since_at`, `heartbeat_enabled`, `offline_timeout_minutes`, `last_seen_at`, `is_offline`, `offline_events_count`, `snoozed_until`, `maintenance_*`, `fall_detection_enabled`, `auto_enhance_low_light`, `tracked_classes_json` (`JSONB`), `clock_drift_seconds`, `static_fp_memory_json` (`JSONB`), `last_person_seen_start_at/at`, `last_alert_at`, `last_snapshot_at/path`.
9. `events`: `id` (`BIGINT` PG), `camera_id` (FK `cameras.id` CASCADE), `created_at`, `house_mode`, `alert_level`, `person_count`, `detections_json` (`JSONB`), `matched_faces_json` (`JSONB`), `raw_image_path`, `annotated_image_path`, `thumbnail_path`, `telegram_sent` (giữ schema tương thích khi bật lại bot), `acknowledged`, `acknowledged_at`, `acknowledged_by`, `ai_description`, `risk_hint`, `risk_score`, `behavior_tag`, `scene_reasoning_vi`, `pose_fall_score`, `pose_label`, `reid_match_score`, `reid_matched_camera`, `suggested_face_id/name/score`, `spoof_risk_score`, `transient_single_frame`, `llm_gate_decision`, `fall_detected`, `fall_confidence`, `fall_reason_vi`, `vision_*`, `is_starred`, `is_false_positive`, `suspicious_flags_json` (`JSONB`), `burst_group_id`, `burst_frames_json` (`JSONB`), `enhanced_applied`, `detected_classes_json` (`JSONB`), `vehicle_*`, `plate_hint`, `loitering_detected`, `package_detected`, `crossed_in`, `crossed_out`, `incident_id`, `escalated_at`, `suggested_ignore_zone_json` (`JSONB`), **`deleted_at`** (soft-delete 7 ngày), `source`, `notes`.
10. `known_faces`: `id`, `name`, `trust_level`, `always_allowed`, `allowed_days_json` (`JSONB`), `allowed_start`, `allowed_end`, `notify_on_green`.
11. `face_embeddings`: `id`, `face_id` (FK `known_faces.id` CASCADE), `embedding_json` (**`DOUBLE PRECISION[]`** trên PG / JSON Text trên SQLite), `sample_image_path`, `quality_score`, `quality_warnings_json` (`JSONB`), `lighting_condition`.
12. `house_mode_schedules`: `id`, `name`, `target_mode`, `trigger_time`, `days_of_week_json` (`JSONB`), `is_enabled`, `last_triggered_date`.
13. `member_presences`: `id`, `member_key` (UNIQUE), `display_name`, `is_home`, `updated_at`.
14. `notifications`: Trung tâm thông báo web hợp nhất (`id`, `created_at`, `category`, `severity`, `title`, `body`, `camera_id`, `event_id`, `incident_id`, `thumbnail_url`, `deep_link`, `action_payload_json` (`JSONB`), `actions_taken_json` (`JSONB`), `is_read`, `read_at`, `expires_at`).
15. `push_subscriptions`: Thiết bị nhận Web Push VAPID (`id`, `user_id` FK `users.id` CASCADE, `endpoint` UNIQUE, `p256dh`, `auth`, `device_label`, `platform`, `prefs_json` (`JSONB`), `is_active`, `fail_count`, `last_success_at`, `created_at`, `updated_at`).

### Indexes (PostgreSQL)
- Composite B-tree: `events(camera_id, created_at DESC)`, `events(alert_level, created_at DESC)`, `events(acknowledged, is_starred, deleted_at, created_at DESC)`, `audit_logs(created_at DESC, action)`, `user_sessions(user_id, revoked_at, expires_at)`.
- Partial indexes (tập nóng): `events WHERE acknowledged = false AND deleted_at IS NULL`, `events WHERE fall_detected = true AND deleted_at IS NULL`, `events WHERE is_starred = true`, `events WHERE is_false_positive = false AND deleted_at IS NULL`.
- GIN / `pg_trgm`: `events USING GIN (suspicious_flags_json)`, `events USING GIN (detections_json)`, và `events USING GIN (ai_description gin_trgm_ops)` (nếu quyền extension cho phép).

### Migration, Dual-Role & Tuning RAM VPS
- **Advisory lock + Versioning:** `database.py` giữ `pg_advisory_lock(884210)`, ghi vào `schema_migrations`.
- **Dual Role (`deploy/postgres/init-roles.sh`):**
  - `homeguard_migrator` (`MIGRATION_DATABASE_URL`): sở hữu/chạy DDL & index.
  - `homeguard_app` (`DATABASE_URL`): runtime API — chỉ có `USAGE` + `SELECT/INSERT/UPDATE/DELETE` bảng nghiệp vụ, **chỉ `SELECT, INSERT` trên `audit_logs`** (`REVOKE UPDATE, DELETE, TRUNCATE`).
- **Connection Pool & Guard:** `pool_size=8`, `max_overflow=6`, `pool_pre_ping=True`, `pool_recycle=1800`, `pool_timeout=15`, `statement_timeout=10000ms`, `lock_timeout=5000ms`, `idle_in_transaction_session_timeout=15000ms`.
- **Docker Postgres (`postgres:17-alpine`):** `--auth-host=scram-sha-256`, `shared_buffers=128MB`, `effective_cache_size=384MB`, `work_mem=4MB`, `maintenance_work_mem=32MB`, `wal_buffers=4MB`, `max_connections=25`, `log_min_duration_statement=300`, mạng `internal_net` không mở cổng `5432`.

---

## 5. Bản đồ cấu hình Code & Biến môi trường (`.env.example`)

| Nhóm | Biến | Mặc định (`.env.example`) | Ghi chú Dev vs VPS |
|---|---|---|---|
| **Server** | `APP_NAME`, `APP_ENV`, `APP_HOST`, `APP_PORT`, `PUBLIC_BASE_URL`, `LOG_LEVEL`, `TIMEZONE` | `development`, `0.0.0.0:8000`, `Asia/Ho_Chi_Minh` | VPS đặt `APP_ENV=production`, `PUBLIC_BASE_URL=https://cam.yourdomain.com` |
| **Database** | `DATABASE_URL`, `MIGRATION_DATABASE_URL`, `DB_SSLMODE`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_RECYCLE`, `DB_POOL_TIMEOUT`, `DB_*_TIMEOUT_MS` | `sqlite:///./data/homeguard.db`, `disable`, `8/6/1800/15` | VPS dùng PG dual-role (`homeguard_app` / `homeguard_migrator`) |
| **Postgres Init** | `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_MIGRATOR_*`, `POSTGRES_APP_*` | `homeguard`, `homeguard_migrator`, `homeguard_app` | Dùng bởi `postgres` container & `init-roles.sh` |
| **Security** | `AUTH_SECRET_KEY`, `SECRETS_ENCRYPTION_KEY`, `ADMIN_PASSWORD`, `COOKIE_SECURE`, `SESSION_TTL_HOURS`, `SESSION_IDLE_TIMEOUT_MINUTES`, `SUDO_TTL_MINUTES`, `SIGNED_MEDIA_TTL_SECONDS`, `ALLOWED_ORIGINS`, `TRUSTED_PROXIES`, `ADMIN_IP_ALLOWLIST`, `REQUIRE_CAMERA_TOKEN`, `ALLOW_LOCAL_LLM_HTTP`, `MAX_UPLOAD_MB`, `MAX_IMAGE_PIXELS`, `FTP_MAX_FAILED_ATTEMPTS`, `FTP_BLOCK_SECONDS` | `COOKIE_SECURE=false`, `IDLE=60`, `SUDO=5`, `MEDIA_TTL=600`, `MAX_UPLOAD_MB=8`, `REQUIRE_CAMERA_TOKEN=false` | VPS bật `COOKIE_SECURE=true`, `REQUIRE_CAMERA_TOKEN=true`, `TRUSTED_PROXIES` IP Caddy |
| **Storage** | `STORAGE_DIR`, `FTP_ROOT_DIR`, `FRONTEND_DIST_DIR`, `MODELS_DIR`, `PG_BACKUP_DIR`, `PG_BACKUP_KEEP_COUNT` | `./storage`, `./ftp_root`, `./frontend/dist`, `./backend/models`, `./data/pg_backups`, `7` | Neo theo `PROJECT_ROOT` nên chạy từ đâu cũng khớp |
| **AI & Queue** | `YOLO_MODEL_VARIANT`, `YOLO_MODEL_PATH`, `YOLO_USE_ONNX`, `YOLO_IMGSZ`, `DEFAULT_CONFIDENCE`, `YOLO_CONF_PERSON`, `YOLO_CONF_VEHICLE`, `YOLO_CONF_PET`, `YOLO_CONF_PACKAGE`, `YOLO_MIN_AREA_RATIO`, `YOLO_TWOPASS_ENABLED`, `YOLO_TWOPASS_LOW_CONF`, `AUTO_ENHANCE_LOW_LIGHT`, `AI_QUEUE_MAX_SIZE`, `AI_WORKER_THREADS`, `ONNX_INTRA_THREADS`, `ONNX_INTER_THREADS`, `THUMBNAIL_MAX_SIDE`, `THUMBNAIL_WEBP_QUALITY` | `yolo11n`, `ONNX=true`, `640`, `0.45/0.42/0.48/0.40`, `min_area=0.0025`, `twopass=true (0.28)`, `queue=30`, `workers=2`, `thumb=480/72` | Ngưỡng theo từng lớp & lọc hộp nhiễu; PC/VPS 2GB+ có thể nâng `yolo11s` |
| **Face ID** | `FACE_MATCH_THRESHOLD`, `FACE_DETECTION_THRESHOLD`, `FACE_AMBIGUITY_MARGIN`, `FACE_MIN_SIZE_PX`, `FACE_MIN_LAPLACIAN_VAR`, `ANTI_SPOOF_ENABLED` | `0.363`, `0.60`, `0.05`, `28`, `18.0`, `true` | Lọc mặt quá nhỏ/mờ trước SFace + EXIF transpose cho ảnh dọc iPhone |
| **Presence Anti-Spam** | `PRESENCE_ENABLED`, `PRESENCE_ABSENCE_RESET_SEC`, `PRESENCE_HOME_COOLDOWN_SEC`, `PRESENCE_STEADY_COOLDOWN_SEC`, `PRESENCE_INTRUDER_REALERT_SEC`, `PRESENCE_LOITERING_SEC` | `true`, `180`, `600`, `240`, `105`, `60` | Chống spam khi sinh hoạt liên tục; Safety Bypass tức thì cho té ngã / người lạ mới / ROI / tamper / `force_ai` |
| **Vision LLM** | `VISION_LLM_PROVIDER`, `VISION_LLM_API_KEY`, `VISION_LLM_MODEL`, `VISION_LLM_MODEL_DEEP`, `VISION_LLM_ENABLE_DEEP_ON_RED`, `VISION_LLM_GATE_MODE`, `VISION_LLM_MIN_RISK_SCORE`, `VISION_LLM_RESERVE_RED_CALLS`, `VISION_LLM_CONTEXT_EVENTS`, `VISION_LLM_INCLUDE_CROP`, `VISION_LLM_DEDUP_INCIDENT`, `VISION_LLM_BASE_URL`, `VISION_MAX_IMAGE_SIDE`, `VISION_JPEG_QUALITY`, `VISION_LLM_TIMEOUT_SECONDS`, `VISION_LLM_COOLDOWN_SECONDS`, `VISION_LLM_MAX_DAILY_CALLS`, `VISION_ENABLE_ON_YELLOW`, `VEHICLE_PLATE_HINT_ENABLED`, `FALL_ALERT_MIN_CONFIDENCE`, `FALL_COOLDOWN_SECONDS`, `SNAPSHOT_STALE_MINUTES` | `mock`, `gemini-2.5-flash`, `gate=ambiguous_only`, `min_risk=50`, `reserve_red=25`, `context=3`, `include_crop=true`, `dedup=true`, `896px/Q78`, `12s`, `max=200/ngày`, `fall>=0.75` | Smart LLM Cascade routing + tiết kiệm token; hỗ trợ `gemini` / `openai_compatible` (kiểm tra SSRF) |
| **Ops & Alerts** | `BURST_WINDOW_SECONDS`, `DAILY_DIGEST_ENABLED`, `DAILY_DIGEST_TIME`, `ESCALATION_DELAY_MINUTES`, `LOITERING_THRESHOLD_SECONDS`, `CLOCK_DRIFT_WARN_SECONDS`, `LOW_DISK_WARN_PERCENT`, `TRASH_RETENTION_DAYS`, `WEBHOOK_ESCALATION_URL`, `SMTP_*` | `8s`, `21:00`, `3m`, `90s`, `120s`, `15%`, `trash=7d` | Email/Webhook dự phòng khi RED/Té ngã quá hạn |
| **FTP/FTPS, TG & Push** | `FTP_ENABLED`, `FTP_HOST`, `FTP_PORT`, `FTP_PUBLIC_HOST`, `FTP_PASSIVE_PORTS_START/END`, `FTP_TLS_CERT`, `FTP_TLS_KEY`, `TELEGRAM_ENABLED`, `TELEGRAM_UI_HIDDEN`, `TELEGRAM_BOT_TOKEN`, `ALLOWED_CHAT_IDS`, `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY`, `VAPID_SUBJECT` | `2121`, `30000-30010`, `FTP_TLS_*=''`, `TELEGRAM_ENABLED=false`, `TELEGRAM_UI_HIDDEN=true`, `VAPID_*=''` | VPS mở `80`, `443`, `2121`, `30000-30010`; **không** mở `5432`. VAPID tự sinh & mã hóa trong DB nếu bỏ trống |

---

## 6. Danh sách API Endpoints, Phân quyền & Bảo mật

| Nhóm | Method & Path | Chức năng chính | Xác thực / Role | Ghi chú |
|---|---|---|---|---|
| **Health** | `GET /health`, `GET /api/health` | Healthcheck server | Public | Không lộ bí mật |
| **Auth** | `GET /api/auth/status`, `POST /api/auth/setup`, `POST /api/auth/login`, `POST /api/auth/logout` | Trạng thái phiên, Setup Admin đầu tiên, Đăng nhập (2FA) | Public -> Session Cookie | Lockout IP lũy tiến (`5/10/15`), rotate session |
| **Auth 2FA/Sess** | `POST /api/auth/reauth`, `POST /2fa/setup`, `POST /2fa/enable`, `POST /2fa/disable`, `GET/DELETE /sessions`, `POST /sessions/revoke-others`, `POST /change-password` | Sudo 5p, TOTP QR, quản lý thiết bị, thu hồi phiên khác, đổi mật khẩu | Auth (+ Sudo cho `/2fa/disable`) | CSRF Double-Submit; `2fa/enable` trả 8 recovery codes |
| **Ingest** | `POST /api/ingest/{camera_id}` | Nhận ảnh chụp HTTP upload (multipart/raw) -> Bounded AI Queue | `X-Camera-Token` / `Authorization: Bearer` hoặc Session | Sanitize tên file, magic bytes, giới hạn MB/pixel; HTTP 429 nếu đầy queue |
| **Hooks** | `POST /api/hooks/mode`, `POST /api/hooks/presence` | Đổi chế độ nhà & cập nhật hiện diện đa thành viên | `Authorization: Bearer <token>` (`mode:write`) | Tự `away` khi tất cả ra ngoài, về `home` khi người đầu về |
| **System** | `GET /api/system/status`, `PUT /mode`, `POST /mode/cancel-pending`, `PUT/POST /mode-profiles(/reset)`, `POST /panic`, `POST /panic/clear`, `GET /presence`, `POST /maintenance`, `PUT /settings` | Status (ETag), Exit Delay & Auto-Revert, 5 Mode Profiles, Bật/Tắt SOS Panic, Hiện diện, Bảo trì | `Auth` (GET/mode/panic/panic-clear/maint), `Admin+Sudo` (profiles/key/webhook) | ETag `304` + micro-cache; `panic/clear` phát SSE `panic_cleared`; SSRF Guard |
| **Notifications & Push** | `GET /api/notifications`, `POST /{id}/read`, `POST /read-all`, `POST /clear`, `DELETE /{id}`, `POST /{id}/action`, `GET /push/public-key`, `GET /push/devices`, `POST /push/subscribe`, `PATCH/DELETE /push/devices/{device_id}`, `POST /push/test`, `POST /push/rotate-vapid` | Trung tâm thông báo web, xóa lẻ/hàng loạt (cập nhật SSE `notification_badge`), thao tác nhanh inline (`ack`/`snooze`/`fp`/`star`/`nw_night`/`nw_skip`/`panic_clear`), quản lý thiết bị Web Push VAPID | `Auth` (`Admin` cho `clear`/`rotate-vapid`, + `Sudo` khi `clear` `mode="all"`) | Đẩy W3C Web Push qua `pywebpush` (tự động tắt endpoint `404`/`410`) |
| **Cameras** | `GET/POST /api/cameras`, `PATCH/DELETE /{id}`, `POST /rotate-credentials`, `PUT /roi`, `POST /add-ignore-zone`, `POST /set-reference`, `GET /diagnostics`, `GET /heatmap`, `GET /suggested-ignore-zones`, `POST /snooze`, `POST /maintenance` | CRUD camera, Zone/Tripwire Studio, Chấp nhận ignore zone gợi ý, Đặt góc chuẩn, Chẩn đoán, Heatmap `32x18` (TTL 5p) | `Auth` (GET/snooze/maint), `Admin` (CRUD/ROI/ignore/ref), `Sudo` (rotate/delete) | Mật khẩu FTP & Token chỉ hiện khi Sudo mở |
| **Events** | `GET /api/events`, `GET /summary`, `GET /incidents`, `POST /incidents/{id}/ack`, `POST /{id}/ack`, `POST /{id}/analyze-ai`, `POST /{id}/restore`, `DELETE /{id}/permanent`, `POST /{id}/enroll-face`, `POST /bulk`, `POST /purge`, `GET /export.csv`, `GET /{id}/evidence.zip` | Timeline (`q`, `hour`, `cursor`, `only_deleted`), **Summary chuẩn ETag `304`**, Incident đa camera, Phân tích sâu AI thủ công, Active Learning, Bulk, Purge sự kiện & ảnh đính kèm, CSV/ZIP | `Auth`, `Admin` (enroll-face), `Admin+Sudo` (`delete`/`permanent`/`purge` khi `dry_run=false`) | `purge` hỗ trợ `dry_run`, mặc định giữ sự kiện gắn sao, kiểm tra canonical `storage/` |
| **Faces** | `GET/POST /api/faces`, `PATCH/DELETE /{id}`, `POST /{id}/samples`, `DELETE /samples/{sid}`, `POST /compare` | Danh bạ khuôn mặt + Threshold Lab so sánh 2 ảnh | `Auth` (GET/compare), `Admin` (CRUD/upload) | Extract trên thread pool + invalidate `HotCache` |
| **Schedules / AI / Stream** | `CRUD /api/schedules`, `POST /api/assistant/ask`, `POST /api/assistant/clear`, `GET /api/analytics/summary`, `GET /api/stream/events` | Lịch F14, Quản gia AI Hybrid Tool-Calling & xóa session memory, Analytics (ETag `304`) + Reliability Score, SSE real-time (không WebSocket) | `Auth` (`Admin` cho sửa lịch) | Analytics loại bỏ soft-deleted events |
| **Media** | `GET /storage/{subpath}`, `GET /api/media/{subpath}` | Trả ảnh gốc, annotated, thumbnail, crop | Signed URL (`?exp=&sig=`) hoặc Session Cookie | Canonical path traversal check + `Cache-Control: private, no-store` |
| **Admin** | `GET /api/admin/system-health`, `GET /storage-summary`, `POST /cleanup`, `POST /cleanup-orphans`, `GET/POST /backup`, `POST /backup/verify`, `POST /backup/restore`, `GET /audit-logs`, `GET /audit-logs/verify`, `GET/POST/PATCH /users`, `GET/POST/DELETE /api-tokens`, `POST /test-escalation` | Telemetry (`p50`/`p95`, PG tables), **Thống kê dung lượng**, Orphan GC `dry_run`, Backup `.hgbackup`, Verify Audit Chain, Users & Tokens | `Admin` (+ `Sudo` cho cleanup/orphans/backup/restore) | `audit_logs` nối hash SHA-256 (chỉ `SELECT`/`INSERT` dưới `homeguard_app`) |

---

## 7. AI Pipeline, Notification Center, Telegram & Scripts vận hành

- **Models lưu tại `backend/models/` (hoặc root với YOLO fallback):**
  - `yolo11n.onnx` / `yolo11s.onnx` — COCO tracked classes: `person`, `bicycle`, `car`, `motorcycle`, `truck`, `cat`, `dog`, `backpack`, `handbag`, `suitcase` (**Lưu ý bản quyền:** trọng số Ultralytics YOLO11 mang giấy phép **`AGPL-3.0`** kể cả khi export sang `.onnx` và không cài PyTorch trong container).
  - `yolo11n-pose.onnx` `[TÙY CHỌN]` — Sàng lọc té ngã offline (`pose_estimator.py`); tự fallback êm sang heuristic hình hộp/Vision LLM nếu chưa xuất model pose.
  - `face_detection_yunet_2023mar.onnx` + `face_recognition_sface_2021dec.onnx` (nguồn `opencv/opencv_zoo` — YuNet `MIT` / SFace `Apache-2.0`).
- **Quyết định cảnh báo (Vision-First -> Smart LLM Cascade):**
  - **Tuyến 1 (CPU/ONNX, 0 token):** Privacy Mask đen vĩnh viễn -> Illumination Guard & CLAHE+Gamma (khi tối/ngược sáng/IR mờ) -> YOLO + 2-Pass -> Multi-Frame IoU Tracker (lọc bóng ma 1 frame) -> Zone Rules (`ignore` bỏ qua, `forbidden`/`warning` theo `active_modes`, Tripwire, `package_watch`) -> Offline Pose (`pose_fall_score`) + Cross-Cam HSV Re-ID -> Face ID (Quality-Weighted Voting + TTA + `sample_matrix @ q` + Top-K/Margin + Anti-Spoof FFT/moiré + Active Learning 1 chạm) -> Chấm `risk_score` (`0–100`) & `behavior_tag` -> Maintenance Mode / Snooze / Cooldown -> Burst Grouping -> Loitering.
  - **Tuyến 2 (Smart LLM Cascade):** Chỉ gọi LLM khi tuyến 1 đánh dấu mập mờ/nguy cơ cao (`VISION_LLM_GATE_MODE=ambiguous_only`), giữ quota dự phòng `VISION_LLM_RESERVE_RED_CALLS=25` cho cảnh báo `RED`/Té ngã, khử gọi trùng theo burst/`incident_id`, hỗ trợ model sâu `VISION_LLM_MODEL_DEEP` và nút **Phân tích sâu bằng AI** (`POST /api/events/{id}/analyze-ai`).
- **Notification Center, Web Push & Lệnh Telegram (`[TẠM NGẮT MẶC ĐỊNH]`):**
  - **Web-First PWA:** Sự kiện, Daily Digest, Night-Watch Check, Camera Offline/Tamper và Panic SOS đều đổ vào bảng `notifications` + phát SSE real-time + đẩy Web Push VAPID tới thiết bị đăng ký; giữ đầy đủ nút thao tác nhanh (`Đã xem`, `Tạm tắt 15p`, `Báo nhầm`, `Lưu sao`, `Bật Ban đêm`, `Bỏ qua hôm nay`, `Tắt SOS`).
  - **Telegram (`TELEGRAM_ENABLED=false`, `TELEGRAM_UI_HIDDEN=true`):** Bot không khởi chạy và toàn bộ UI cấu hình Telegram được ẩn mặc định; code `telegram_bot.py` & bảng/biến cũ được giữ nguyên để bật lại bất cứ lúc nào (`/start`, `/help`, `/status`, `/home`, `/away`, `/night`, `/guest`, `/vacation`, `/check`, `/digest`, chat F20).

### Lệnh CLI vận hành & kiểm thử thường dùng
```powershell
# 1. Tải model Face & xuất yolo11s / yolo11n-pose ONNX (tùy chọn)
backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py
backend\.venv\Scripts\python.exe backend\scripts\download_yolo_model.py --variant yolo11s

# 2. Chạy Full Docker Compose (http://localhost:8000) & RTSP Bridge [TÙY CHỌN]
docker compose up -d --build
docker compose --profile bridge up -d --build rtsp-bridge
docker compose logs -f homeguard

# 3. Smoke Tests, Đánh giá AI, Bảo mật & Backup trong Container
docker compose exec -T homeguard python backend/scripts/test_deep_regression.py
docker compose exec -T homeguard python backend/scripts/test_web_notifications.py
docker compose exec -T homeguard python backend/scripts/test_phase8_vision_cascade.py
docker compose exec -T homeguard python backend/scripts/test_wave2_features.py
docker compose exec -T homeguard python backend/scripts/test_wave3_features.py
docker compose exec -T homeguard python backend/scripts/test_camera_compat.py
docker compose exec -T homeguard python backend/scripts/eval_ai_quality.py --limit 100
docker compose exec -T homeguard python backend/scripts/security_check.py
docker compose exec homeguard python backend/scripts/backup_pg.py --keep 7

# 4. Chạy Dev Mode tách rời (tùy chọn) + Camera Simulator
$env:PYTHONPATH = "backend"; backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
cd frontend; npm run dev
backend\.venv\Scripts\python.exe simulator\send_test.py --source webcam --index 0 --mode http --motion --preview
```

---

## 8. Frontend Structure & Design System
- **Code Splitting, Phục hồi lỗi & PWA:** `App.jsx` tải sẵn `LoginScreen` & `CommandCenter`; các view/drawer còn lại dùng `React.lazy` + `Suspense` bọc trong [ErrorBoundary.jsx](../frontend/src/components/ui/ErrorBoundary.jsx) (bundle chính sau Branding & UI/UX v2: `315.74 kB` / `92.41 kB` gzip; CSS `60.70 kB` / `12.27 kB` gzip; `CameraManager` `117.07 kB`; `AdminSystemView` `58.53 kB`; `EventTimeline` `44.95 kB`; `NotificationDrawer` `20.23 kB`; `AssistantChat` `13.90 kB`). `main.jsx` gắn `vite:preloadError` chống lặp 15s khi lệch hash chunk; `sw.js` (`homeguard-shell-v3`) chạy network-first HTML + không cache `/api/*`/`/assets/*`, bộ icon v3 (`favicon.ico`, `16/32/180/192/512/512-maskable`) + `BrandLogo.jsx`, giữ nguyên Web Push VAPID + `navigator.setAppBadge`, `pt-safe`/`pb-safe`, chống auto-zoom iOS (`16px`), và tối ưu `100dvh`.
- **Dual-Theme Electric Indigo (`60–30–10`) & Chế độ `Gia đình` / `Quản trị`:**
  - Light Mode mặc định (*Warm Clean Paper*: `--bg-canvas: #FFFFFF`, `--bg-subtle: #F6F7F9`, `--border-subtle: #ECEEF2`, accent Electric Indigo `#4F46E5`).
  - Dark Mode (*Carbon Obsidian*: `--bg-canvas: #0A0A0B`, `--bg-surface: #111113`, `--bg-elevated: #1C1C1F`, viền hairline `rgba(255,255,255,0.08)`, accent `#818CF8`).
  - Chế độ sử dụng (`ui_profile` trong `uiLabels.js` / `useUiProfile.js`): **`family`** (mặc định đơn giản cho người lớn tuổi, `FamilyEventCard` + Lightbox rõ nét, toast `6.5s`, **3 nấc cỡ chữ `normal` / `large` / `xlarge`**), **`admin`** (đầy đủ 8 mục), và khung **`shop`** (chờ bật khi mở rộng Beta).
  - Shell desktop khóa `md:h-[100dvh] md:overflow-hidden` giữ nút `Đăng xuất` neo đáy viewport dù `<main>` cuộn dài; chống FOUC qua `theme-init.js` & đảm bảo `opacity: 1` dưới `prefers-reduced-motion`.
- **Networking & UX:** `api/client.js` gắn `X-CSRF-Token`, tự mở `SudoModal` khi nhận `HTTP 428` và retry, hỗ trợ `AbortController` + debounce `250ms` ở Timeline Search, đồng bộ số liệu qua `GET /api/events/summary`, SSE giữ ổn định qua `useRef` + debounce `250ms` (không ngắt khi đổi `Gia đình ↔ Quản trị`), `HoldSosButton` (`1.5s`) + **`Tắt SOS (Đã an toàn)`**, `AdminSystemView` 5 tab, `NotificationDrawer` xóa lẻ & `Dọn gọn ▾`.

---

## 9. Vấn đề tồn đọng, Hạn chế đã biết & Khuyến nghị tiếp theo
- **Môi trường Docker Full Stack:** Hệ thống chạy full Docker Compose tại `http://localhost:8000` (`homeguard-ai` + `homeguard-postgres`, `DATABASE_URL` & `MIGRATION_DATABASE_URL` trỏ `@postgres:5432`, cổng `5432/tcp` khóa kín trong `internal_net`). `detector.py` chạy trực tiếp `onnxruntime.InferenceSession` + OpenCV + NumPy với `backend/models/yolo11n.onnx` (không có PyTorch/Ultralytics trong container runtime; training tách riêng trong `ml_training/`).
- **Trạng thái Bảo mật & Kiểm thử (`2026-12-31`):** `main.py` giữ logger `httpx` ở mức `WARNING`; `security_check.py` trong container đạt **`PASS=9 | WARN=2 | FAIL=0`** (2 mục `WARN` khi chạy local dev: `APP_ENV=development` và `REQUIRE_CAMERA_TOKEN=false`); `audit_logs` giữ **Append-Only** SHA-256 (`homeguard_app` bị chặn `UPDATE`/`DELETE`/`TRUNCATE`). Các bộ kiểm thử tự động hiện tại đều xanh: **`eval_ai_pipeline.py` `15/15 PASS`** (ONNX CPU `p50=178.1ms`, `p95=288.9ms`, FrameQuality `p50=2.6ms`), **`test_deep_regression.py` `6/6 groups PASSED`**, **`test_data_sync_audit.py` `PASS`** (cả isolated & `--readonly-live`), **`export_training_dataset.py --dry-run` exit 0**, và **`vite build` `0` lỗi (`1623` modules)**. Script `frontend/tests/ui-audit.mjs` đã sẵn sàng (cần cài thêm Playwright/Chromium trên máy dev nếu muốn chụp ảnh tự động).
- **Thành phần chưa tích hợp (`[CHƯA TRIỂN KHAI]`):** Hiện repo chưa có model `MiniFASNet-V2` (đang dùng Anti-Spoof Lite FFT/moiré), chưa có `plate_reader.py` / `requirements-alpr.txt` (chỉ có `plate_hint` qua Vision LLM), chưa có service `mediamtx` (đang dùng `simulator/rtsp_bridge.py` + profile `bridge`). Chi tiết kiểm kê giấy phép & lộ trình thay thế xem tại [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md); chi tiết 5 điểm bảo mật `MỘT PHẦN` (`P1`/`P2`) xem tại [SECURITY_AUDIT_2026.md](SECURITY_AUDIT_2026.md).
- **Đối chiếu sạch cấu trúc (`2026-12-30`):** Route `POST /api/ingest/{camera_id}` thực tế nằm tại `backend/app/routers/ingest.py`; 2 file legacy `Header.jsx` và `HouseModeBar.jsx` đã được dọn khỏi `frontend/src/components/`.
- **Kiến trúc Single-Household & Bản quyền AI:** Hệ thống thiết kế cho **1 hộ gia đình / 1 cửa hàng quen (`Single-Household Ready | Multi-Tenant SaaS: Chưa bật RLS`)** — chưa tách dữ liệu đa khách thuê ở tầng DB. Trọng số `yolo11n.onnx` / `yolo11s.onnx` thuộc giấy phép **`AGPL-3.0`** của Ultralytics ngay cả khi chạy thuần `onnxruntime`.
- **Giới hạn tài nguyên & Web Push trên iOS:** Web Push VAPID cho iPhone bắt buộc truy cập qua **HTTPS**, người dùng tự bấm **`Thêm vào MH chính` (Add to Home Screen)** trên Safari iOS 16.4+, và cấu hình `VAPID_SUBJECT` là `https://...` hoặc `mailto:user@domain.com` thật (**không** dùng `.local` để tránh `403 BadJwtToken` từ Apple APNs). Trên VPS 1GB RAM nên giữ `YOLO_MODEL_VARIANT=yolo11n`, `AI_WORKER_THREADS=1..2`, `POSTGRES mem_limit: 384m` (`shared_buffers=128MB`, `max_connections=25`).
- **Yêu cầu thủ công trước Production:**
  1. Điền `AUTH_SECRET_KEY`, `SECRETS_ENCRYPTION_KEY`, mật khẩu Postgres 2 role từ `generate_env_secrets.py`, chuyển `APP_ENV=production`, `COOKIE_SECURE=true`, `REQUIRE_CAMERA_TOKEN=true`.
  2. Nếu bật lại Telegram (`TELEGRAM_ENABLED=true`), xoay `TELEGRAM_BOT_TOKEN` qua `@BotFather` (`/revoke`) nếu từng chia sẻ.
  3. Dùng Tailscale Serve / WireGuard VPN / Reverse Proxy HTTPS (Caddy/Nginx) cho iPhone PWA Push và bật FTPS (`FTP_TLS_CERT`/`FTP_TLS_KEY`) khi camera gửi ảnh qua Internet.
  4. Chạy `sudo chown -R 1000:1000 data storage ftp_root backend/models` trên host Linux trước khi `docker compose up -d --build`.

---

## 10. Changelog

| Ngày | Phase / Commit | Thay đổi chính | File ảnh hưởng chính | Config / DB thay đổi |
|---|---|---|---|---|
| `2026-12-24` | Phase 6 (Fix PG/TZ/F10/SSE) | Reset & migrate PostgreSQL 17 Docker (`52/52` audit chain `MATCH`, chặn `DELETE/UPDATE` `audit_logs` ở DB); thêm `UtcDateTime` + `datetime.js` sửa lệch `+07:00`; thêm `_AUDIT_WRITE_LOCK`/`pg_advisory_xact_lock` chống fork audit chain; cải thiện JSON fence + prompt F10 & burst fall flag + `camera_fall_enabled`; bỏ GZip trên `/api/stream/*` & thêm Vite proxy `/api/stream` `timeout: 0` | `models.py`, `auth_service.py`, `schemas.py`, `event_service.py`, `vision_llm.py`, `ingestion_service.py`, `main.py`, `stream.py`, `migrate_sqlite_to_pg.py`, `frontend/vite.config.js`, `frontend/src/utils/datetime.js`, `App.jsx`, `EventTimeline.jsx`, `CommandCenter.jsx`, `CameraManager.jsx`, `AdminSystemView.jsx`, `WallboardModal.jsx`, `docs/PROJECT_SNAPSHOT.md` | PostgreSQL local kích hoạt (`127.0.0.1:5432` dev); sửa serialization UTC `+00:00`/`Z` |
| `2026-12-24` | Phase 6 (ONNX-only Slim Docker & Full Compose) | Chuyển `detector.py` sang `onnxruntime.InferenceSession` + OpenCV + NumPy trực tiếp (không còn PyTorch/Ultralytics ở runtime, tách sang `requirements-export.txt`), export `backend/models/yolo11n.onnx` (`10.1 MB`); khóa kín `5432/tcp` trong `internal_net`, chuẩn hóa `.dockerignore`, thêm `COPY .gitignore` & chặn `httpx` log URL Telegram Bot Token; dựng full Docker Compose (`homeguard-ai` `112.9 MiB / 1.367 GiB`, `homeguard-postgres` `27.66 MiB / 384 MiB`, image `408 MB` content / `1.45 GB` disk, `security_check` `PASS=9 | WARN=2 | FAIL=0`, `audit_logs` `52/52` Append-Only) và dọn `12.69 GB` Build Cache + `1.4 GB` `pip` cache | `detector.py`, `requirements.txt`, `requirements-export.txt`, `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `main.py`, `docs/PROJECT_SNAPSHOT.md` | `@postgres:5432`, khóa kín `5432/tcp` trong `internal_net`, ONNX-only CPU runtime |
| `2026-12-24` | Phase 7 (Wave 1 + Wave 2 Camera Intelligence & AI Optimization) | Wave 1: Dual-Theme Minimalist Console (Light *Warm Clean Paper* mặc định + Dark *Carbon Obsidian*, `theme-init.js` chống FOUC). Wave 2: Static Scene Frame-Diff Skip (160x90, trừ Ignore/Privacy mask, bypass `force_analyze=true`), Per-Camera Storm Rate Limit, Camera Tamper Detection (`tamper_occluded`/`tamper_blur`/`tamper_shifted` bằng OpenCV+NumPy), Nhóm & Sắp xếp Camera (`group_name`, `sort_order`, `alert_override_note`), Lịch riêng từng camera (`Asia/Ho_Chi_Minh`), Vạch ảo Tripwire đếm Vào/Ra (`crossed_in`/`crossed_out`), Heatmap 7 ngày `32x18` (TTL 5p trong `HotCache`), Stateful Package Watch (`present`/`picked_up`/`missing_alert`), và Chẩn đoán + Đặt góc chuẩn (`/set-reference`, `/diagnostics`, `/heatmap`); `test_wave2_features.py` PASS 6/6, `security_check.py` `PASS=9 | WARN=2 | FAIL=0`, `audit_logs` `71/71` | `models.py`, `database.py`, `schemas.py`, `cache_service.py`, `tamper_detector.py`, `interfaces.py`, `roi_filter.py`, `pipeline.py`, `rule_engine.py`, `event_service.py`, `camera_service.py`, `ingestion_service.py`, `routers/cameras.py`, `routers/ingest.py`, `scripts/test_wave2_features.py`, `client.js`, `App.jsx`, `CommandCenter.jsx`, `CameraManager.jsx`, `RoiEditorModal.jsx`, `EventTimeline.jsx`, `TestSimulator.jsx`, `docs/PROJECT_SNAPSHOT.md` | Migration PG `007_phase7_wave2_columns` (+SQLite `007_sqlite_wave2`); cột mới trên `cameras` & `events`; endpoint `/set-reference`, `/diagnostics`, `/heatmap` |
| `2026-12-24` | Phase 7 (Wave 3 Advanced Surveillance Modes, Incident Intelligence & Telemetry) | Thêm 2 chế độ `guest` (vùng cấm giữ `RED`, khu chung hạ `YELLOW`) và `vacation` (siết cooldown/loitering, digest `07:30`+`21:00` VN); `mode_profiles_json` chỉnh động 5 chế độ (Admin+Sudo); Exit Delay countdown (`delay_seconds`, `cancel-pending`) & Auto-Revert (`revert_after_minutes`); Panic SOS giữ `1.5s` (`POST /api/system/panic`, cooldown `429`, đính kèm tối đa `5` ảnh ký); Multi-Member Presence Webhook (`member_presences`, `POST /api/hooks/presence`) & Night-Watch Check (`nw_night`/`nw_skip`); Incident Correlation đa camera (`incident_id`, `GET /api/events/incidents`, ack cả chuỗi); ETag `304` + micro-cache, Orphan GC `dry_run=true` (`POST /api/admin/cleanup-orphans`), Telemetry `p50`/`p95` + `pg_total_relation_size`; `test_wave3_features.py` PASS 6/6, `test_wave2_features.py` PASS 6/6, `security_check` `PASS=9 | WARN=2 | FAIL=0`, `audit_logs` `71/71` Append-Only | `config.py`, `models.py`, `database.py`, `schemas.py`, `cache_service.py`, `rule_engine.py`, `event_service.py`, `retention_service.py`, `escalation_service.py`, `scheduler_service.py`, `ingestion_service.py`, `telegram_bot.py`, `assistant_service.py`, `routers/system.py`, `routers/hooks.py`, `routers/events.py`, `routers/analytics.py`, `routers/admin.py`, `scripts/test_wave3_features.py`, `client.js`, `HoldSosButton.jsx`, `App.jsx`, `CommandCenter.jsx`, `CommandPalette.jsx`, `ScheduleManager.jsx`, `EventTimeline.jsx`, `AdminSystemView.jsx`, `WallboardModal.jsx`, `docs/PROJECT_SNAPSHOT.md` | Migration PG `008_phase7_wave3` (+SQLite `008_sqlite_wave3`); bảng mới `member_presences` (cấp quyền `homeguard_app`); cột mới `system_state` & `events.incident_id` |
| `2026-12-24` | Phase 7 (UI Layout, Tắt SOS & Broken Snapshot Fix) | Chuyển bộ chọn 5 chế độ Topbar sang popover dropdown gọn dưới `2xl` (`< 1536px`) & giữ thanh ngang không cắt chữ ở `2xl:`, bỏ `max-w-[1360px] mx-auto` + xếp dọc header sidebar thu gọn (`w-[68px]`) để xóa khoảng trống trái và tránh đè logo; thêm `POST /api/system/panic/clear` + SSE `panic_cleared` + nút `Tắt SOS (Đã an toàn)` trên App & Wallboard; kiểm tra file tồn tại ở `to_camera_response` + fallback `onError` `VideoOff` cho ảnh camera lỗi; cập nhật `ui-audit.mjs` kiểm tra trạng thái thu gọn sidebar `1366x768`/`1440x900` | `routers/system.py`, `services/camera_service.py`, `scripts/test_wave3_features.py`, `frontend/src/api/client.js`, `frontend/src/App.jsx`, `frontend/src/components/CommandCenter.jsx`, `frontend/src/components/WallboardModal.jsx`, `frontend/tests/ui-audit.mjs`, `docs/PROJECT_SNAPSHOT.md` | Không thay đổi DB schema |
| `2026-12-25` | Phase 7 (Universal Camera Compatibility & Connection Wizard) | Cứng hóa `ftp_server.py` (nested subdir chroot, `.txt` FTP test `ftp_test_ok`, `.dav`/`.mp4`/0-byte/`.tmp`/rename handling, `masquerade_address` + cảnh báo LAN, lockout tách `(ip, username)`, phát hiện SSH/SFTP nhầm cổng); mở rộng `ingest.py` & `ingestion_service.py` (multipart mọi field/raw binary, `Authorization: Bearer`, BMP->JPEG, `ImageOps.exif_transpose`, rejection ảnh lỗi không 500 + rate-limit `auth_failed`, SSE `camera_connection_event`); mật khẩu FTP `[A-Za-z0-9]` 14 ký tự; thêm `simulator/rtsp_bridge.py` (`rtsp_transport;tcp`, profile `bridge`), tab `Kết nối` (Connection Wizard) + Live SSE Listener trong `CameraManager.jsx`, `docs/CAMERA_SETUP_GUIDE.md` và `test_camera_compat.py` (PASS 6/6) | `models.py`, `database.py`, `schemas.py`, `cache_service.py`, `camera_service.py`, `cameras.py`, `ingestion_service.py`, `ingest.py`, `ftp_server.py`, `docker-compose.yml`, `.gitignore`, `simulator/rtsp_bridge.py`, `simulator/rtsp_cameras.example.json`, `docs/CAMERA_SETUP_GUIDE.md`, `backend/scripts/test_camera_compat.py`, `client.js`, `SegmentedControl.jsx`, `TestSimulator.jsx`, `App.jsx`, `CameraManager.jsx`, `docs/PROJECT_SNAPSHOT.md` | Migration PG `009_phase7_camera_compat` (+SQLite): 8 cột chẩn đoán/ingest trên `cameras` (`connection_mode`, `last_ingest_status`, `last_ingest_detail`, `last_file_name`, `last_connection_test_at`, `ignored_non_image_count`, `rejected_corrupt_count`, `rejected_bad_token_count`) |
| `2026-12-25` | Phase 8 (Smart AI Brain Upgrade) | Scene-Aware Vision LLM (`build_scene_context` 10p + FP memory, crop ~15%, Smart Routing `VISION_LLM_MODEL_DEEP`, `risk_score` `0..100`, `behavior_tag`, `scene_reasoning_vi`); Offline Fall Pose Stage (`pose_estimator.py` thuần ONNXRuntime + `--pose` export, fallback `chưa cài model pose`); Cross-Camera HSV 3-stripe Appearance Re-ID nối chuỗi `incident_id` + Active Learning gợi ý 1 chạm cho mặt rõ sát ngưỡng (giữ nguyên `RED`); Quản gia AI Hybrid Tool-Calling chỉ-đọc (5 tools, chặn SQL/trash, nhớ 6 lượt / 30p); cụm FP 14 ngày (`IoU>=0.5`, `>=3` lần) gợi ý Ignore Zone trong Zone Studio; Golden Eval CLI `eval_ai_quality.py` & `test_phase8_ai.py` (PASS 7/7) | `.env.example`, `config.py`, `models.py`, `database.py`, `schemas.py`, `pose_estimator.py`, `reid_appearance.py`, `interfaces.py`, `face_recognizer.py`, `pipeline.py`, `vision_llm.py`, `cache_service.py`, `ingestion_service.py`, `event_service.py`, `assistant_service.py`, `telegram_bot.py`, `routers/assistant.py`, `routers/cameras.py`, `routers/admin.py`, `download_yolo_model.py`, `eval_ai_quality.py`, `test_phase8_ai.py`, `client.js`, `EventTimeline.jsx`, `AssistantChat.jsx`, `RoiEditorModal.jsx`, `AdminSystemView.jsx`, `docs/PROJECT_SNAPSHOT.md` | Migration PG `010_phase8_smart_ai_brain` (+SQLite): 8 cột mới trên `events` (`risk_score`, `behavior_tag`, `scene_reasoning_vi`, `pose_fall_score`, `reid_match_score`, `reid_matched_camera`, `suggested_face_id`, `suggested_face_name`) + partial index `ix_events_risk_hot` |
| `2026-12-25` | Phase 8 (Vision-First AI Brain with Smart LLM Cascade) | Tuyến 1 Offline (`0` token): Illumination Guard (`skipped_illumination_frames`), Adaptive Backlight, Multi-Frame IoU Tracker & Ghost Filter (`transient_single_frame`), Offline Fall Pose 4 nhãn (`standing`/`bending_or_crouching`/`sitting`/`lying_or_fall_suspected`) & xác nhận té ngã đa frame `>=0.78`, Face ID Quality-Weighted Voting + FFT/Moiré `spoof_risk_score` heuristic + nhãn sáng mẫu mặt (`dark`/`normal`/`bright` & nhắc thiếu mẫu tối), chấm điểm tất định `compute_offline_risk_and_behavior` (`0..100` + giờ khuya VN `22:30–05:30`). Tuyến 2 Smart LLM Cascade (`VISION_LLM_GATE_MODE=ambiguous_only`, `VISION_LLM_RESERVE_RED_CALLS=25`, khử trùng Burst & Incident Re-ID `>=0.72`, `POST /api/events/{id}/analyze-ai` bấm tay) + Telemetry tiết kiệm token trên System Health & `test_phase8_vision_cascade.py` (PASS 10/10) | `.env.example`, `.gitignore`, `config.py`, `models.py`, `database.py`, `schemas.py`, `tamper_detector.py`, `image_enhancer.py`, `pose_estimator.py`, `face_recognizer.py`, `interfaces.py`, `pipeline.py`, `vision_llm.py`, `cache_service.py`, `camera_service.py`, `rule_engine.py`, `ingestion_service.py`, `event_service.py`, `routers/events.py`, `routers/faces.py`, `routers/admin.py`, `eval_ai_quality.py`, `test_phase8_vision_cascade.py`, `client.js`, `EventTimeline.jsx`, `FaceManager.jsx`, `AdminSystemView.jsx`, `docs/PROJECT_SNAPSHOT.md` | Migration PG `011_phase8_vision_cascade` (+SQLite): `system_state` (`llm_skipped_by_offline_ai`, `llm_skipped_by_dedup`, `llm_called_ambiguous`, `llm_called_manual`), `cameras.skipped_illumination_frames`, `face_embeddings.lighting_condition`, `events` (`pose_label`, `suggested_face_score`, `spoof_risk_score`, `transient_single_frame`, `llm_gate_decision`) |
| `2026-12-27` | Phase 8.5 (Web-First / Zero-External-App & iPhone PWA Web Push) | Tạm ngắt & ẩn Telegram qua `TELEGRAM_ENABLED=false` & `TELEGRAM_UI_HIDDEN=true` (không xóa `telegram_bot.py`/.env/cột cũ); xây dựng Unified Notification Center (`notifications` + `push_subscriptions` + `notification_service.py` + `/api/notifications/*`) thay thế toàn bộ cảnh báo, Digest, Night-Watch, Offline/Tamper, Panic SOS & nút inline (`ack`/`snooze_15m`/`mark_fp`/`star`/`nw_night`/`nw_skip`/`dismiss_sos`); bật W3C Web Push VAPID (`pywebpush`) với SSRF endpoint allowlist, `frontend/public/sw.js` (không cache `/api/*` & `/storage/*`), PNG icon `180/192/512` iPhone PWA, đồng bộ `navigator.setAppBadge`, `NotificationDrawer.jsx`, nâng cấp Chat Hub `AssistantChat.jsx` (chip lệnh + rich cards tương tác + `100dvh`), và `test_web_notifications.py` | `.env.example`, `backend/requirements.txt`, `config.py`, `models.py`, `database.py`, `schemas.py`, `main.py`, `security_utils.py`, `telegram_bot.py`, `notification_service.py`, `routers/notifications.py`, `routers/auth.py`, `routers/system.py`, `routers/hooks.py`, `routers/admin.py`, `routers/assistant.py`, `escalation_service.py`, `health_service.py`, `scheduler_service.py`, `retention_service.py`, `ingestion_service.py`, `auth_service.py`, `assistant_service.py`, `rule_engine.py`, `generate_vapid_keys.py`, `generate_pwa_icons.py`, `test_web_notifications.py`, `sw.js`, `manifest.webmanifest`, `index.html`, `main.jsx`, `client.js`, `webpush.js`, `NotificationDrawer.jsx`, `AssistantChat.jsx`, `App.jsx`, `EventTimeline.jsx`, `AdminSystemView.jsx`, `ScheduleManager.jsx`, `CommandCenter.jsx`, `CameraManager.jsx`, `FaceManager.jsx`, `TestSimulator.jsx`, `WallboardModal.jsx`, `docs/PROJECT_SNAPSHOT.md` | Migration PG `012_web_notifications_push` (+SQLite): bảng `notifications`, `push_subscriptions` (cấp quyền `homeguard_app`), cột `system_state.vapid_public_key` & `vapid_private_key_enc`; thêm `pywebpush>=2.0.0` |
| `2026-12-29` | Phase 8.5 (Mobile PWA Polish & Web Push Security Hardening) | Tối ưu mobile/iPhone PWA (`6284fde`: safe-area `pt-safe`/`pb-safe`, chống auto-zoom `16px`, `100dvh` Chat, Pointer Events ROI, responsive Audit 6 viewport); vá 2 chốt Web Push kiểu Frigate (`GHSA-6hh9-gv48-g8q6` & `GHSA-w3c4-957q-2jw4`): `validate_web_push_keys` kiểm tra base64url + `p256dh` EC P-256 `65B` (`0x04`) + `auth` `16B` tại `/push/subscribe` (HTTP `422`) & lúc gửi + `try/except` cô lập từng thiết bị; siết `validate_push_endpoint` đúng ranh giới nhãn domain (`push.apple.com`, `fcm.googleapis.com`, `notify.windows.com`, `*.push.services.mozilla.com`), kiểm tra DNS công khai (`is_global`, chặn `ipv4_mapped`), chặn HTTP redirect `max_redirects=0` + kiểm tra peer IP trong `_build_safe_push_session`; thêm `validate_vapid_subject` (từ chối `.local`) + `vapid_subject_valid` ở `/system-health`; mở rộng `test_web_notifications.py` (PASS `5/5` trên `.venv`) | `security_utils.py`, `routers/notifications.py`, `notification_service.py`, `main.py`, `routers/admin.py`, `scripts/test_web_notifications.py`, `docs/PROJECT_SNAPSHOT.md`, `README.md` | Không đổi DB schema; bổ sung `vapid_subject_valid` (boolean) trong `GET /api/admin/system-health` |
| `2026-12-30` | Phase 8.5 (Camera Setup Wizard, Thumbnail Origin Fix & Security/License Audit) | Bổ sung Interactive 4-Step Camera Setup Wizard cho 10 hãng camera phổ biến VN (`CameraSetupWizard.jsx`, `cameraBrands.js`, `CameraBrandsGuideModal.jsx`, `CAMERA_SETUP_GUIDE.md`) sinh RTSP URL 100% client-side, chọn nhanh `IP LAN`/`localhost`/`Tailscale`, lệnh `curl.exe` PowerShell và sửa badge SSE theo timestamp thật; sửa fallback ảnh thumbnail vỡ trong `EventTimeline.jsx` (`d78a168`); kiểm toán bảo mật & bản quyền toàn repo tạo `docs/SECURITY_AUDIT_2026.md`, `docs/THIRD_PARTY_NOTICES.md` và đồng bộ `docs/PROJECT_SNAPSHOT.md`, `README.md` | `frontend/src/data/cameraBrands.js`, `CameraSetupWizard.jsx`, `CameraBrandsGuideModal.jsx`, `CameraManager.jsx`, `EventTimeline.jsx`, `docs/CAMERA_SETUP_GUIDE.md`, `docs/SECURITY_AUDIT_2026.md`, `docs/THIRD_PARTY_NOTICES.md`, `docs/PROJECT_SNAPSHOT.md`, `README.md` | Không thay đổi DB schema hoặc backend API |
| `2026-12-30` | UI/UX v2 (`246f749` → `main` `919be29`: Electric Indigo, Family/Admin Profiles, Safe Cleanup & SPA Navigation Fix) | Hoàn tất Wave A + Wave B (`ui_profile` `family` cho người lớn tuổi / `admin` đầy đủ + preset `shop` disabled, `useUiProfile.js`, `uiLabels.js`, `ErrorBoundary`, `DropdownMenu`, `Input`, khóa shell `100dvh` giữ `Đăng xuất` đáy cột trái); tái cấu trúc `AdminSystemView.jsx` thành 5 tab (thêm tab `Dọn dẹp & Dung lượng`, Audit `20/trang`, nhúng `TestSimulator`); bổ sung API dọn dữ liệu an toàn (`GET /api/admin/storage-summary`, `POST /api/events/purge`, `POST /api/notifications/clear`, `DELETE /api/notifications/{id}`, `POST /api/assistant/clear`) giữ sao mặc định + Sudo `428` + Append-Only `audit_logs`; sửa lỗi sập unmount `EventTimeline` (màn hình đen chuyển trang), thêm `vite:preloadError` 15s guard, `sw.js` `homeguard-shell-v2` (network-first HTML + Web Push), FastAPI `404` cho `/assets/*` thiếu; bổ sung `Group 5` trong `test_deep_regression.py` (`5/5` PASS) và cập nhật toàn bộ `docs/*.md` + `README.md` | `backend/app/main.py`, `schemas.py`, `routers/admin.py`, `routers/events.py`, `routers/notifications.py`, `routers/assistant.py`, `services/event_service.py`, `services/cache_service.py`, `scripts/test_deep_regression.py`, `frontend/public/sw.js`, `frontend/src/main.jsx`, `index.css`, `App.jsx`, `client.js`, `useUiProfile.js`, `uiLabels.js`, `ErrorBoundary.jsx`, `DropdownMenu.jsx`, `Input.jsx`, `CommandCenter.jsx`, `EventTimeline.jsx`, `AssistantChat.jsx`, `AdminSystemView.jsx`, `NotificationDrawer.jsx`, `ui-audit.mjs`, `README.md`, `docs/*.md` | Không thay đổi DB schema (giữ PG migration `012_web_notifications_push` và `15` bảng ORM); giữ nguyên real-time **SSE** (không dùng WebSocket) |
| `2026-12-31` | Data Sync, Branding v3, Full-Stack Audit & AI Intelligence / Active Presence Upgrade | Hoàn thiện đồng bộ dữ liệu `GET /api/events/summary` (ETag `304`, `test_data_sync_audit.py`), bộ logo & PWA v3 (`branding/`, `BrandLogo.jsx`, `favicon.ico`, `icon-512-maskable.png`, `sw.js` `homeguard-shell-v3`), 3 nấc cỡ chữ `normal`/`large`/`xlarge`, `FamilyEventCard.jsx` + Lightbox & Sổ tay kết nối 5 tab (`cameraConnectionDocs.js`); vá 11 lỗi Full-Stack (`IdleInTransactionSessionTimeout` trên SSE/AI routes, cách ly IP đăng nhập qua Docker Bridge/Tailscale right-to-left `XFF`, Privacy Mask trước Tamper/Frame-Diff, `ai_queue` `CancelledError`, EXIF dọc iPhone ở Face ID, hoàn quota Vision LLM khi lỗi HTTP, SSE `useRef` + debounce `250ms`, `test_deep_regression.py` `6/6` PASS); nâng cấp toàn diện AI gồm per-class YOLO + geometry filter, `compute_frame_quality`, **Active Presence Session & Smart Cooldown** (`presence_service.py`, chống spam xem TV/đi lại + Safety Bypass té ngã/người lạ mới/ROI/tamper/`force_ai`), **Smart Offline Inference Engine** (`offline_inference.py`), **Adaptive Feedback Memory** (`ai_feedback_service.py` chống Prompt Injection + Gemini Guardrails), Quản gia AI theo `ui_profile`, cùng Active Learning (`export_training_dataset.py`, `ml_training/train_detector.py`, `eval_ai_pipeline.py` `15/15 PASS`, `docs/AI_TRAINING_AND_TUNING.md`) | `.env.example`, `.gitignore`, `branding/*`, `ml_training/*`, `backend/app/config.py`, `database.py`, `schemas.py`, `ai_pipeline/{detector,face_recognizer,image_enhancer,interfaces,offline_inference,pipeline,vision_llm}.py`, `routers/{assistant,cameras,events,faces,ingest,notifications,stream,system}.py`, `services/{ai_feedback_service,ai_queue,assistant_service,auth_service,escalation_service,event_service,health_service,ingestion_service,notification_service,presence_service,retention_service}.py`, `scripts/{eval_ai_pipeline,export_training_dataset,test_data_sync_audit,test_deep_regression}.py`, `simulator/rtsp_bridge.py`, `frontend/{index.html,public/*,src/assets/*,src/App.jsx,src/api/client.js,src/data/*,src/components/*}`, `README.md`, `docs/*.md` | Không thay đổi DB schema (giữ 15 bảng ORM & PG migration `012`); bổ sung biến `YOLO_CONF_*`, `FACE_MIN_*`, `PRESENCE_*` và mở rộng `TRUSTED_PROXIES` |

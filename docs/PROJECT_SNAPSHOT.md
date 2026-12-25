# HomeGuard AI — Project Snapshot (Single Source of Truth)

> Tài liệu này phản ánh **đúng trạng thái mã nguồn thực tế** sau khi hoàn tất **Phase 7 (Wave 1, Wave 2, Wave 3)**. Không chứa giá trị bí mật thật.

---

## 1. Snapshot Header

| Thuộc tính | Giá trị thực tế |
|---|---|
| **Dự án** | HomeGuard AI — Cloud Event-Driven Family AI Surveillance |
| **Phiên bản / Phase** | `v5.0.0` runtime — **Phase 7 (Wave 1 Dual-Theme + Wave 2 Camera Intelligence + Wave 3 Surveillance Modes & Telemetry)** |
| **Ngày cập nhật** | `2026-12-24` |
| **Git HEAD (trước commit Wave 2+3)** | Nhánh `main` tại `e1d7a39` (`feat(ui): Phase 7 Wave 1 dual-theme minimalist console...`) |
| **Python Runtime** | `Python 3.11.9` — Runtime Docker **không còn PyTorch/Ultralytics** (`detector.py` chạy trực tiếp `onnxruntime.InferenceSession` + OpenCV + NumPy với `backend/models/yolo11n.onnx`); gói export `.pt -> .onnx` tách riêng sang `backend/requirements-export.txt` |
| **Frontend Runtime** | `Node v24.12.0` • `react ^18.3.1` • `vite ^6.0.5` • `tailwindcss ^3.4.17` • `postcss ^8.4.49` • `lucide-react ^0.468.0` |
| **Database / Container** | Full Docker Compose: `homeguard-postgres` (`postgres:17-alpine`, khóa kín `5432/tcp` trong `internal_net`, RAM `45.5 MiB / 384 MiB`) + `homeguard-ai` (RAM `126.6 MiB / 1.367 GiB`, image `408 MB` content / `1.45 GB` disk usage) |

### Trạng thái từng Module

| Module | Trạng thái | Ghi chú |
|---|---|---|
| Embedded FTP / FTPS Server | Hoạt động | `pyftpdlib` + lockout `(IP, username)`, nested dir, `.txt` test, `.dav`/0-byte ignore, `masquerade_address` |
| HTTP Ingest + Storm Guard + Bounded AI Queue | Hoạt động | `POST /api/ingest/{camera_id}` (`file`/`image`/`snapshot`/raw binary, Bearer/`X-Camera-Token`, EXIF transpose, BMP->JPEG) |
| RTSP / Snapshot Bridge (Tùy chọn) | Sẵn sàng | `simulator/rtsp_bridge.py` (`rtsp_transport;tcp`, motion gate `160x90`) + profile `bridge` trong Compose |
| AI Object + Enhancer + Frame-Diff + Tamper | Hoạt động | `yolo11n`/`yolo11s` ONNX CPU, Static Frame-Diff Skip (`160x90`, trừ `ignore`/`privacy`), Tamper Detection (`occluded`/`blur`/`shifted`) |
| Zone Studio + Tripwire + Heatmap + Package Watch | Hoạt động | `forbidden`/`warning`/`ignore`/`privacy` + Vạch ảo `tripwire` đếm Vào/Ra, Heatmap 7 ngày `32x18`, Package Watch có trạng thái |
| Face ID (YuNet + SFace + TTA) | Hoạt động | Matrix NumPy cache (`HotCache`), điểm chất lượng 0–100, Anti-Spoof Lite (heuristic), F09 lịch giờ |
| Vision LLM (`F10`/`F11`/`F20`) | Hoạt động / Tùy config | Mặc định `mock`; bật thật khi cấu hình `VISION_LLM_PROVIDER` (`gemini`/`openai_compatible`) + API key |
| Surveillance Modes, Profiles, Delay & Panic SOS | Hoạt động | 5 chế độ (`home`/`away`/`night`/`guest`/`vacation`), `mode_profiles_json`, Exit Delay + Auto-Revert, SOS giữ `1.5s` (cooldown `429`) |
| Multi-Member Presence, Night-Watch & Incidents | Hoạt động | `POST /api/hooks/presence` (`member_presences`), nhắc Night-Watch Telegram, gộp `incident_id` đa camera (`5` phút) |
| PostgreSQL Dual-Role, Orphan GC & Telemetry | Hoạt động (Verified local) | `homeguard-postgres` PG 17 migration `008_phase7_wave3`, `audit_logs` Append-Only `71/71`, ETag `304`, Orphan GC `dry_run=true`, `p50`/`p95` |
| Web Dashboard Dual-Theme & Responsive | Hoạt động | Wave 1 Minimalist Console (Light *Warm Clean Paper* mặc định + Dark *Carbon Obsidian*), `ui-audit.mjs`, SSE, Wallboard |
| Multi-Channel Escalation | Hoạt động / Tùy config | Telegram chạy ngay khi có token; Webhook (`https://` + SSRF Guard) & SMTP kích hoạt khi điền config |

---

## 2. Cây thư mục dự án hiện tại (Actual Tree)

> Không quét `.venv/`, `node_modules/`, `frontend/dist/`, `package-lock.json`, `storage/`, `ftp_root/`, `data/`, `*.onnx`, `*.pt`, `*.db`, `*.jpg`, `*.png`.

```text
homeguard-ai/
├── .dockerignore                     # Loại .env, data/, storage/, .venv/, node_modules/, *.pt, *.onnx khỏi Docker context
├── .env.example                      # Mẫu biến môi trường đầy đủ (Phase 1–6)
├── .gitignore                        # Loại .env, data/, storage/, ftp_root/, *.db, *.pt, *.onnx
├── Dockerfile                        # Multi-stage Node 20 -> Python 3.11-slim + postgresql-client, user non-root
├── docker-compose.yml                # Service postgres:17-alpine (internal_net) + homeguard (mem_limit 1400m)
├── README.md                         # Hướng dẫn chạy local, migrate PostgreSQL, backup & checklist VPS
├── deploy/
│   ├── Caddyfile.example             # Reverse proxy HTTPS + SSE flush_interval -1 + filter query log
│   └── postgres/
│       └── init-roles.sh             # Init scram-sha-256, dual-role homeguard_migrator/homeguard_app, pg_trgm
├── docs/
│   ├── CAMERA_SETUP_GUIDE.md         # Hướng dẫn kết nối đa camera (FTP/FTPS, RTSP Bridge, HTTP Push, Sửa lỗi)
│   └── PROJECT_SNAPSHOT.md           # Tài liệu nguồn sự thật duy nhất (file này)
├── simulator/
│   ├── requirements.txt              # Dependency tối giản cho script simulator client
│   ├── rtsp_bridge.py                # Bridge RTSP/HTTP Snapshot nhẹ (TCP + motion gate 160x90 + backoff)
│   ├── rtsp_cameras.example.json     # Cấu hình mẫu đa camera RTSP/Snapshot dùng biến môi trường
│   └── send_test.py                  # Giả lập camera local: webcam/folder + motion gate -> HTTP/FTP
├── backend/
│   ├── requirements.txt              # Dependencies runtime siêu nhẹ (không PyTorch/Ultralytics)
│   ├── requirements-export.txt       # Dependencies PC-only để export YOLO .pt -> .onnx (ultralytics, torch, onnxscript)
│   ├── scripts/
│   │   ├── download_face_models.py   # Tải YuNet & SFace ONNX từ opencv_zoo vào backend/models/
│   │   ├── download_yolo_model.py    # Export/tải yolo11n / yolo11s sang ONNX
│   │   ├── generate_env_secrets.py   # Sinh AUTH_SECRET_KEY, Fernet key & mật khẩu 2 role PostgreSQL
│   │   ├── migrate_sqlite_to_pg.py   # Copy an toàn read-only SQLite -> PostgreSQL + đối chiếu Parity & Hash
│   │   ├── backup_pg.py              # pg_dump -Fc + mã hóa .hgbackup (scrypt+Fernet) + --verify + giữ N bản
│   │   ├── security_check.py         # Audit CLI xuất PASS/WARN/FAIL cho .env, DB role, append-only & hash chain
│   │   ├── test_wave2_features.py    # Smoke tests Wave 2 (Frame-Diff, Tamper, Tripwire, Lịch cam, Heatmap, Package State)
│   │   └── test_wave3_features.py    # Smoke tests Wave 3 (Guest/Vacation, Exit Delay, SOS, Presence, Incident, Orphan GC, ETag)
│   └── app/
│       ├── config.py                 # Pydantic Settings + tự neo path tương đối theo PROJECT_ROOT
│       ├── database.py               # Engine PostgreSQL/SQLite, connection pool, slow-SQL monitor, advisory migrations (006-008)
│       ├── models.py                 # 13 bảng ORM với JsonbText (JSONB/Text), FloatArrayText (DOUBLE[]/Text)
│       ├── schemas.py                # Request/Response Pydantic schemas (5 HouseModes, ModeProfiles, Incident, Presence)
│       ├── main.py                   # FastAPI lifespan, GZip (bỏ /api/stream/*), Security Headers + CSP/HSTS, SPA static serving
│       ├── ai_pipeline/
│       │   ├── interfaces.py         # DetectionBox, PipelineContext (prev_centroids), PipelineResult (crossed_in/out)
│       │   ├── image_enhancer.py     # Privacy Mask, CLAHE+Gamma ban đêm/ngược sáng, Thumbnail WebP/JPEG 480px
│       │   ├── detector.py           # YOLO11n/s thuần ONNXRuntime InferenceSession + 2-Pass Zoom Re-check (không cần PyTorch)
│       │   ├── yolo_detector.py      # [COMPAT ALIAS] Re-export YoloObjectDetector từ detector.py
│       │   ├── tamper_detector.py    # OpenCV+NumPy Tamper Detection (occluded/blur/shifted) + Static Frame-Diff helper
│       │   ├── roi_filter.py         # Zone Studio: forbidden, warning, ignore, privacy, tripwire đếm Vào/Ra
│       │   ├── face_recognizer.py    # YuNet + SFace TTA, quality score 0–100, Anti-Spoof Lite, vectorized matrix search
│       │   ├── vision_llm.py         # REST client httpx (mock/gemini/openai_compatible), multi-frame burst, SSRF guard
│       │   └── pipeline.py           # Điều phối Privacy -> Enhancer -> YOLO -> ROI/Tripwire -> Face -> Thumbnail -> Annotated
│       ├── routers/
│       │   ├── auth.py               # Setup Admin, Login+2FA, Re-Auth Sudo 5m, 2FA Setup(qr_matrix)/Enable/Disable, Sessions
│       │   ├── hooks.py              # POST /api/hooks/mode & POST /api/hooks/presence (Bearer mode:write)
│       │   ├── system.py             # /status (ETag), PUT /mode (Exit Delay/Auto-Revert), /mode-profiles, /panic SOS, /presence
│       │   ├── cameras.py            # CRUD camera, rotate credentials, ROI/Tripwire, /set-reference, /diagnostics, /heatmap
│       │   ├── events.py             # List (q/hour/cursor/trash), GET/ack /incidents, enroll-face, restore, bulk, CSV, ZIP
│       │   ├── faces.py              # CRUD thành viên, multi-sample quality upload (async thread), /compare
│       │   ├── schedules.py          # CRUD lịch chuyển chế độ nhà tự động (F14)
│       │   ├── assistant.py          # POST /api/assistant/ask ("Quản gia AI" tiếng Việt)
│       │   ├── analytics.py          # Thống kê giờ/ngày, today_hourly 24h, Camera Reliability Score 7d (ETag micro-cache)
│       │   ├── admin.py              # Telemetry p50/p95 + PG table sizes, cleanup, cleanup-orphans (dry_run), backup, audit, users
│       │   ├── stream.py             # GET /api/stream/events (SSE real-time push + keepalive)
│       │   └── media.py              # GET /storage/* & /api/media/* (auth cookie hoặc Signed Media URL HMAC)
│       └── services/
│           ├── ai_queue.py           # Bounded ThreadPoolExecutor (AI_QUEUE_MAX_SIZE=30) chống block event loop & OOM
│           ├── assistant_service.py  # Lõi NLP tiếng Việt (hỗ trợ cả guest/vacation) + đối chiếu ảnh gần nhất
│           ├── auth_service.py       # scrypt, HMAC session cookie, CSRF, Sudo, IP Lockout, CIDR allowlist, hash-chained audit
│           ├── cache_service.py      # HotCache: SFace matrix, CameraRuntimeState, Heatmap 5m, Micro-cache ETag & Latency p50/p95
│           ├── camera_service.py     # Helper Camera, diagnostics, heatmap 32x18, set_reference, Sudo secret masking
│           ├── crypto_service.py     # Fernet secrets DB + .hgbackup mã hóa khóa dẫn xuất từ scrypt
│           ├── escalation_service.py # Nhắc lại RED/Té ngã theo Mode Profile qua Telegram + Webhook (SSRF guard) + SMTP
│           ├── event_service.py      # Keyset cursor, full-text query, trash 7d, Incident correlation/ack, FP memory
│           ├── ftp_server.py         # Embedded FTP/FTPS server (pyftpdlib) + khóa IP brute-force
│           ├── health_service.py     # F05 Offline alert, tăng offline_events_count, tự tắt Maintenance, cảnh báo đĩa <15%
│           ├── ingestion_service.py  # Storm guard, Tamper, Frame-Diff Skip, Camera Schedule, Tripwire, Package State, Incident ID
│           ├── retention_service.py  # Tự dọn sự kiện quá hạn (trừ Starred), Trash 7d, & Orphan Storage GC (dry_run=true)
│           ├── rule_engine.py        # Mode Profiles động (5 modes), đánh giá GREEN/YELLOW/RED, Per-Camera Schedule VN +07:00
│           ├── scheduler_service.py  # Exit Delay, Auto-Revert, Lịch F14, Digest 21:00/Vacation 07:30, Night-Watch Check
│           ├── security_utils.py     # validate_outbound_url chống SSRF (metadata IPs, plain HTTP, private IPs)
│           ├── sse_service.py        # Pub/Sub Queue broadcasting SSE (new_event, tamper_alert, mode_pending, panic, presence)
│           ├── telegram_bot.py       # Bot Telegram: /home /away /night /guest /vacation, Night-Watch inline, ParseMode.HTML
│           └── totp_service.py       # 100% stdlib RFC 6238 TOTP, Recovery Codes & Pure-Python ISO-18004 QR matrix/SVG
└── frontend/
    ├── index.html                    # Entry HTML + theme-init.js chống FOUC + Be Vietnam Pro + PWA manifest link
    ├── package.json                  # React 18, Vite 6, Tailwind 3, PostCSS 8.4.49, Lucide icons
    ├── tailwind.config.js            # Design tokens mapped từ CSS variables Dual-Theme
    ├── vite.config.js                # Proxy /api & /storage (SSE /api/stream timeout: 0) -> localhost:8000 trong dev
    ├── public/
    │   ├── manifest.webmanifest      # PWA metadata
    │   └── theme-init.js             # Script tĩnh gắn theme từ localStorage trước khi React render (an toàn CSP)
    ├── tests/
    │   └── ui-audit.mjs              # Playwright responsive/layout audit (1440x900, 768x1024, 390x844)
    └── src/
        ├── main.jsx                  # ReactDOM root
        ├── index.css                 # Semantic CSS tokens Light (Warm Clean Paper) / Dark (Carbon Obsidian), tabular-nums, print CSS
        ├── App.jsx                   # Minimalist Console Shell, 5-mode SegmentedControl, HoldSosButton, Exit Delay/Panic strips, SSE
        ├── api/client.js             # Fetch wrapper + CSRF header + auto-Sudo 428 retry + Wave 2/3 endpoints
        └── components/
            ├── AdminSystemView.jsx   # [LAZY] 2FA QR, Active Devices, PG Health + Latency p50/p95, Orphan GC dry_run, Backup, Tokens, Audit
            ├── AnalyticsView.jsx     # [LAZY] Hourly/Daily charts, Camera Reliability Score, FP rates, Print PDF
            ├── AssistantChat.jsx     # [LAZY] Khung chat Quản gia AI + xác nhận chuyển 5 chế độ
            ├── CameraManager.jsx     # [LAZY] 4-tab SegmentedControl (Cơ bản/AI & Phá hoại/Lịch riêng/Chẩn đoán), group filter, sort_order
            ├── CommandCenter.jsx     # KPI thoáng, Hatched chart, Risk matrix, Group filter Grid 16:9, Quick Delay/Guest/SOS, Attention table
            ├── CommandPalette.jsx    # Phím tắt Ctrl+K điều hướng nhanh & đổi 5 chế độ nhà
            ├── EventTimeline.jsx     # [LAZY] Danh sách đơn / Theo sự cố (Incident), Tripwire/Tamper/Package badges, Lightbox, Undo Toast
            ├── FaceManager.jsx       # [LAZY] Danh bạ khuôn mặt F08/F09/F22, Threshold Lab + So sánh 2 ảnh + Webcam capture
            ├── Header.jsx            # [LEGACY/UNUSED] Component Header cũ Phase 1
            ├── HouseModeBar.jsx      # [LEGACY/UNUSED] Component chọn chế độ cũ Phase 1
            ├── LoginScreen.jsx       # First-Run Admin Setup + Login + 2FA TOTP / Recovery Code
            ├── RoiEditorModal.jsx    # [LAZY] Zone Studio (Polygon + Tripwire 2 điểm hướng Vào/Ra + Heatmap 7 ngày 32x18)
            ├── ScheduleManager.jsx   # [LAZY] 3 tab SegmentedControl (Lịch & Vision LLM / Kịch bản 5 Modes / Hiện diện & Night-Watch)
            ├── SudoModal.jsx         # Modal Re-Auth 5 phút khi gặp HTTP 428
            ├── TestSimulator.jsx     # [LAZY] Giả lập Webcam (Motion Gate + Heartbeat) & Upload (tùy chọn force_analyze)
            ├── WallboardModal.jsx    # [LAZY] Toàn màn hình treo tường + đồng hồ + SOS + Banner Panic + Marquee Ticker
            └── ui/                   # AnimatedNumber, Badge, Button, Card, ConfirmDialog, EmptyState, HoldSosButton, ImageLightbox, Modal, SegmentedControl, Skeleton, Switch, Toast
        └── utils/
            ├── datetime.js           # parseServerDate (auto-UTC 'Z'), formatTimeVN/DateTimeVN, getDateGroupLabelVN (+07:00)
            └── theme.js              # Quản lý preference Sáng / Tối / Theo hệ thống & đồng bộ meta theme-color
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
  | FastAPI Backend (Uvicorn 1 worker + GZip + CSP/HSTS + CSRF + Sudo + Rate Limit)    |
  |  -> HTTP Ingest đẩy vào Bounded AI Worker Pool (ThreadPoolExecutor, max queue=30)  |
  +---------------------------------------+--------------------------------------------+
                                          |
                                          v
  +------------------------------------------------------------------------------------+
  | AI Pipeline (CPU / ONNX)                                                           |
  |  1. Apply Privacy Mask (che đen vĩnh viễn vùng privacy trước khi lưu raw)          |
  |  2. Image Enhancer (nếu tối/ngược sáng/IR mờ -> CLAHE LAB + Gamma + Unsharp nhẹ)   |
  |  3. YOLO11n / yolo11s ONNX + 2-Pass Zoom Re-check (conf 0.28..thresh) + MultiClass |
  |  4. ROIFilterStage (Ignore Mask, Forbidden/Warning theo active_modes, PackageWatch)|
  |  5. FaceRecognizerStage (YuNet 5-landmark + alignCrop + mirror TTA -> HotCache)    |
  |  6. Sinh Thumbnail WebP <=480px + Annotated JPG                                    |
  +---------------------------------------+--------------------------------------------+
                                          |
                                          v
  +------------------------------------------------------------------------------------+
  | Rule Engine, Burst & Lưu trữ                                                       |
  |  - Check House Mode + Maintenance Mode + Snooze + Cooldown + Dwell-Time Loitering  |
  |  - Burst Grouping (BURST_WINDOW_SECONDS=8): chọn frame mặt đẹp nhất + Multi-Frame  |
  |  - Vision LLM (F10 Té ngã / F11 Mô tả + Plate Hint) -> DB + SSE Live + Telegram    |
  +------------------------------------------------------------------------------------+
```

### Background Tasks trong FastAPI Lifespan
| Task | Module | Chu kỳ mặc định | Trách nhiệm chính |
|---|---|---|---|
| `retention_worker` | `services/retention_service.py` | `RETENTION_INTERVAL_HOURS=6` | Xóa sự kiện không gắn sao > `RETENTION_DAYS` (14d) & xóa hẳn Trash > `TRASH_RETENTION_DAYS` (7d) |
| `health_check_worker` | `services/health_service.py` | `HEALTH_CHECK_INTERVAL_SECONDS=60` | Phát hiện camera Offline (F05), tự tắt Maintenance Mode hết hạn, cảnh báo đĩa VPS < `15%` |
| `schedule_worker` | `services/scheduler_service.py` | `5s` | Exit Delay, Auto-Revert, Lịch F14, Digest `21:00`/Vacation `07:30`, Night-Watch Check (`Asia/Ho_Chi_Minh`) |
| `escalation_worker` | `services/escalation_service.py` | `30s` cố định | Nhắc lại sự kiện `RED`/Té ngã chưa xác nhận theo `escalation_delay_minutes` của Mode Profile |

---

## 4. Database Schema & Bảo mật PostgreSQL

### Các bảng hiện có (`backend/app/models.py` — 13 bảng)
1. `schema_migrations`: `version` (PK), `description`, `checksum`, `applied_at` (`TIMESTAMPTZ`).
2. `users`: `id`, `username` (UNIQUE), `password_hash` (`scrypt`), `role` (`admin`/`viewer`), `is_active`, `token_version`, `totp_secret_enc`, `totp_enabled`, `recovery_codes_json` (`JSONB`), `created_at`, `last_login_at`.
3. `user_sessions`: `id`, `token_hash` (`SHA-256`, UNIQUE), `user_id` (FK `users.id` CASCADE), `ip_address`, `user_agent`, `device_label`, `created_at`, `last_seen_at`, `expires_at`, `revoked_at`, `sudo_until`.
4. `ip_lockouts`: `id`, `ip_address`, `scope` (`web`/`ftp`), `username_key`, `failed_count`, `locked_until`, `last_failed_at`.
5. `api_tokens`: `id`, `name`, `token_prefix`, `token_hash` (`SHA-256`, UNIQUE), `scopes_json` (`JSONB`), `created_by`, `expires_at`, `revoked_at`, `last_used_at`, `created_at`.
6. `audit_logs` (**Append-Only**): `id` (`BIGINT` PG / `INTEGER` SQLite), `created_at`, `username`, `role`, `action`, `target`, `ip_address`, `detail`, `success`, `prev_hash`, `entry_hash` (`SHA-256` nối chuỗi).
7. `system_state`: Singleton `id=1` lưu `house_mode` (`home`/`away`/`night`/`guest`/`vacation`), `mode_profiles_json` (`JSONB`), `pending_house_mode/mode_at/mode_by`, `revert_to_mode/at`, `last_panic_at`, `panic_active_until`, `presence_auto_switch`, `night_watch_enabled/time`, `last_night_watch_date`, `last_vacation_morning_date`, `face_match_threshold`, `face_ambiguity_margin`, `anti_spoof_enabled`, `yolo_model_variant`, `vehicle_plate_hint_enabled`, `vision_*`, `daily_digest_*`, `session_idle_timeout_minutes`, `escalation_delay_minutes`, `loitering_threshold_seconds`, `webhook_escalation_url_enc`, `low_disk_alerted_date`, `maintenance_until/note`.
8. `cameras`: `id` (PK), `name`, `location`, `group_name`, `sort_order`, `alert_override_note`, `ftp_username` (UNIQUE), `ftp_password` (Fernet), `ingest_token` (Fernet), `is_active`, `confidence_threshold`, `cooldown_seconds`, `roi_polygons_json` (`JSONB`), `camera_schedule_json` (`JSONB`), `frame_diff_enabled/threshold`, `skipped_static_frames`, `min_ingest_interval_ms`, `dropped_rate_limit_count`, `tamper_enabled/baseline_sharpness/reference_path`, `last_tamper_alert_at`, `package_watch_enabled`, `package_state`, `package_since_at`, `heartbeat_enabled`, `offline_timeout_minutes`, `last_seen_at`, `is_offline`, `offline_events_count`, `snoozed_until`, `maintenance_*`, `fall_detection_enabled`, `auto_enhance_low_light`, `tracked_classes_json` (`JSONB`), `clock_drift_seconds`, `static_fp_memory_json` (`JSONB`), `last_person_seen_start_at/at`, `last_alert_at`, `last_snapshot_at/path`.
9. `events`: `id` (`BIGINT` PG), `camera_id` (FK `cameras.id` CASCADE), `created_at`, `house_mode`, `alert_level`, `person_count`, `detections_json` (`JSONB`), `matched_faces_json` (`JSONB`), `raw_image_path`, `annotated_image_path`, `thumbnail_path`, `telegram_sent`, `acknowledged`, `acknowledged_at`, `acknowledged_by`, `ai_description`, `risk_hint`, `fall_detected`, `fall_confidence`, `fall_reason_vi`, `vision_*`, `is_starred`, `is_false_positive`, `suspicious_flags_json` (`JSONB`), `burst_group_id`, `burst_frames_json` (`JSONB`), `enhanced_applied`, `detected_classes_json` (`JSONB`), `vehicle_*`, `plate_hint`, `loitering_detected`, `package_detected`, `crossed_in`, `crossed_out`, `incident_id`, `escalated_at`, `suggested_ignore_zone_json` (`JSONB`), **`deleted_at`** (soft-delete 7 ngày), `source`, `notes`.
10. `known_faces`: `id`, `name`, `trust_level`, `always_allowed`, `allowed_days_json` (`JSONB`), `allowed_start`, `allowed_end`, `notify_on_green`.
11. `face_embeddings`: `id`, `face_id` (FK `known_faces.id` CASCADE), `embedding_json` (**`DOUBLE PRECISION[]`** trên PG / JSON Text trên SQLite), `sample_image_path`, `quality_score`, `quality_warnings_json` (`JSONB`).
12. `house_mode_schedules`: `id`, `name`, `target_mode`, `trigger_time`, `days_of_week_json` (`JSONB`), `is_enabled`, `last_triggered_date`.
13. `member_presences`: `id`, `member_key` (UNIQUE), `display_name`, `is_home`, `updated_at` (`homeguard_app` có đủ `SELECT/INSERT/UPDATE/DELETE`).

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
| **AI & Queue** | `YOLO_MODEL_VARIANT`, `YOLO_MODEL_PATH`, `YOLO_USE_ONNX`, `YOLO_IMGSZ`, `DEFAULT_CONFIDENCE`, `YOLO_TWOPASS_ENABLED`, `YOLO_TWOPASS_LOW_CONF`, `AUTO_ENHANCE_LOW_LIGHT`, `AI_QUEUE_MAX_SIZE`, `AI_WORKER_THREADS`, `ONNX_INTRA_THREADS`, `ONNX_INTER_THREADS`, `THUMBNAIL_MAX_SIDE`, `THUMBNAIL_WEBP_QUALITY` | `yolo11n`, `ONNX=true`, `640`, `0.45`, `twopass=true (0.28)`, `queue=30`, `workers=2`, `thumb=480/72` | PC/VPS 2GB+ có thể nâng `YOLO_MODEL_VARIANT=yolo11s` |
| **Face ID** | `FACE_MATCH_THRESHOLD`, `FACE_DETECTION_THRESHOLD`, `FACE_AMBIGUITY_MARGIN`, `ANTI_SPOOF_ENABLED` | `0.363`, `0.60`, `0.05`, `true` | Tinh chỉnh trực tiếp trong Visual Threshold Lab |
| **Vision LLM** | `VISION_LLM_PROVIDER`, `VISION_LLM_API_KEY`, `VISION_LLM_MODEL`, `VISION_LLM_BASE_URL`, `VISION_MAX_IMAGE_SIDE`, `VISION_JPEG_QUALITY`, `VISION_LLM_TIMEOUT_SECONDS`, `VISION_LLM_COOLDOWN_SECONDS`, `VISION_LLM_MAX_DAILY_CALLS`, `VISION_ENABLE_ON_YELLOW`, `VEHICLE_PLATE_HINT_ENABLED`, `FALL_ALERT_MIN_CONFIDENCE`, `FALL_COOLDOWN_SECONDS`, `SNAPSHOT_STALE_MINUTES` | `mock`, `gemini-2.5-flash`, `896px/Q78`, `12s`, `max=200/ngày`, `fall>=0.75` | `gemini` hoặc `openai_compatible` (kiểm tra SSRF) |
| **Ops & Alerts** | `BURST_WINDOW_SECONDS`, `DAILY_DIGEST_ENABLED`, `DAILY_DIGEST_TIME`, `ESCALATION_DELAY_MINUTES`, `LOITERING_THRESHOLD_SECONDS`, `CLOCK_DRIFT_WARN_SECONDS`, `LOW_DISK_WARN_PERCENT`, `TRASH_RETENTION_DAYS`, `WEBHOOK_ESCALATION_URL`, `SMTP_*` | `8s`, `21:00`, `3m`, `90s`, `120s`, `15%`, `trash=7d` | Email/Webhook dự phòng khi RED/Té ngã quá hạn |
| **FTP/FTPS & TG** | `FTP_ENABLED`, `FTP_HOST`, `FTP_PORT`, `FTP_PUBLIC_HOST`, `FTP_PASSIVE_PORTS_START/END`, `FTP_TLS_CERT`, `FTP_TLS_KEY`, `TELEGRAM_BOT_TOKEN`, `ALLOWED_CHAT_IDS` | `2121`, `30000-30010`, `FTP_TLS_*=''` | VPS mở `80`, `443`, `2121`, `30000-30010`; **không** mở `5432` |

---

## 6. Danh sách API Endpoints, Phân quyền & Bảo mật

| Nhóm | Method & Path | Chức năng chính | Xác thực / Role | Ghi chú |
|---|---|---|---|---|
| **Health** | `GET /health`, `GET /api/health` | Healthcheck server | Public | Không lộ bí mật |
| **Auth** | `GET /api/auth/status`, `POST /api/auth/setup`, `POST /api/auth/login`, `POST /api/auth/logout` | Trạng thái phiên, Setup Admin đầu tiên, Đăng nhập (2FA) | Public -> Session Cookie | Lockout IP lũy tiến (`5/10/15`), rotate session |
| **Auth 2FA/Sess** | `POST /api/auth/reauth`, `POST /2fa/setup`, `POST /2fa/enable`, `POST /2fa/disable`, `GET/DELETE /sessions`, `POST /change-password` | Sudo 5p, TOTP QR, quản lý thiết bị, đổi mật khẩu | Auth (+ Sudo cho `/2fa/disable`) | CSRF Double-Submit; `2fa/enable` trả 8 recovery codes |
| **Ingest** | `POST /api/ingest/{camera_id}` | Nhận ảnh chụp HTTP upload -> Bounded AI Queue | `X-Camera-Token` hoặc Session | Sanitize tên file, magic bytes, giới hạn MB/pixel; HTTP 429 nếu đầy queue |
| **Hooks** | `POST /api/hooks/mode`, `POST /api/hooks/presence` | Đổi chế độ nhà & cập nhật hiện diện đa thành viên | `Authorization: Bearer <token>` (`mode:write`) | Tự `away` khi tất cả ra ngoài, về `home` khi người đầu về |
| **System** | `GET /api/system/status`, `PUT /mode`, `POST /mode/cancel-pending`, `PUT/POST /mode-profiles(/reset)`, `POST /panic`, `GET /presence`, `POST /maintenance`, `PUT /settings` | Status (ETag), Exit Delay & Auto-Revert, 5 Mode Profiles, SOS Panic (cooldown `429`), Hiện diện, Bảo trì | `Auth` (GET/mode/panic/maint), `Admin+Sudo` (profiles/key/webhook) | ETag `304` + micro-cache; SSRF Guard; allowlist CIDR |
| **Cameras** | `GET/POST /api/cameras`, `PATCH/DELETE /{id}`, `POST /rotate-credentials`, `PUT /roi`, `POST /set-reference`, `GET /diagnostics`, `GET /heatmap`, `POST /snooze`, `POST /maintenance` | CRUD camera, Zone/Tripwire Studio, Đặt góc chuẩn, Chẩn đoán, Heatmap `32x18` (TTL 5p) | `Auth` (GET/snooze/maint), `Admin` (CRUD/ROI/ref), `Sudo` (rotate/delete) | Mật khẩu FTP & Token chỉ hiện khi Sudo mở |
| **Events** | `GET /api/events`, `GET /incidents`, `POST /incidents/{id}/ack`, `POST /{id}/ack`, `POST /{id}/restore`, `DELETE /{id}/permanent`, `POST /{id}/enroll-face`, `POST /bulk`, `GET /export.csv`, `GET /{id}/evidence.zip` | Timeline (`q`, `hour`, `cursor`, `only_deleted`), Incident đa camera, Active Learning, Bulk, CSV/ZIP | `Auth`, `Admin` (enroll-face), `Admin+Sudo` (`delete`/`permanent`) | Tìm kiếm toàn văn, khóa kéo 7 ngày Thùng rác |
| **Faces** | `GET/POST /api/faces`, `PATCH/DELETE /{id}`, `POST /{id}/samples`, `DELETE /samples/{sid}`, `POST /compare` | Danh bạ khuôn mặt + Threshold Lab so sánh 2 ảnh | `Auth` (GET/compare), `Admin` (CRUD/upload) | Extract trên thread pool + invalidate `HotCache` |
| **Schedules / AI / Stream** | `CRUD /api/schedules`, `POST /api/assistant/ask`, `GET /api/analytics/summary`, `GET /api/stream/events` | Lịch F14, Quản gia AI, Analytics (ETag `304`) + Reliability Score, SSE | `Auth` (`Admin` cho sửa lịch) | Analytics loại bỏ soft-deleted events |
| **Media** | `GET /storage/{subpath}`, `GET /api/media/{subpath}` | Trả ảnh gốc, annotated, thumbnail, crop | Signed URL (`?exp=&sig=`) hoặc Session Cookie | Canonical path traversal check + `Cache-Control: private, no-store` |
| **Admin** | `GET /api/admin/system-health`, `POST /cleanup`, `POST /cleanup-orphans`, `GET/POST /backup`, `POST /backup/verify`, `POST /backup/restore`, `GET /audit-logs`, `GET /audit-logs/verify`, `CRUD /users`, `GET/POST/DELETE /api-tokens`, `POST /test-escalation` | Telemetry (`p50`/`p95`, PG tables), Orphan GC `dry_run`, Backup `.hgbackup`, Verify Audit Chain, Users & Tokens | `Admin` (+ `Sudo` cho cleanup/orphans/backup/restore) | `audit_logs` nối hash SHA-256 |

---

## 7. AI Pipeline, Lệnh Telegram & Scripts vận hành

- **Models lưu tại `backend/models/` (hoặc root với YOLO fallback):**
  - `yolo11n.onnx` / `yolo11s.onnx` — COCO tracked classes: `person`, `bicycle`, `car`, `motorcycle`, `truck`, `cat`, `dog`, `backpack`, `handbag`, `suitcase`.
  - `face_detection_yunet_2023mar.onnx` + `face_recognition_sface_2021dec.onnx` (OpenCV Zoo).
- **Quyết định cảnh báo:**
  - Privacy Mask đen vĩnh viễn -> CLAHE+Gamma (chỉ khi tối/ngược sáng/IR mờ) -> YOLO + 2-Pass -> Zone Rules (`ignore` bỏ qua, `forbidden`/`warning` theo `active_modes`, `package_watch`) -> Face ID (Quality + TTA + `sample_matrix @ q` + Top-K/Margin + Anti-Spoof Lite) -> Maintenance Mode / Snooze / Cooldown -> Burst Grouping -> Loitering -> Vision LLM (F10 Té ngã `>=0.75` / F11 Mô tả + `face_concealed` + `plate_hint`).
- **Lệnh Telegram Bot (`ParseMode.HTML` + `html.escape`, chặn theo `ALLOWED_CHAT_IDS`):**
  - `/start`, `/help`, `/status` (kèm trạng thái Bảo trì/Snooze + nút `Bật lại cam`), `/home`, `/away`, `/night`, `/guest`, `/vacation`, `/check`, `/digest`, chat tiếng Việt tự nhiên (F20).
  - Nút Inline dưới cảnh báo & Night-Watch Check: `Đã xem` (`ack`), `Tạm tắt 15p` (`snooze`), `Báo nhầm` (`fp`), `Lưu bằng chứng` (`star`), `Xác nhận chuyển` (`setmode`), `Bật Ban đêm` (`nw_night`), `Bỏ qua hôm nay` (`nw_skip`).

### Lệnh CLI vận hành & kiểm thử thường dùng
```powershell
# 1. Tải model Face & xuất yolo11s ONNX (tùy chọn VPS 2GB+)
backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py
backend\.venv\Scripts\python.exe backend\scripts\download_yolo_model.py --variant yolo11s

# 2. Chạy Backend Dev + Frontend Dev + Camera Simulator
$env:PYTHONPATH = "backend"; backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
cd frontend; npm run dev
backend\.venv\Scripts\python.exe simulator\send_test.py --source webcam --index 0 --mode http --motion --preview

# 3. Vận hành Full Docker Compose (http://localhost:8000), Smoke Tests & Bảo mật/Backup
docker compose up -d --build
docker compose logs -f homeguard
docker compose exec -T homeguard python backend/scripts/test_wave2_features.py
docker compose exec -T homeguard python backend/scripts/test_wave3_features.py
docker compose exec -T homeguard python backend/scripts/security_check.py
docker compose exec homeguard python backend/scripts/backup_pg.py --keep 7
```

---

## 8. Frontend Structure & Design System
- **Code Splitting:** `App.jsx` tải sẵn `LoginScreen` & `CommandCenter`; các view/modal còn lại dùng `React.lazy` + `Suspense` (bundle chính `246.41 kB` / `73.94 kB` gzip sau Wave 3).
- **Dual-Theme Minimalist Console (Wave 1):**
  - Light Mode mặc định (*Warm Clean Paper*: `--bg-canvas: #FFFFFF`, `--bg-subtle: #F6F7F9`, `--border-subtle: #ECEEF2`, chrome đơn sắc `#111827`).
  - Dark Mode (*Carbon Obsidian*: `--bg-canvas: #0A0A0B`, `--bg-surface: #111113`, `--bg-elevated: #1C1C1F`, viền hairline `rgba(255,255,255,0.08)`).
  - Màu dữ liệu phẳng đồng bộ cả biểu đồ SVG sọc chéo lẫn Heatmap/Matrix: `#34D399` (An toàn), `#FACC15` (Chú ý), `#FBB089` (Mức cao), `#E95D3A` / `#D94E2D` (Khẩn cấp / SOS / Té ngã).
  - Chống FOUC an toàn CSP qua script tĩnh `frontend/public/theme-init.js`, hỗ trợ `Sáng / Tối / Theo hệ thống` & tôn trọng `prefers-reduced-motion`.
- **Networking & UX:** `api/client.js` gắn `X-CSRF-Token`, tự mở `SudoModal` khi nhận `HTTP 428` và retry, hỗ trợ `AbortController` + debounce `250ms` ở Timeline Search, Optimistic UI + Undo Toast `5s`, `HoldSosButton` (`1.5s`), Exit Delay SVG countdown, Responsive Audit (`frontend/tests/ui-audit.mjs`) cho `1440x900`, `768x1024`, `390x844`.

---

## 9. Vấn đề tồn đọng, Hạn chế đã biết & Khuyến nghị tiếp theo
- **Môi trường Docker Full Stack (Verified Phase 7 Wave 3):** Hệ thống chạy full Docker Compose tại `http://localhost:8000` (`homeguard-ai` + `homeguard-postgres`, `DATABASE_URL` & `MIGRATION_DATABASE_URL` trỏ `@postgres:5432`, cổng `5432/tcp` khóa kín trong `internal_net`). Nhờ `detector.py` chạy trực tiếp `onnxruntime.InferenceSession` + OpenCV + NumPy với `backend/models/yolo11n.onnx` (không có PyTorch/Ultralytics trong container runtime), `docker stats --no-stream` thực tế sau Wave 3 đạt **`126.6 MiB / 1.367 GiB`** (`homeguard-ai`) và **`45.5 MiB / 384 MiB`** (`homeguard-postgres`).
- **Trạng thái Bảo mật & Audit:** `main.py` đã đặt logger `httpx` ở mức `WARNING` để chặn log URL chứa `TELEGRAM_BOT_TOKEN`. `security_check.py` trong container đạt **`PASS=9 | WARN=2 | FAIL=0`** (2 mục `WARN` dự kiến khi test HTTP local: `APP_ENV=development` và `REQUIRE_CAMERA_TOKEN=false`, cần đổi sang `production` & `true` khi lên VPS); `audit_logs` giữ nguyên **`71/71`** bản ghi hash chain và chặn `UPDATE`/`DELETE` dưới role `homeguard_app`. `test_wave2_features.py` PASS `6/6` và `test_wave3_features.py` PASS `6/6`.
- **Giới hạn tài nguyên VPS 1GB RAM:** Khuyến nghị giữ `YOLO_MODEL_VARIANT=yolo11n`, `AI_WORKER_THREADS=1..2`, `POSTGRES` giới hạn `mem_limit: 384m` (`shared_buffers=128MB`, `max_connections=25`).
- **Yêu cầu thủ công trước Production:**
  1. Xoay `TELEGRAM_BOT_TOKEN` qua `@BotFather` (`/revoke`) nếu từng chia sẻ.
  2. Điền `AUTH_SECRET_KEY`, `SECRETS_ENCRYPTION_KEY`, mật khẩu Postgres 2 role từ `generate_env_secrets.py`.
  3. Dùng Tailscale/WireGuard VPN hoặc bật FTPS (`FTP_TLS_CERT`/`FTP_TLS_KEY`) khi camera gửi ảnh qua Internet.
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

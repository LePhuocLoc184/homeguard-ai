# HomeGuard AI (Phase 1–6 Production)

Hệ thống giám sát nhà cửa thông minh chạy nhẹ trên Cloud VPS (1–2 vCPU, 1–2GB RAM, không GPU) theo kiến trúc **Event-Driven (Push)** qua **FTP/FTPS** hoặc **HTTP Upload**. Tài liệu kiến trúc chi tiết nằm tại [docs/PROJECT_SNAPSHOT.md](docs/PROJECT_SNAPSHOT.md).

## Tổng quan tính năng (Phase 1–6)
- **Ingestion & AI CPU:** FTP/FTPS + HTTP Upload, Bounded AI Queue (`AI_QUEUE_MAX_SIZE=30`), CLAHE+Gamma ban đêm, `yolo11n`/`yolo11s` ONNX + 2-Pass Zoom Re-check, YuNet+SFace TTA + vectorized NumPy matrix match, Anti-Spoof Lite, Burst Grouping, Thumbnail WebP 480px, Vision LLM (`F10`/`F11`/`F20`).
- **PostgreSQL Dual-Role & Bảo mật:** `psycopg[binary]` (`TIMESTAMPTZ`, `JSONB` GIN, `DOUBLE PRECISION[]`, `pg_trgm`), phân quyền `homeguard_migrator` vs `homeguard_app` (**append-only `audit_logs`** chỉ SELECT/INSERT + SHA-256 hash chain), TOTP 2FA + Recovery Codes, Sudo Re-Auth, CSRF Double-Submit, CSP/HSTS, Signed Media URLs, SSRF Guard, Fernet Secrets.
- **Vận hành thông minh:** Tìm kiếm toàn văn tiếng Việt (`?q=...`), Keyset Cursor Pagination, Chế độ Bảo trì (toàn nhà / từng cam), Thùng rác mềm 7 ngày + Undo Toast 5s, Camera Reliability Score, Báo cáo In/PDF, Escalation (Telegram/Webhook/SMTP), iPhone Shortcuts webhook.

## Chạy Local (Windows `.venv` — SQLite fallback)
```powershell
backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```

## Chuyển sang PostgreSQL bảo mật & chạy Production (Docker)
1. **Sinh secrets & mật khẩu mạnh** (không ghi đè `.env`):
   ```powershell
   backend\.venv\Scripts\python.exe backend\scripts\generate_env_secrets.py
   ```
   Dán vào `.env` (chú ý cấu hình `POSTGRES_*`, `DATABASE_URL` dùng `homeguard_app`, `MIGRATION_DATABASE_URL` dùng `homeguard_migrator`).
2. **Khởi chạy PostgreSQL trước:**
   ```bash
   docker compose up -d postgres
   ```
3. **Di chuyển dữ liệu từ `data/homeguard.db` (không mất dữ liệu, chỉ đọc file gốc):**
   (Nếu chạy từ host vào container `postgres`, mở tạm port loopback `127.0.0.1:5432:5432` trong `docker-compose.yml` rồi đóng lại sau khi xong):
   ```powershell
   $env:PYTHONPATH = "backend"
   backend\.venv\Scripts\python.exe backend\scripts\migrate_sqlite_to_pg.py --sqlite data/homeguard.db --pg-url postgresql+psycopg://homeguard_migrator:<PASS>@127.0.0.1:5432/homeguard
   ```
4. **Kiểm tra an ninh:**
   ```powershell
   $env:PYTHONPATH = "backend"
   backend\.venv\Scripts\python.exe backend\scripts\security_check.py
   ```
5. **Sao lưu & kiểm tra PostgreSQL định kỳ:**
   ```powershell
   $env:PYTHONPATH = "backend"
   backend\.venv\Scripts\python.exe backend\scripts\backup_pg.py --passphrase "<PASS>" --keep 7
   ```
6. **Checklist VPS:** bật `APP_ENV=production`, `COOKIE_SECURE=true`, `ALLOWED_ORIGINS` & `PUBLIC_BASE_URL` = domain HTTPS, `REQUIRE_CAMERA_TOKEN=true`, `TRUSTED_PROXIES`, xoay `TELEGRAM_BOT_TOKEN` qua `/revoke`, dùng Tailscale VPN hoặc FTPS thay FTP thường, mở port `80/443/2121/30000-30010` (không mở `5432`), chạy `sudo chown -R 1000:1000 data storage ftp_root backend/models`, rồi `docker compose up -d --build` kèm [deploy/Caddyfile.example](deploy/Caddyfile.example).

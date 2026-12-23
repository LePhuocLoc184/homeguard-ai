# HomeGuard AI (Phase 1–4 Production-Ready)

Hệ thống giám sát nhà cửa thông minh chạy nhẹ trên Cloud VPS (1–2 vCPU, 1–2GB RAM, không GPU) theo kiến trúc **Event-Driven (Push)** qua **FTP** hoặc **HTTP Upload**.

## Kiến trúc tổng thể
- **Phase 1**: FTP Server (`pyftpdlib`), HTTP Upload (`POST /api/ingest/{camera_id}`), YOLO11n/ONNX CPU, Rule Engine + Cooldown, SQLite, Auto-Retention, Telegram Bot.
- **Phase 2**: Vẽ vùng cấm **ROI** (`F07`), Danh bạ khuôn mặt **YuNet + SFace** + Khung giờ (`F08/F09/F22`), Lịch tự động (`F14`), Health Check (`F05`), Nút tương tác Telegram (`F19`).
- **Phase 3**: **Vision LLM ("Quản gia AI")** mô tả tiếng Việt (`F11`), Phát hiện nghi vấn té ngã theo camera (`F10`), Chat hỏi đáp tiếng Việt qua Telegram & Web (`F20`).
- **Phase 4 (Production-Ready)**:
  - **Bảo mật (`F24`)**: Đăng nhập `scrypt` + HttpOnly HMAC Cookie, First-Run Admin Setup, RBAC (`admin` / `viewer`), bảo vệ `/storage/*` media, `X-Camera-Token`, chống brute-force Login & FTP, sanitize ảnh upload, Security Headers & Audit Logs.
  - **Vận hành thông minh**: Burst Grouping (gom ảnh liên tiếp), cờ `suspicious_flags` (`face_concealed`...), `Starred` (miễn tự xóa) & `False Positive`, Daily Digest (`21:00` / `/digest`), SSE Real-time Dashboard, Analytics, Backup `.zip` & Export CSV.

## Chạy Local (Windows `.venv`)
```powershell
# 1. Tải model khuôn mặt (nếu chưa có)
backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py

# 2. Chạy Backend
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```
Mở `http://localhost:8000` (hoặc chạy `npm run dev` trong `frontend/` để dev ở `http://localhost:5173`).

## Checklist đưa lên Cloud VPS (Docker + Caddy HTTPS)
1. Copy `.env.example` → `.env` và cấu hình:
   - `APP_ENV=production` (ẩn `/docs`, `/redoc`, `/openapi.json`)
   - `COOKIE_SECURE=true` (khi chạy sau HTTPS Caddy)
   - `ALLOWED_ORIGINS=https://cam.yourdomain.com`
   - `PUBLIC_BASE_URL=https://cam.yourdomain.com`
   - `FTP_PUBLIC_HOST=<IP_PUBLIC_VPS>`
   - `REQUIRE_CAMERA_TOKEN=true` (khi dùng HTTP camera ngoài Internet)
   - Tạo `AUTH_SECRET_KEY` ngẫu nhiên dài và kiểm tra `TELEGRAM_BOT_TOKEN` (nên xoay token qua `/revoke` trên BotFather nếu từng chia sẻ).
2. Mở firewall VPS cho các port: `80`, `443` (Caddy HTTPS), `2121` (FTP), `30000-30010` (FTP Passive).
3. Chạy `docker compose up -d --build` và gắn [deploy/Caddyfile.example](file:///deploy/Caddyfile.example).

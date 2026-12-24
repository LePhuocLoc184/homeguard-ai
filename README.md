# HomeGuard AI (Phase 1–5 Pro Edition)

Hệ thống giám sát nhà cửa thông minh chạy nhẹ trên Cloud VPS (1–2 vCPU, 1–2GB RAM, không GPU) theo kiến trúc **Event-Driven (Push)** qua **FTP/FTPS** hoặc **HTTP Upload**.

## Kiến trúc tổng thể
- **Phase 1**: FTP Server (`pyftpdlib`), HTTP Upload (`POST /api/ingest/{camera_id}`), YOLO11n/ONNX CPU, Rule Engine + Cooldown, SQLite, Auto-Retention, Telegram Bot.
- **Phase 2**: ROI (`F07`), Danh bạ khuôn mặt **YuNet + SFace** + Khung giờ (`F08/F09/F22`), Lịch tự động (`F14`), Health Check (`F05`), Nút Telegram (`F19`).
- **Phase 3**: Vision LLM mô tả tiếng Việt (`F11`), nghi vấn té ngã (`F10`), Quản gia AI chat (`F20`).
- **Phase 4**: Đăng nhập + RBAC, SSE real-time, Burst Grouping, Starred/False Positive, Daily Digest, Analytics, Backup.
- **Phase 5 (Pro Edition)**:
  - **AI CPU**: tăng sáng đêm/ngược sáng (CLAHE + Gamma), `yolo11n`/`yolo11s` + 2-Pass Zoom Re-check, theo dõi xe/túi/thú cưng, chấm điểm chất lượng mặt + `alignCrop` + TTA + Top-K/Margin, Anti-Spoof Lite (heuristic), Active Learning 1 chạm, Vision LLM đa khung hình, gợi ý biển số.
  - **Bảo mật**: 2FA TOTP + Recovery Codes, quản lý thiết bị đăng nhập, Sudo Re-Auth 5 phút, CSRF + CSP + HSTS, Signed Media URL, mã hóa secrets (Fernet), backup mã hóa `.hgbackup`, khóa IP lũy tiến, IP Allowlist, Audit Log hash-chain, Scoped API Token, FTPS.
  - **UI**: Top Status Bar, Wallboard, Story Timeline + Before/After Slider, Zone Studio (Cấm/Cảnh báo/Bỏ qua/Che riêng tư), Threshold Lab.
  - **Gia đình**: Zone rules theo chế độ nhà, Escalation (Telegram/Webhook/Email), Package Watch, Loitering, iPhone Shortcuts webhook, Clock Drift, cảnh báo ổ đầy.

## Chạy Local (Windows `.venv`)
```powershell
backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000
```
Mở `http://localhost:8000` (hoặc `npm run dev` trong `frontend/` → `http://localhost:5173`).

## Hướng dẫn nhanh Phase 5

### 1. Sinh khóa bảo mật (`.env`)
```powershell
# AUTH_SECRET_KEY
backend\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
# SECRETS_ENCRYPTION_KEY (Fernet) — mã hóa mật khẩu FTP, API key, TOTP secret trong DB
backend\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```
> Giữ `SECRETS_ENCRYPTION_KEY` cẩn thận: mất key thì không giải mã lại được secrets đã lưu (phải đặt lại mật khẩu FTP / API key). Nếu chưa đặt key, hệ thống vẫn chạy và cảnh báo trên trang Hệ thống.

### 2. Bật 2FA
Trang **Hệ thống → Xác thực 2 lớp → Thiết lập 2FA** → quét QR bằng Google Authenticator / Apple Passwords → nhập mã 6 số → **lưu 8 Recovery Codes** (chỉ hiện 1 lần). Các thao tác nhạy cảm (backup, xem mật khẩu FTP, tắt 2FA, xóa camera...) sẽ yêu cầu Sudo Re-Auth 5 phút.

### 3. Đổi sang `yolo11s` (chính xác hơn, cần ~2GB RAM)
```powershell
backend\.venv\Scripts\python.exe backend\scripts\download_yolo_model.py --variant yolo11s
```
Sau đó chọn `yolo11s` ở **Hệ thống → Model AI** (hoặc `YOLO_MODEL_VARIANT=yolo11s`). Thiếu file ONNX sẽ tự quay về `yolo11n`.

### 4. iPhone Shortcuts / GPS webhook
1. **Hệ thống → Token tự động hóa** → tạo token quyền `mode:write` → copy (chỉ hiện 1 lần).
2. Shortcuts → Tự động hóa → *Rời đi / Đến nơi* hoặc *Wi-Fi* → tác vụ **Lấy nội dung URL**:
```bash
curl -X POST "https://cam.yourdomain.com/api/hooks/mode" \
  -H "Authorization: Bearer <TOKEN>" -H "Content-Type: application/json" \
  -d '{"house_mode":"away","source_label":"iphone"}'
```

### 5. Camera ngoài mạng LAN: dùng VPN hoặc FTPS
FTP thường **không mã hóa** (lộ mật khẩu + ảnh). Khuyến nghị:
- **Tailscale / WireGuard**: camera/NVR + VPS cùng mạng riêng; có thể đặt `ADMIN_IP_ALLOWLIST=100.64.0.0/10` để chỉ cho truy cập trang quản trị qua Tailscale.
- **FTPS (Explicit TLS)**: đặt `FTP_TLS_CERT`, `FTP_TLS_KEY` (vd chứng chỉ Let's Encrypt) và chọn "FTP over TLS/FTPES" trong app camera.

## Checklist đưa lên Cloud VPS (Docker + Caddy HTTPS)
1. Copy `.env.example` → `.env`: `APP_ENV=production`, `COOKIE_SECURE=true`, `ALLOWED_ORIGINS` / `PUBLIC_BASE_URL=https://cam.yourdomain.com`, `FTP_PUBLIC_HOST=<IP_VPS>`, `REQUIRE_CAMERA_TOKEN=true`, `AUTH_SECRET_KEY`, `SECRETS_ENCRYPTION_KEY`, `TRUSTED_PROXIES` (IP của Caddy). Xoay `TELEGRAM_BOT_TOKEN` qua `/revoke` nếu từng chia sẻ.
2. Mở firewall: `80`, `443`, `2121` (FTP/FTPS), `30000-30010` (Passive).
3. `sudo chown -R 1000:1000 data storage ftp_root backend/models` (container chạy non-root).
4. `docker compose up -d --build` và dùng [deploy/Caddyfile.example](deploy/Caddyfile.example).

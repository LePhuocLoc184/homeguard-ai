# HomeGuard AI (Phase 1 + Phase 2)

Hệ thống giám sát nhà cửa thông minh chạy nhẹ trên Cloud VPS (1–2 vCPU, 1–2GB RAM, không GPU) theo kiến trúc **Event-Driven (Push)** qua **FTP** hoặc **HTTP Upload**.

## Tính năng đã triển khai
- **Phase 1**: Embedded FTP Server (`pyftpdlib`), HTTP Upload (`POST /api/ingest/{camera_id}`), YOLO11n/ONNX CPU-only, Rule Engine + Cooldown, SQLite, Auto-Retention, Telegram Bot (`/status`, `/home`, `/away`, `/night`, `/check`).
- **Phase 2**:
  - **F07 (ROI đa giác)**: Vẽ vùng cấm chuẩn hóa `0.0 -> 1.0` trên ảnh nền, ảnh upload hoặc chụp trực tiếp từ webcam.
  - **F08 + F09 + F22 (Face ID + Khung giờ)**: Nhận diện khuôn mặt nhẹ bằng OpenCV **YuNet + SFace** (`GREEN` người nhà / `YELLOW` khách quen / `RED` người lạ hoặc ngoài khung giờ), đăng ký nhiều ảnh mẫu từ file hoặc webcam.
  - **F14 (Lịch tự động)**: Chuyển chế độ nhà theo giờ (`Asia/Ho_Chi_Minh`).
  - **F05 (Health Check)**: Theo dõi `last_seen_at` và cảnh báo Telegram khi camera mất kết nối / kết nối lại.
  - **F19 (Telegram Interactive)**: Nút bấm `Tạm tắt cam 15p` và `Xác nhận an toàn` ngay dưới ảnh cảnh báo.
  - **Webcam Test Simulator**: Test trực tiếp trên Web Dashboard (Motion Gate + Heartbeat) hoặc qua `simulator/send_test.py`.

## Tải model khuôn mặt YuNet + SFace (Phase 2)
```bash
backend\.venv\Scripts\python.exe backend\scripts\download_face_models.py
```

## Chạy Local (Windows `.venv`)
```powershell
# 1. Backend (từ thư mục gốc homeguard-ai)
$env:PYTHONPATH = "backend"
backend\.venv\Scripts\uvicorn.exe app.main:app --host 0.0.0.0 --port 8000

# 2. Frontend dev (nếu cần hot-reload ở http://localhost:5173)
cd frontend
npm run dev
```

## Kiểm thử với Webcam Simulator (`simulator/send_test.py`)
```powershell
# HTTP + Motion Gate + Preview (nhấn Space để chụp tay, q để thoát)
backend\.venv\Scripts\python.exe simulator\send_test.py --source webcam --index 0 --mode http --camera-id <camera_id> --motion --cooldown 5 --preview

# FTP qua server nội bộ
backend\.venv\Scripts\python.exe simulator\send_test.py --source webcam --index 0 --mode ftp --camera-id <camera_id> --ftp-user <user> --ftp-pass <pass> --preview
```

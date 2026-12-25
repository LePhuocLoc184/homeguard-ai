# Hướng dẫn kết nối Đa Camera vào HomeGuard AI

Tài liệu hướng dẫn cấu hình các dòng camera phổ biến tại gia đình để đẩy ảnh snapshot về **HomeGuard AI** theo kiến trúc **Event-Driven (nhẹ CPU/RAM)**, không tốn băng thông kéo RTSP 24/7 lên Cloud.

---

## 1. Phân loại nhanh: Camera của bạn dùng cách nào?

| Loại camera / Hãng phổ biến | Cách kết nối tối ưu | Cổng sử dụng |
|---|---|---|
| **Dahua, Hikvision, KBVision, Reolink, Amcrest, Uniview** (camera PoE/IP hoặc đầu ghi NVR) | **FTP / FTPS Push** (camera tự gửi ảnh khi phát hiện chuyển động) | TCP `2121` + Passive `30000-30010` |
| **EZVIZ, Tapo, Imou, Yoosee, Tuya Wi-Fi** (không có mục FTP trong app) | **RTSP Bridge (`simulator/rtsp_bridge.py`)** chạy trên máy LAN / Raspberry Pi | RTSP nội bộ `554` → đẩy HTTP `8000` |
| **ESP32-CAM, Script Python, Home Assistant, Webhook NVR** | **HTTP Push** (`POST /api/ingest/{camera_id}`) | HTTP/HTTPS `8000` |
| **Laptop Webcam / Điện thoại cũ** | **Web Simulator** hoặc `simulator/send_test.py` | Trình duyệt / HTTP `8000` |

---

## 2. Kết nối qua FTP / FTPS (Ưu tiên cho Camera IP & NVR)

### Lưu ý mạng trước khi cấu hình
- **Không** để `FTP_PUBLIC_HOST=localhost` hoặc `127.0.0.1` trong `.env` nếu camera nằm ở thiết bị khác trong LAN/Internet.
  - Chạy nội bộ gia đình: đặt `FTP_PUBLIC_HOST=<IP_LAN_MÁY_CHỦ>` (ví dụ `192.168.1.50`).
  - Chạy Cloud VPS / VPN: đặt `FTP_PUBLIC_HOST=<IP_PUBLIC_HOẶC_TAILSCALE>` và mở Firewall TCP `2121` + `30000-30010`.
- HomeGuard AI dùng **FTP / FTPS (Explicit TLS)** tại cổng `2121` — **KHÔNG dùng SFTP (cổng 22)**.
- Bật **Passive Mode (PASV)** trên camera để tránh lỗi tường lửa NAT.
- Sử dụng nút **"Tạo mật khẩu FTP an toàn"** trong tab **Kết nối** của Camera trên Web để sinh mật khẩu chỉ gồm chữ và số (`[A-Za-z0-9]`), tránh lỗi tương thích ký tự đặc biệt trên firmware camera đời cũ.

### Cấu hình theo từng hãng
1. **Dahua / KBVision:**
   - Vào Web UI của camera → *Setting → Network → FTP*.
   - Tick **Enable FTP**, Server Address = `FTP_PUBLIC_HOST`, Port = `2121`.
   - Nhập Username & Password từ tab **Kết nối** trên HomeGuard AI.
   - Remote Directory: `/` (chấp nhận tự tạo thư mục con theo ngày/giờ của Dahua).
   - Bật *Snapshot* trong *Event → Video Detection → Motion Detection* (hoặc IVS) và tick **FTP**.
   - Bấm nút **Test** — HomeGuard AI sẽ nhận file `.txt` test và báo xanh ngay lập tức tại tab **Kết nối** (Live SSE).

2. **Hikvision / Hilook:**
   - *Configuration → Network → Advanced Settings → FTP*.
   - Server Address = `FTP_PUBLIC_HOST`, Port = `2121`, Directory Structure = `Save in root directory` (hoặc tạo sub-folder theo ngày đều được).
   - Bật **Passive Mode** nếu có checkbox; **Upload Picture** = Enable; bấm **Test** để xác nhận.
   - Trong *Event → Basic Event → Motion Detection → Linkage Method*, tick **Upload to FTP**.

3. **Reolink:**
   - *Device Settings → Network → Advanced → FTP*.
   - Server = `FTP_PUBLIC_HOST`, Port = `2121`, FTP Mode = **PASV**, Upload = **Pictures only**.
   - Đặt Subdirectory = `/` (tránh đẩy video `.mp4` nếu không cần — tuy nhiên nếu camera lỡ đẩy `.mp4`/`.dav`/`.avi`, HomeGuard AI sẽ tự bỏ qua an toàn không gây lỗi).

---

## 3. Kết nối Camera Wi-Fi qua RTSP Bridge (`EZVIZ`, `Tapo`, `Imou`, `Yoosee`)

Khi camera chỉ hỗ trợ xem RTSP nội bộ:
1. Tạo cấu hình từ file mẫu:
   ```bash
   copy simulator\rtsp_cameras.example.json simulator\rtsp_cameras.json
   ```
2. Đặt URL RTSP và `X-Camera-Token` vào biến môi trường (tuyệt đối không lưu password trực tiếp lên Git):
   ```powershell
   $env:CAM_SAN_VUON_RTSP_URL = "rtsp://admin:<MÃ_XÁC_THỰC>@192.168.1.88:554/h264_stream"
   $env:CAM_SAN_VUON_TOKEN = "<INGEST_TOKEN_TRONG_WEB>"
   python simulator/rtsp_bridge.py --config simulator/rtsp_cameras.json
   ```
   - Bridge chỉ giải mã nhẹ ở `160x90`, đo khác biệt khung hình cục bộ và **chỉ upload JPEG khi có chuyển động** (kèm heartbeat mỗi `120s` để báo camera Online).
   - Hỗ trợ chạy Docker profile tùy chọn: `docker compose --profile bridge up -d rtsp-bridge`.

---

## 4. Kết nối qua HTTP Push (`POST /api/ingest/{camera_id}`)

Endpoint HTTP chấp nhận linh hoạt cả `multipart/form-data` (tên field `file`, `image`, `snapshot`, `pic` hoặc field file bất kỳ) lẫn raw binary `image/jpeg` / `image/png` / `image/webp` / `image/bmp`, hỗ trợ header `X-Camera-Token` hoặc `Authorization: Bearer <token>`:

```bash
# Dạng multipart (curl / Python / Script)
curl -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" \
  -H "X-Camera-Token: <INGEST_TOKEN>" \
  -F "file=@snapshot.jpg"

# Dạng raw binary (ESP32-CAM)
curl -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" \
  -H "Authorization: Bearer <INGEST_TOKEN>" \
  -H "Content-Type: image/jpeg" \
  --data-binary @snapshot.jpg
```

---

## 5. Xử lý sự cố thường gặp (Troubleshooting)

| Triệu chứng | Nguyên nhân phổ biến | Cách xử lý |
|---|---|---|
| Camera báo *Login failed* dù gõ đúng user | Firmware camera cắt ký tự đặc biệt hoặc sai user | Bấm **"Tạo mật khẩu FTP an toàn"** (chỉ chữ + số) trong tab Kết nối |
| Camera kết nối port 2121 rồi *Timeout* | `FTP_PUBLIC_HOST` đang là `localhost` hoặc chưa mở `30000-30010` | Đặt IP LAN/VPS vào `FTP_PUBLIC_HOST` trong `.env` + bật Passive Mode |
| Log hiện cảnh báo *SSH/SFTP handshake* | Camera bật nhầm chế độ **SFTP** thay vì FTP/FTPS | Đổi giao thức trên camera sang **FTP** (hoặc **FTPS Explicit**) |
| Nhiều camera cùng NAT bị khóa IP cùng lúc | (Đã xử lý ở bản mới) | Lockout FTP giờ tách biệt theo cặp `(IP, username)` |
| Ảnh gửi từ điện thoại bị xoay ngang 90° | Ảnh chứa EXIF Orientation | Hệ thống tự động xoay thẳng bằng `ImageOps.exif_transpose` trước khi nhận diện |

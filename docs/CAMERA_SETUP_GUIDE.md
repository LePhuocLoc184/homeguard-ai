# Hướng dẫn kết nối Đa Camera vào HomeGuard AI (10 Hãng Phổ Biến)

Tài liệu đồng bộ với **Wizard Kết nối 4 bước** trên giao diện Web (mục **Camera & ROI → tab `Kết nối`**). Hướng dẫn cấu hình camera gia đình/cửa hàng đẩy ảnh về **HomeGuard AI** theo kiến trúc **Event-Driven (nhẹ CPU/RAM)**, không kéo luồng RTSP 24/7 lên Cloud. Xem tổng quan hệ thống & cách cài đặt Docker tại [README.md](../README.md).

---

## 1. Quy trình 5 bước chung cho mọi Camera

1. **Đặt IP tĩnh (DHCP Reservation)** cho camera trên Router Wi-Fi để không bị nhảy IP sau khi mất điện.
2. **Xác định số kênh (`ch`):** Camera đơn là `1`. Với đầu ghi NVR nhiều kênh, đổi `ch = 1, 2, 3...` (riêng **Hikvision NVR** giao diện ghi `D1, D2` nhưng RTSP dùng `101, 201`).
3. **Chọn phương thức nhẹ nhất:**
   - Có **FTP/FTPS** (Dahua, Hikvision, KBVision, Reolink, một số VIGI): bật FTP đẩy ảnh khi có chuyển động (tiết kiệm CPU nhất).
   - Không có FTP (Tapo, Imou, Ezviz, Yoosee): dùng **RTSP Bridge** (`simulator/rtsp_bridge.py`) chạy trên máy LAN.
   - Vi điều khiển / DIY (**ESP32-CAM**): dùng **HTTP Push** (`POST /api/ingest/{camera_id}`).
4. **Chọn codec H.264 & Sub-stream:** Chỉnh luồng phụ (Sub-stream) sang **H.264** để tương thích tốt nhất với VLC, Safari iOS và RTSP Bridge.
5. **Test trước khi lưu:** Dùng VLC / ONVIF Device Manager kiểm tra RTSP (hoặc nút *Test FTP*) trước khi vẽ vùng cấm **Zone Studio / Privacy Mask**.

---

## 2. Bảng chuẩn 10 Hãng Camera + 2 Lựa chọn phụ

> **Mẹo URL-Encoding:** Nếu mật khẩu có ký tự đặc biệt (`@ : # % / ? &`), phải mã hóa sang dạng `%40`, `%23`, `%3A`... Wizard trên Web tự động mã hóa giúp bạn 100% trên trình duyệt.

| Hãng / Thiết bị | Khuyên dùng | Main-stream & Sub-stream | Lưu ý đặc thù (Quan trọng) |
|---|---|---|---|
| **1. Dahua** (WizSense/IPC/NVR) | FTP/FTPS hoặc RTSP | Main: `/cam/realmonitor?channel={ch}&subtype=0`<br>Sub: `/cam/realmonitor?channel={ch}&subtype=1` | Sub có thể là `subtype=2`; một số dòng cần thêm `&unicast=true&proto=Onvif` |
| **2. Hikvision** (AcuSense/HiLook/NVR) | FTP/FTPS hoặc RTSP | Main: `/Streaming/Channels/{ch}01`<br>Sub: `/Streaming/Channels/{ch}02` | UI NVR hiện `D1, D2...` nhưng RTSP quy đổi thành `101, 201...` |
| **3. KBVision** | FTP/FTPS hoặc RTSP | Main: `/cam/realmonitor?channel={ch}&subtype=0`<br>Sub: `/cam/realmonitor?channel={ch}&subtype=1` | Tương tự Dahua; kiểm tra trực tiếp bằng VLC nếu thuộc lô OEM khác |
| **4. Reolink** | FTP/FTPS hoặc RTSP | Mới: `/Preview_0{ch}_main` & `_sub`<br>Cũ: `/h264Preview_0{ch}_main` & `_sub` | `admin` mặc định mật khẩu trống (đặt trong app trước); FTP chọn **Pictures only**; không phải dòng pin/4G nào cũng có RTSP/ONVIF |
| **5. TP-Link Tapo** | RTSP Bridge | Main: `/stream1`<br>Sub: `/stream2` | **Bắt buộc** dùng **Camera Account** (*Advanced Settings → Camera Account*), **không** dùng tài khoản cloud TP-Link |
| **6. Imou** | RTSP Bridge | Main: `/cam/realmonitor?channel={ch}&subtype=0`<br>Sub: `/cam/realmonitor?channel={ch}&subtype=1` | Tài khoản `admin` + **Safety Code** (6–8 ký tự in hoa dưới đáy máy, trừ khi đã đổi) |
| **7. Ezviz** | RTSP Bridge | 1) `/h264/ch{ch}/main/av_stream` & `sub`<br>2) `/Streaming/Channels/{ch}01` & `{ch}02`<br>3) `/h264_stream` hoặc `/ch01/0`<br>4) `/cam/realmonitor?channel={ch}&subtype=0` (C6N) | Phải bật **Local RTSP** trong app Ezviz trước; mật khẩu là `admin` + **Verification Code** (6 chữ cái in hoa trên tem đáy) |
| **8. Yoosee** | RTSP Bridge | Main: `/onvif1`, Sub: `/onvif2` (cổng `554` hoặc `5554`)<br>CGI cũ: `http://{ip}/videostream.cgi?loginuse=admin&loginpas={pass}` | Độ ổn định thay đổi tùy lô firmware; thử cổng `5554` nếu `554` bị từ chối |
| **9. TP-Link VIGI** | RTSP / FTP | Main: `/stream1`<br>Sub: `/stream2` | Dùng tài khoản tạo lúc kích hoạt camera trên VIGI Security Manager |
| **10. ESP32-CAM** | HTTP Push | Không khuyến nghị RTSP | Đẩy raw `image/jpeg` hoặc multipart tới `POST /api/ingest/{camera_id}` kèm `X-Camera-Token` |
| **Khác / ONVIF** | ONVIF / RTSP | Thử `/stream1`, `/stream2` | Mở **ONVIF Device Manager (ODM)** → *Live Video* để lấy URL chính xác |
| **Webcam PC / Phone** | Simulator | Tab **Test Simulator** hoặc `simulator/send_test.py` | Điện thoại mở qua trình duyệt cần HTTPS mới cấp quyền webcam |

---

## 3. Lưu ý Bảo mật & Test bằng VLC / ODM

- **KHÔNG mở cổng RTSP `554` ra Internet công khai** và **KHÔNG dùng FTP cleartext qua Internet**. Khi kết nối camera từ xa về Cloud VPS, luôn dùng **Tailscale / WireGuard VPN** hoặc bật **FTPS Explicit TLS** (`FTP_TLS_CERT` + `FTP_TLS_KEY`), không dùng nhầm `SFTP` cổng `22`.
- **Test RTSP cục bộ trước bằng VLC / ONVIF Device Manager:**
  1. Dò đúng IP LAN của camera và đặt IP tĩnh trên Router.
  2. Nếu chưa chắc đường dẫn, dùng **ONVIF Device Manager** kiểm tra *Live Video* URL.
  3. Mở **VLC → Media → Open Network Stream**, dán **RTSP Sub-stream** để xác nhận lên hình mượt trước khi chạy `rtsp_bridge.py`.

---

## 4. Kết nối RTSP Bridge & HTTP Push (`ESP32-CAM`)

### RTSP Bridge (`simulator/rtsp_bridge.py`)
```powershell
copy simulator\rtsp_cameras.example.json simulator\rtsp_cameras.json
$env:CAM_SAN_VUON_RTSP_URL = "rtsp://admin:<MAT_KHAU_URL_ENCODED>@192.168.1.88:554/stream2"
$env:CAM_SAN_VUON_TOKEN = "<INGEST_TOKEN_TRONG_WEB>"
python simulator/rtsp_bridge.py --config simulator/rtsp_cameras.json
```

### HTTP Push (`POST /api/ingest/{camera_id}`) & Công cụ trong Wizard
Trong **Bước 2–3** của `CameraSetupWizard.jsx`:
- **Bộ chọn nhanh địa chỉ server:** chọn nhanh giữa `IP LAN`, `localhost` hoặc `Tailscale` (`*.ts.net`); tự động hiển thị cảnh báo nếu backend đang cấu hình `FTP_PUBLIC_HOST=localhost:2121` (`ftp_public_host_is_local=true`).
- **Tách riêng lệnh PowerShell trên Windows:** ngoài mẫu `curl` Linux/macOS và JSON ESP32-CAM, Wizard xuất sẵn tab **`curl.exe` (Windows PowerShell)** để tránh lỗi alias `Invoke-WebRequest` của `curl` trên Windows.
- **Badge SSE & độ tươi ảnh thật:** luồng SSE (`GET /api/stream/events`) hiển thị trạng thái kết nối real-time theo dấu thời gian thật — tự gắn nhãn quá hạn nếu ảnh cũ `> 15 phút` hoặc camera đang `OFFLINE`, và ghi rõ nguồn nhận gần nhất (`WEBCAM` / `RTSP` / `FTP` / `HTTP`).

```bash
# Multipart (Script / NVR / Linux-macOS)
curl -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" \
  -H "X-Camera-Token: <INGEST_TOKEN>" \
  -F "file=@snapshot.jpg"

# Raw JPEG (ESP32-CAM)
curl -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" \
  -H "Authorization: Bearer <INGEST_TOKEN>" \
  -H "Content-Type: image/jpeg" \
  --data-binary @snapshot.jpg
```

```powershell
# Windows PowerShell (dung curl.exe)
curl.exe -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" -H "X-Camera-Token: <INGEST_TOKEN>" -F "file=@snapshot.jpg"
```

---

## 5. Bảng xử lý sự cố tiếng Việt

| Lỗi gặp phải | Nguyên nhân phổ biến | Cách khắc phục |
|---|---|---|
| `401` / `403` / Sai mật khẩu | Sai Safety Code (Imou), Verification Code (Ezviz), Camera Account (Tapo), hoặc bị khóa tạm 5p theo `(IP, username)` | Kiểm tra tem đáy camera; với FTP, bấm **"Tạo mật khẩu FTP an toàn"** chỉ gồm chữ + số `[A-Za-z0-9]` |
| Timeout PASV / Không nhận file | `FTP_PUBLIC_HOST` đang là `localhost` hoặc tường lửa chặn dải `30000-30010` | Đặt IP LAN/VPN vào `FTP_PUBLIC_HOST` trong `.env`, bật **Passive Mode** và mở TCP `2121` + `30000-30010` |
| `SFTP` / SSH handshake | Camera chọn nhầm giao thức **SFTP** (cổng `22`) | Đổi giao thức trên camera về **FTP** hoặc **FTPS Explicit** (cổng `2121`) |
| `truncated JPEG` / Ảnh hỏng | Wi-Fi yếu làm rớt gói tin khi đang upload | Chuyển sang Sub-stream nhẹ hơn hoặc kiểm tra kết nối mạng camera |
| Ezviz không mở được RTSP | Chưa bật **Local RTSP** trong app Ezviz | App Ezviz → *Cài đặt thiết bị → Cài đặt LAN → bật Local RTSP* |
| Nhận file `.txt` test FTP | Camera vừa bấm nút *Test FTP* | Kết nối mạng đã thông! Bật gửi Snapshot khi phát hiện chuyển động là xong |

---

## 6. Mẫu Biển Cảnh Báo Camera An Ninh (Dán cửa shop / gia đình)

> Trên Web Dashboard, bạn có thể bấm **`In / tải mẫu biển cảnh báo camera AI`** ở **Bước 4** của Wizard để điền tên cửa hàng/SĐT và in trực tiếp ra khổ A4/A5:
>
> **THÔNG BÁO AN NINH — KHU VỰC CÓ CAMERA GIÁM SÁT 24/7**  
> Nhằm đảm bảo an ninh tài sản và an toàn cho mọi người, khu vực này được trang bị hệ thống camera AI (HomeGuard AI). Hình ảnh chỉ phục vụ mục đích an ninh nội bộ. *(Đơn vị quản lý: … • Liên hệ: …)*

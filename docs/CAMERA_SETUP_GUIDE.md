# Hướng dẫn kết nối Đa Camera vào HomeGuard AI (4 Cách Kết Nối & 10 Hãng Phổ Biến)

Tài liệu đồng bộ **100%** với dữ liệu trong **Wizard Kết nối 4 bước** (`frontend/src/data/cameraBrands.js`, `cameraConnectionDocs.js`) và Sổ tay **Tài liệu kết nối 5 tab** ngay trên giao diện Web (mục **Camera & ROI → tab `Kết nối`**). Kiến trúc của HomeGuard AI luôn chạy **Event-Driven (nhẹ CPU/RAM)** — không kéo luồng RTSP 24/7 lên Cloud VPS. Xem tổng quan hệ thống & cách cài đặt Docker tại [README.md](../README.md).

---

## 1. Hiểu rõ 4 cách kết nối & Luồng dữ liệu

### 1.1. FTP / FTPS (`Nhẹ nhất` — Camera tự đẩy ảnh)
- **Phù hợp nhất:** Camera IP / đầu ghi NVR có mục FTP sẵn (Dahua, Hikvision, KBVision, Reolink, một số TP-Link VIGI).
- **Luồng dữ liệu:**
  1. Camera tự phát hiện chuyển động bằng chip nội bộ.
  2. Camera chụp 1 ảnh JPEG gọn nhẹ (không đẩy video dài).
  3. Camera đẩy ảnh qua cổng `2121` (FTP/FTPS Passive ports `30000–30010`) vào HomeGuard.
  4. HomeGuard chạy AI nhận diện và đẩy thông báo qua SSE / Web Push về Web & iPhone.
- **Ưu điểm:** Nhẹ CPU/RAM nhất cho cả server lẫn mạng; không cần máy trung gian bật 24/7; không phụ thuộc cloud của hãng.
- **Yêu cầu & Lỗi hay gặp:** Camera phải có mục FTP; mở TCP `2121` + `30000–30010`; đặt `FTP_PUBLIC_HOST` trong `.env` sang IP LAN/VPN thật (không để `localhost` nếu khác máy). **Tránh chọn nhầm SFTP (cổng 22)**.
- **Bảo mật:** Chỉ dùng FTP thường trong LAN/VPN (Tailscale/WireGuard); nếu đẩy qua Internet công khai bắt buộc bật **FTPS Explicit (cổng 2121)** và tạo mật khẩu an toàn trên Wizard.

### 1.2. RTSP Bridge (`Camera Wi-Fi` — Cầu nối `simulator/rtsp_bridge.py`)
- **Phù hợp nhất:** Camera Wi-Fi gia đình không có FTP (TP-Link Tapo, Imou, Ezviz, Yoosee, camera ONVIF phổ thông).
- **Luồng dữ liệu:**
  1. Camera phát luồng **RTSP Sub-stream** (ưu tiên codec **H.264**) ngay trong mạng LAN.
  2. Script `rtsp_bridge.py` (chạy trên PC/Mini PC/Raspberry Pi cùng LAN) đọc khung hình nhẹ và kiểm tra chuyển động pixel.
  3. Khi thấy có chuyển động, Bridge cắt ảnh JPEG gửi qua HTTP/HTTPS vào `POST /api/ingest/{camera_id}` kèm `X-Camera-Token`.
  4. HomeGuard phân tích AI và thông báo về iPhone/Web.
- **Ưu điểm:** Kết nối được hầu hết camera Wi-Fi phổ thông; tiết kiệm > 90% băng thông so với đẩy video 24/7 lên Cloud; tự nối lại khi rớt Wi-Fi.
- **Yêu cầu & Lỗi hay gặp:** Cần 1 thiết bị LAN chạy liên tục (`rtsp_bridge.py` hoặc profile `bridge` trong Docker); nhập đúng mật khẩu thiết bị (**Tapo** dùng *Camera Account*, **Ezviz** bật *Local RTSP* + *Verification Code*, **Imou** dùng *Safety Code*); mã hóa URL các ký tự đặc biệt (`@`, `#`, `:`).
- **Bảo mật:** **TUYỆT ĐỐI KHÔNG mở cổng RTSP `554`** ra Internet. Đọc RTSP cục bộ trong LAN rồi mới gửi ảnh HTTPS + `X-Camera-Token` ra server.

### 1.3. HTTP Push (`DIY / Script` — Đẩy ảnh trực tiếp qua API)
- **Phù hợp nhất:** Mạch **ESP32-CAM**, Home Assistant, script Python/Bash tự động hóa, hoặc test bằng `curl.exe`.
- **Luồng dữ liệu:**
  1. Thiết bị/script chụp ảnh JPEG khi cảm biến kích hoạt hoặc theo chu kỳ.
  2. Gửi `HTTP POST` tới `/api/ingest/{camera_id}` kèm header `X-Camera-Token` (hoặc `Authorization: Bearer`).
  3. Server kiểm tra magic bytes, EXIF và giới hạn kích thước.
  4. HomeGuard chạy AI và đẩy cảnh báo tức thì.
- **Ưu điểm:** Hỗ trợ cả `multipart/form-data` lẫn raw `Content-Type: image/jpeg`, cực gọn cho thiết bị IoT.
- **Lỗi hay gặp:** Dùng nhầm `curl` trong Windows PowerShell (cần gọi `curl.exe`); quên mở Sudo lấy token thật thay cho `<INGEST_TOKEN>`.

### 1.4. Webcam PC / Điện thoại (`Thử nhanh` — Giả lập trước khi mua camera)
- **Phù hợp nhất:** Kiểm thử toàn bộ hệ thống AI, vẽ vùng cấm ROI hoặc chụp mẫu khuôn mặt ngay trên laptop/điện thoại.
- **Luồng dữ liệu:**
  1. Mở **Test Simulator** trên trình duyệt hoặc chạy CLI `simulator/send_test.py`.
  2. Lọc chuyển động (Motion Gate) hoặc bấm chụp ảnh mẫu.
  3. Đẩy ảnh lên HomeGuard qua HTTP Push (hoặc FTP trong CLI).
  4. Xem kết quả AI & thông báo ngay lập tức.
- **Lỗi hay gặp:** Trình duyệt trên điện thoại chặn webcam nếu chưa bật **HTTPS** (dùng Tailscale HTTPS hoặc `http://localhost`); app Zoom/Teams đang chiếm camera; truyền nhầm cờ `--server` cho `send_test.py` (đúng phải là **`--url`**).

---

## 2. Bảng so sánh & Chọn nhanh: *"Tôi nên chọn cách nào?"*

### 2.1. Chọn nhanh theo câu hỏi
1. **Camera / NVR có mục cài đặt FTP trong Web/App?** → Chọn **`FTP / FTPS`** (Dahua, Hikvision, KBVision, Reolink, một số VIGI).
2. **Là camera Wi-Fi phổ thông không có FTP?** → Chọn **`RTSP Bridge`** (Tapo, Imou, Ezviz, Yoosee).
3. **Là ESP32-CAM hoặc script tự viết?** → Chọn **`HTTP Push`**.
4. **Chưa mua camera rời, muốn thử AI trước?** → Chọn **`Webcam PC`** (`Test Simulator` trên web hoặc `send_test.py`).

### 2.2. Bảng so sánh 4 phương thức

| Phương thức | Độ khó | Tải CPU / RAM | Máy trung gian | Hỗ trợ thiết bị | Bảo mật |
|---|---|---|---|---|---|
| **FTP / FTPS** | Dễ – Trung bình | Rất thấp (chỉ chạy khi có ảnh) | Không cần | Cam IP / NVR có FTP | LAN an toàn; WAN cần VPN hoặc FTPS |
| **RTSP Bridge** | Trung bình | Thấp – Vừa trên máy LAN | Cần PC / Mini PC / Pi trong LAN | Hầu hết cam Wi-Fi (Tapo, Imou, Ezviz, Yoosee) | Rất an toàn (`554` giữ kín LAN, đẩy HTTPS + Token) |
| **HTTP Push** | Dễ (IoT / Script) | Rất thấp | Không cần | ESP32-CAM, Home Assistant, Script | Cao với HTTPS + `X-Camera-Token` |
| **Webcam PC** | Cực dễ (1 phút) | Rất thấp (khi mở phiên) | Laptop / Điện thoại sẵn có | Webcam, camera điện thoại, thư mục ảnh | An toàn theo phiên thử của bạn |

---

## 3. Quy trình 5 bước chuẩn & Danh mục 10 Hãng Camera (+2 lựa chọn phụ)

### Quy trình 5 bước chung
1. **Đặt IP tĩnh (DHCP Reservation)** cho camera trên Router Wi-Fi để không bị nhảy IP sau khi mất điện.
2. **Xác định số kênh (`ch`):** Camera đơn là `1`. Đầu ghi NVR nhiều kênh dùng `1, 2, 3...` (riêng **Hikvision NVR** UI hiện `D1, D2` nhưng RTSP dùng `101, 201`).
3. **Chọn phương thức nhẹ nhất:** Có FTP thì dùng **FTP/FTPS**; không có FTP thì dùng **RTSP Bridge**.
4. **Chỉnh Sub-stream sang codec H.264 & Tắt `Smart Tracking` khi vẽ vùng cấm ROI:** Codec H.264 giúp VLC, Safari iOS và `rtsp_bridge.py` ổn định nhất; với camera quay quét PTZ (như **Imou Ranger 2 Pro**, **TP-Link Tapo Pan/Tilt**, **Ezviz C6N**), hãy **tắt `Smart Tracking` / Tự động xoay theo chuyển động** trong app hãng nếu bạn vẽ vùng cấm ROI hoặc đặt góc chuẩn Tamper để khung hình không bị xoay lệch.
5. **Test trước khi lưu:** Kiểm tra bằng VLC / ONVIF Device Manager (hoặc nút *Test FTP*) rồi mới vào Zone Studio.

> **Mẹo URL-Encoding:** Ký tự đặc biệt (`@ : # % / ? &`) trong mật khẩu phải mã hóa thành `%40`, `%23`, `%3A`... Wizard Bước 2 tự chuyển đổi trên trình duyệt và không lưu mật khẩu RTSP lên backend hay `localStorage`.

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

## 4. Từ điển thuật ngữ nhanh (Tiếng Việt dễ hiểu)

| Thuật ngữ | Nghĩa đời thường | Vì sao quan trọng |
|---|---|---|
| **RTSP** | Luồng truyền video trực tiếp của camera qua cổng `554`/`5554` | Camera Wi-Fi dùng link RTSP để `rtsp_bridge.py` cắt ảnh chuyển động |
| **FTP / FTPS** | Giao thức tự đẩy file ảnh từ camera lên server cổng `2121` (`FTPS` có mã hóa TLS) | Nhẹ nhất vì camera chỉ gửi 1 ảnh JPEG khi thấy chuyển động |
| **SFTP (khác FTP!)** | Giao thức truyền file trên SSH (cổng `22`) | Chọn nhầm `SFTP` sẽ lỗi bắt tay SSH; luôn chọn **FTP** hoặc **FTPS Explicit** |
| **Passive Ports (`30000–30010`)** | Cổng dữ liệu phụ sau khi đăng nhập FTP cổng `2121` | Thiếu mở dải cổng này hoặc sai `FTP_PUBLIC_HOST` gây lỗi *Timeout PASV* |
| **Main-stream vs Sub-stream** | Luồng chính siêu nét vs luồng phụ gọn nhẹ (`subtype=1`, `102`, `/stream2`) | Dùng **Sub-stream** cho `rtsp_bridge.py` để tiết kiệm 3–4x CPU/RAM |
| **ONVIF / ODM** | Chuẩn chung nhiều hãng & app **ONVIF Device Manager** trên Windows | Dùng để dò nhanh link RTSP thật khi gặp camera OEM/hãng lạ |
| **HTTP Push & `X-Camera-Token`** | Gửi ảnh JPEG qua `POST /api/ingest/{camera_id}` kèm khóa token bí mật | Dành cho ESP32-CAM, script hoặc `curl.exe` có bảo vệ từng camera |
| **IP LAN vs `localhost` vs Tailscale** | Địa chỉ Wi-Fi nhà vs chỉ máy hiện tại vs đường hầm HTTPS riêng tư (`*.ts.net`) | Camera khác máy không gọi được `localhost`; iPhone PWA cần HTTPS để bật Push & Webcam |
| **Codec H.264** | Chuẩn nén video phổ biến nhất (thay cho H.265) | Tránh đen hình trên VLC, Safari iOS và `rtsp_bridge.py` |
| **Verification / Safety Code / Camera Account** | Mật khẩu riêng của thiết bị (tem đáy Ezviz/Imou hoặc tạo trong app Tapo) | Tránh nhập nhầm mật khẩu tài khoản Cloud app điện thoại |
| **URL-encoding (`@`, `:`, `#`, `%`)** | Đổi ký tự đặc biệt thành `%40`, `%3A`, `%23`... | Giữ nguyên cấu trúc `rtsp://user:pass@ip` không bị gãy URL |

---

## 5. Bảo mật, Kiểm thử & Lệnh CLI thực tế (Khớp 100% mã nguồn)

### RTSP Bridge (`simulator/rtsp_bridge.py`)
Cờ CLI hỗ trợ: `--config` (mặc định `simulator/rtsp_cameras.json`), `--server`, `--rtsp-url`, `--camera-id`, `--token-env`. Mặc định dùng `OPENCV_FFMPEG_CAPTURE_OPTIONS="rtsp_transport;tcp|stimeout;10000000"` (`CAP_PROP_BUFFERSIZE=1`) và nhịp đẩy chuyển động liên tục `cooldown_seconds=4.0` (sàn tối thiểu `3.0s`) để kịp bắt té ngã / người lạ mới mà không làm nghẽn mạng LAN hay `ai_queue`.

```powershell
# Chạy nhiều camera qua file cấu hình (dùng biến môi trường, không lưu pass vào file)
copy simulator\rtsp_cameras.example.json simulator\rtsp_cameras.json
$env:CAM_CONG_TRUOC_RTSP_URL = "rtsp://admin:<MAT_KHAU_URL_ENCODED>@192.168.1.100:554/stream2"
$env:CAM_CONG_TRUOC_TOKEN = "<INGEST_TOKEN_TRONG_WEB>"
python simulator/rtsp_bridge.py --config simulator/rtsp_cameras.json

# Hoặc chạy nhanh 1 camera trực tiếp
python simulator/rtsp_bridge.py --camera-id cam_cong_truoc --server "http://localhost:8000" --rtsp-url $env:CAM_CONG_TRUOC_RTSP_URL --token-env CAM_CONG_TRUOC_TOKEN
```

### HTTP Push (`POST /api/ingest/{camera_id}`) & Wizard Step 2–3
- Trong Bước 2 của `CameraSetupWizard.jsx`, bạn có thể chọn nhanh địa chỉ server (**`IP LAN` / `localhost` / `Tailscale`**), xem cảnh báo tự động nếu `FTP_PUBLIC_HOST=localhost:2121`, và sao chép sẵn tab **`curl.exe` (Windows PowerShell)**.
- Trong Bước 3, badge SSE (`GET /api/stream/events`) kiểm tra độ tươi theo dấu thời gian thật: báo vàng nếu ảnh cũ `> 15 phút`, báo đỏ nếu camera `OFFLINE`, và ghi rõ nguồn nhận gần nhất (`WEBCAM` / `RTSP` / `FTP` / `HTTP`).

```bash
# Linux / macOS / Bash (Multipart & Raw JPEG)
curl -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" -H "X-Camera-Token: <INGEST_TOKEN>" -F "file=@snapshot.jpg"
curl -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" -H "Authorization: Bearer <INGEST_TOKEN>" -H "Content-Type: image/jpeg" --data-binary @snapshot.jpg
```

```powershell
# Windows PowerShell (dùng curl.exe tránh lỗi alias Invoke-WebRequest)
curl.exe -X POST "http://localhost:8000/api/ingest/<CAMERA_ID>" -H "X-Camera-Token: <INGEST_TOKEN>" -F "file=@snapshot.jpg"
```

### Webcam Simulator (`simulator/send_test.py`)
Cờ CLI hỗ trợ: `--mode` (`http`|`ftp`), `--source` (`file`|`folder`|`webcam`), `--path`, `--index` (hoặc `--webcam-index`), `--camera-id`, `--token`, **`--url`** (mặc định `http://localhost:8000`), `--interval`, `--motion`, `--motion-threshold`, `--cooldown`, `--heartbeat`, `--preview`, `--limit`.

```powershell
python simulator/send_test.py --source webcam --index 0 --camera-id cam_cong_truoc --url "http://localhost:8000" --motion --preview
```

---

## 6. Bảng xử lý sự cố tiếng Việt & Mẫu Biển Cảnh Báo

| Lỗi gặp phải | Nguyên nhân phổ biến | Cách khắc phục |
|---|---|---|
| `401` / `403` / Sai mật khẩu | Sai Safety Code (Imou), Verification Code (Ezviz), Camera Account (Tapo), hoặc bị khóa tạm 5 phút do sai quá 5 lần | Kiểm tra tem đáy camera / Camera Account; với FTP bấm **"Tạo mật khẩu FTP an toàn"** chỉ gồm chữ + số `[A-Za-z0-9]` |
| Timeout PASV / Không nhận file | `FTP_PUBLIC_HOST` còn để `localhost` hoặc tường lửa chặn dải `30000–30010` | Đặt IP LAN/VPN vào `FTP_PUBLIC_HOST` trong `.env`, bật **Passive Mode** và mở TCP `2121` + `30000–30010` |
| `SFTP` / SSH handshake | Camera chọn nhầm giao thức **SFTP** (cổng `22`) | Đổi giao thức trên camera về **FTP** hoặc **FTPS Explicit** (cổng `2121`) |
| `truncated JPEG` / Ảnh hỏng | Wi-Fi yếu làm rớt gói tin khi đang upload | Chuyển sang Sub-stream nhẹ hơn hoặc kiểm tra kết nối mạng camera |
| Ezviz không mở được RTSP | Chưa bật **Local RTSP** trong app Ezviz | App Ezviz → *Cài đặt thiết bị → Cài đặt LAN → bật Local RTSP* |
| Webcam bị chặn trên điện thoại | Mở qua HTTP thường thay vì HTTPS hoặc app khác đang giữ camera | Truy cập qua Tailscale HTTPS (`https://<ten-may>.ts.net`) và đóng Zoom/Teams |
| Nhận file `.txt` test FTP | Camera vừa bấm nút *Test FTP* | Kết nối mạng đã thông! Bật gửi ảnh chuyển động (Snapshot JPEG) là xong |

> **Mẫu Biển Cảnh Báo (In khổ A4/A5 ngay ở Bước 4 Wizard):**  
> **THÔNG BÁO AN NINH — KHU VỰC CÓ CAMERA GIÁM SÁT 24/7**  
> Nhằm đảm bảo an ninh tài sản và an toàn cho mọi người, khu vực này được trang bị hệ thống camera AI (HomeGuard AI). Hình ảnh chỉ phục vụ mục đích an ninh nội bộ. *(Đơn vị quản lý: … • Liên hệ: …)*

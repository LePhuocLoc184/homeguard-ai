# HomeGuard AI — Third-Party Notices & License Inventory

> **Ngày kiểm kê:** `2026-12-31` (đối chiếu trên `main`: giữ nguyên `18` gói Python trong `backend/requirements.txt` runtime Docker, không cài PyTorch/Ultralytics vào runtime; gói training tách hoàn toàn sang `ml_training/requirements-train.txt`; giữ `postcss ^8.4.49`, `tailwindcss ^3.4.17`). | **Phạm vi:** `backend/requirements.txt`, `backend/requirements-export.txt`, `ml_training/requirements-train.txt`, `frontend/package.json`, `simulator/requirements.txt`, và các mô hình AI tham chiếu trong mã nguồn.
> Các mục cần đối chiếu tệp `LICENSE`/`METADATA` trong gói cài đặt thực tế được gắn nhãn **`[CẦN XÁC MINH LICENSE GỐC]`**.

---

## 1. AI Models & Thuật toán Thị giác (Quan trọng nhất)

| Thành phần | Tệp / Nguồn | Trạng thái trong Repo | Giấy phép | Lưu ý pháp lý & Thương mại hóa |
|---|---|---|---|---|
| **Ultralytics YOLO11** (`yolo11n`, `yolo11s`, `yolo11n-pose`) | `backend/models/yolo11n.onnx` (+ tùy chọn `yolo11s.onnx`, `yolo11n-pose.onnx`), export qua `backend/scripts/download_yolo_model.py` | **Đang dùng** (`yolo11n.onnx`); `yolo11n-pose.onnx` tùy chọn | **`AGPL-3.0`** *(hoặc Ultralytics Commercial License)* | **Quan trọng:** Ngay cả khi container runtime **không cài `ultralytics`/`torch`** và chỉ chạy `onnxruntime`, trọng số `.onnx` export từ Ultralytics YOLO11 vẫn chịu ràng buộc `AGPL-3.0`. Phù hợp dùng cá nhân/gia đình hoặc dự án mở nguồn AGPL-3.0; **không** dùng đóng gói SaaS/thương mại đóng nguồn nếu không mua license thương mại hoặc thay model. |
| **OpenCV YuNet** | `face_detection_yunet_2023mar.onnx` (`opencv/opencv_zoo`) | **Đang dùng** | **`MIT`** `[CẦN XÁC MINH LICENSE GỐC]` | Cần giữ thông báo bản quyền từ `opencv/opencv_zoo/models/face_detection_yunet`; xác minh thêm nguồn dữ liệu/trọng số gốc trước khi phân phối lại nhị phân. |
| **OpenCV SFace** | `face_recognition_sface_2021dec.onnx` (`opencv/opencv_zoo`) | **Đang dùng** | **`Apache-2.0`** `[CẦN XÁC MINH LICENSE GỐC]` | Giữ tệp `LICENSE` / `NOTICE` từ `opencv/opencv_zoo/models/face_recognition_sface`; một số phiên bản trong `opencv_zoo` có ghi chú mục đích nghiên cứu/phi thương mại ở phần model card — cần kiểm tra lại nếu thương mại hóa. |
| **Multi-Frame IoU Tracker** | `backend/app/services/cache_service.py` (tự viết thuần Python/NumPy) | **Đang dùng** | Nội bộ dự án | **Không** sử dụng thuật toán `SORT` (`GPL-3.0`) hay `ByteTrack`, nên không phát sinh ràng buộc copyleft từ tracker. |
| **Anti-Spoof (`MiniFASNet-V2`)** | Tham chiếu đối chiếu thiết kế | **`[CHƯA CÓ]`** | — | Hiện repo **không** chứa `MiniFASNet-V2`; chống giả mạo mặt đang dùng heuristic 2D FFT/Moiré thuần NumPy/OpenCV trong `face_recognizer.py`. |
| **ALPR (`requirements-alpr.txt` / `plate_reader.py`)** | Tham chiếu đối chiếu thiết kế | **`[CHƯA CÓ]`** | — | Hiện repo **không** có `backend/requirements-alpr.txt` hay `plate_reader.py`; gợi ý biển số chỉ chạy tùy chọn qua Vision LLM (`VEHICLE_PLATE_HINT_ENABLED`). |

---

## 2. Backend Runtime Dependencies (`backend/requirements.txt`)

| Gói | Ràng buộc phiên bản | Giấy phép chính | Trạng thái xác minh |
|---|---|---|---|
| `fastapi` | `>=0.115.0` | `MIT` | Đã biết |
| `uvicorn[standard]` | `>=0.34.0` | `BSD-3-Clause` | `[CẦN XÁC MINH LICENSE GỐC]` (các phụ thuộc `websockets`/`uvloop`/`httptools` dùng `MIT`/`BSD`) |
| `sqlalchemy` | `>=2.0.0` | `MIT` | Đã biết |
| `psycopg[binary]` | `>=3.2.0` | `LGPL-3.0` | `[CẦN XÁC MINH LICENSE GỐC]` (kiểm tra kèm thư viện `libpq` bundle trong wheel binary) |
| `pydantic`, `pydantic-settings` | `>=2.10.0`, `>=2.7.0` | `MIT` | Đã biết |
| `python-multipart` | `>=0.0.20` | `Apache-2.0` | Đã biết |
| `python-dotenv` | `>=1.0.1` | `BSD-3-Clause` | Đã biết |
| `pyftpdlib` | `>=2.0.1` | `MIT` | Đã biết |
| `onnxruntime` | `>=1.20.0` | `MIT` | `[CẦN XÁC MINH LICENSE GỐC]` (một số provider/thành phần bên thứ ba đi kèm NOTICE riêng) |
| `opencv-python-headless` | `>=4.10.0` | `Apache-2.0` | `[CẦN XÁC MINH LICENSE GỐC]` (OpenCV 4.x `Apache-2.0`; kiểm tra gói `ffmpeg` LGPL/GPL nếu có trong wheel) |
| `pillow` | `>=11.0.0` | `HPND` (MIT-CMU) | `[CẦN XÁC MINH LICENSE GỐC]` (cùng NOTICE của `libjpeg-turbo`/`libwebp`/`zlib`) |
| `python-telegram-bot` | `>=21.9` | `LGPL-3.0` | `[CẦN XÁC MINH LICENSE GỐC]` |
| `aiofiles` | `>=24.1.0` | `Apache-2.0` | Đã biết |
| `tzdata` | `>=2024.1` | `Apache-2.0` / Public Domain (IANA TZDB) | `[CẦN XÁC MINH LICENSE GỐC]` |
| `httpx` | `>=0.27.0` | `BSD-3-Clause` | Đã biết |
| `cryptography` | `>=43.0.0` | `Apache-2.0` OR `BSD-3-Clause` | Đã biết |
| `pywebpush` | `>=2.0.0` | `MPL-2.0` | `[CẦN XÁC MINH LICENSE GỐC]` (cùng `py-vapid` `MPL-2.0` và `http-ece` `MIT`) |

---

## 3. Export & Training Dependencies (CHỈ dùng trên PC / GPU Colab — KHÔNG cài vào Docker runtime)

### 3.1. `backend/requirements-export.txt` (Export `.pt -> .onnx` trên PC)
| Gói | Ràng buộc phiên bản | Giấy phép chính | Ghi chú |
|---|---|---|---|
| `torch`, `torchvision` | *(unpinned)* | `BSD-3-Clause` | `[CẦN XÁC MINH LICENSE GỐC]` |
| `ultralytics` | `>=8.3.0` | **`AGPL-3.0`** | Chỉ dùng trên PC để export `.pt -> .onnx`; sản phẩm `.onnx` vẫn kế thừa điều khoản `AGPL-3.0` |
| `onnx` | `>=1.17.0` | `Apache-2.0` | Đã biết |
| `onnxslim` | `>=0.1.50` | `Apache-2.0` | `[CẦN XÁC MINH LICENSE GỐC]` |
| `onnxscript` | `>=0.1.0` | `MIT` | `[CẦN XÁC MINH LICENSE GỐC]` |

### 3.2. `ml_training/requirements-train.txt` (Fine-tune Active Learning trên GPU / Google Colab)
| Gói | Ràng buộc phiên bản | Giấy phép chính | Ghi chú |
|---|---|---|---|
| `ultralytics` | `>=8.3.0` | **`AGPL-3.0`** | Tách khỏi container runtime; cân nhắc chuyển `RT-DETR` / `YOLOX` (`Apache-2.0`) nếu thương mại hóa đóng nguồn |
| `onnx`, `onnxslim` | `>=1.16.0`, `>=0.1.34` | `Apache-2.0` | Xuất mô hình `.onnx` tương thích `_OrtYoloSession` |
| `pyyaml` | `>=6.0.1` | `MIT` | Đọc/ghi `data.yaml` dataset YOLO |
| `albumentations` | `>=1.4.0` | `MIT` | `[CẦN XÁC MINH LICENSE GỐC]` — tăng cường dữ liệu đêm/IR/mờ |

---

## 4. Simulator & Frontend Dependencies

### `simulator/requirements.txt`
| Gói | Phiên bản | Giấy phép | Ghi chú |
|---|---|---|---|
| `requests` | `>=2.32.0` | `Apache-2.0` | Đã biết |
| `opencv-python` | `>=4.10.0.84` | `Apache-2.0` | `[CẦN XÁC MINH LICENSE GỐC]` (có GUI/FFmpeg bindings) |

### `frontend/package.json`
| Gói | Phiên bản | Giấy phép | Ghi chú |
|---|---|---|---|
| `react`, `react-dom` | `^18.3.1` | `MIT` | Đã biết |
| `lucide-react` | `^0.468.0` | `ISC` | Đã biết |
| `vite`, `@vitejs/plugin-react` | `^6.0.5`, `^4.3.4` | `MIT` | Build-time (`devDependencies`) |
| `tailwindcss`, `postcss`, `autoprefixer` | `^3.4.17`, `^8.4.49`, `^10.4.20` | `MIT` | Build-time (`devDependencies`); giữ `postcss 8.x` |
| Font `Be Vietnam Pro` | Google Fonts / local fallback | `OFL-1.1` | `[CẦN XÁC MINH LICENSE GỐC]` |

---

## 5. Lộ trình thay thế nếu thương mại hóa đóng nguồn (Loại bỏ `AGPL-3.0`)

Nếu sau này chuyển HomeGuard AI sang sản phẩm thương mại đóng nguồn / SaaS mà không mua giấy phép thương mại từ Ultralytics:

1. **Thay thế `yolo11n.onnx` / `yolo11s.onnx` (`AGPL-3.0`):**
   - Chuyển sang **YOLOX** (`Apache-2.0`, Megvii) hoặc **PP-YOLOE / RT-DETR (PaddleDetection)** (`Apache-2.0`) hoặc **YOLOv9-MIT** / **RF-DETR** (`Apache-2.0`) — xuất sang `.onnx` và điều chỉnh phần decode tensor đầu ra trong `backend/app/ai_pipeline/detector.py` (giữ nguyên toàn bộ `onnxruntime.InferenceSession`, `ROIFilterStage`, `pipeline.py`).
2. **Thay thế `yolo11n-pose.onnx` (`AGPL-3.0`):**
   - Chuyển sang **MMPose / RTMO / MoveNet / MediaPipe Pose** (`Apache-2.0`) xuất ONNX 17 COCO keypoints để tái sử dụng nguyên vẹn hàm `analyze_pose_keypoints` trong `backend/app/ai_pipeline/pose_estimator.py`.
3. **Thay thế hoặc tách riêng gói `LGPL-3.0` (`psycopg[binary]`, `python-telegram-bot`) và `MPL-2.0` (`pywebpush`):**
   - Giữ dạng dynamic linking / file nguồn riêng kèm thông báo `THIRD_PARTY_NOTICES.md` và cung cấp quyền thay thế thư viện LGPL/MPL theo đúng điều khoản giấy phép.
4. **Kiểm định pháp lý trước khi phát hành:** Chạy `pip-licenses` trong `.venv` / container và `license-checker` trong `frontend/` để xác nhận đầy đủ mọi mục `[CẦN XÁC MINH LICENSE GỐC]`.

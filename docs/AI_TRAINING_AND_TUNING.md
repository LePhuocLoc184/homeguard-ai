# Hướng dẫn Huấn luyện, Tinh chỉnh AI & Chống Spam Phiên Hiện Diện — HomeGuard AI

Tài liệu thực chiến giúp quản trị viên tinh chỉnh hệ thống AI cục bộ (ONNX CPU + Smart Offline + Gemini Vision Adaptive) và chủ động fine-tune mô hình nhận diện từ chính ảnh camera trong nhà.

---

## 1. Kiến trúc AI 3 tầng của HomeGuard AI

1. **Tầng 1 — Computer Vision Cục bộ (`100% CPU`, `0 token`):**
   - `YOLO11n ONNX` (`onnxruntime`, không cài PyTorch trong Docker): phân ngưỡng riêng theo lớp (`person`, `vehicle`, `pet`, `package`), lọc hộp nhiễu siêu nhỏ (`YOLO_MIN_AREA_RATIO`) & mảnh rìa ảnh, kết hợp 2-Pass Zoom cho người sát ngưỡng.
   - **Frame Quality Telemetry (`<5ms`):** đo độ nét (`Laplacian variance`), độ sáng, ngược sáng để tránh báo động đỏ bừa trên khung hình quá mờ/tối.
   - **YuNet + SFace Face ID:** lọc mặt quá nhỏ (`FACE_MIN_SIZE_PX=28`) hoặc quá mờ (`FACE_MIN_LAPLACIAN_VAR=18.0`), dùng Multi-Template Top-K + Centroid + biên độ `FACE_AMBIGUITY_MARGIN=0.05`.
   - **Smart Offline Inference Engine:** tính điểm rủi ro (`0–100`), mức độ (`GREEN`/`YELLOW`/`RED`) và sinh câu mô tả tiếng Việt tự nhiên cho cả chế độ `Gia đình` lẫn `Quản trị` (chạy khi `VISION_LLM_PROVIDER=mock` hoặc làm tuyến dự phòng tự động khi mất mạng/hết quota Gemini).
2. **Tầng 2 — Active Presence Session & Smart Cooldown (`presence_service.py`):**
   - Gộp mọi chuyển động liên tục của người trong phòng thành **1 phiên hiện diện duy nhất**, chấm dứt tình trạng spam khi xem TV/sinh hoạt trong nhà.
   - Tự động **phá cooldown ngay lập tức (Safety Bypass)** khi có: **té ngã (`fall_detected`)**, **thêm người mới / người lạ xuất hiện**, **chạm vùng cấm ROI mới**, **che/lệch camera (`tamper`)**, **đổi chế độ nhà**, hoặc bật cờ **Luôn chạy AI (`force_ai`)** khi test.
3. **Tầng 3 — Gemini Vision & Quản gia AI Thích nghi (`Feedback-Driven Context`):**
   - Tự động đọc tối đa 6 bài học rút kinh nghiệm từ các lần người dùng bấm **`Báo nhầm`** và **`An toàn`** trên chính camera đó (đã lọc chống prompt injection và cô lập trong thẻ `<CAMERA_CONTEXT_DATA>`).
   - Ép **Structured JSON Output** kèm **Safety Guardrails** (không cho phép LLM hạ cảnh báo té ngã hoặc xâm nhập vùng cấm chế độ `away`/`night`/`vacation` xuống `GREEN`).

---

## 2. Bảng tinh chỉnh tham số Chống Spam (`PRESENCE_*`) & CV theo thói quen gia đình

| Biến môi trường | Mặc định | Ý nghĩa & Gợi ý tinh chỉnh |
| :--- | :---: | :--- |
| `PRESENCE_ENABLED` | `true` | Bật/tắt cơ chế gộp phiên hiện diện chống spam. |
| `PRESENCE_ABSENCE_RESET_SEC` | `180` | Sau `180s` (3 phút) khung hình trống hoàn toàn, phiên kết thúc về `IDLE`. Nhà hay ra vào liên tục có thể nâng `240–300`. |
| `PRESENCE_HOME_COOLDOWN_SEC` | `600` | Ở chế độ `home`/`guest` khi đã nhận ra người nhà hoặc cảnh `GREEN`, gộp chung trong `600s` (10 phút), không gọi lại Gemini/Push. |
| `PRESENCE_STEADY_COOLDOWN_SEC` | `240` | Ở chế độ `home` khi quay lưng chưa rõ mặt nhưng an toàn, gộp trong `240s` (4 phút). |
| `PRESENCE_INTRUDER_REALERT_SEC` | `105` | Ở chế độ `away`/`night`/`vacation`, gộp vào 1 sự kiện nhưng gửi nhắc lại Push mỗi `90–120s`. |
| `PRESENCE_LOITERING_SEC` | `60` | Sau `60s` người lạ di chuyển liên tục trong chế độ an ninh, tự nâng cờ **lảng vảng (`loitering`)**. |
| `YOLO_CONF_PERSON` | `0.45` | Ngưỡng phát hiện người. Ban đêm hồng ngoại mờ có thể hạ `0.40`. |
| `YOLO_CONF_PET` / `YOLO_CONF_VEHICLE` | `0.48` / `0.42` | Ngưỡng riêng cho thú cưng và phương tiện. |
| `YOLO_MIN_AREA_RATIO` | `0.0025` | Bỏ hộp quá nhỏ (<0.25% diện tích ảnh) tránh báo nhầm vật ở rất xa. |
| `FACE_MIN_SIZE_PX` / `FACE_MIN_LAPLACIAN_VAR` | `28` / `18.0` | Không chạy SFace trên khuôn mặt quá bé/nhòe để tránh nhận nhầm. |

> **Lưu ý khi thử nghiệm:** Bật nút **"Luôn chạy AI"** (`force_ai=True`) trong `Quản trị → Công cụ → Giả lập` sẽ **bỏ qua toàn bộ Presence Cooldown** để bạn test liên tiếp nhiều ảnh mà không bị chặn.

---

## 3. Quy trình Active Learning: Gom ảnh nhà mình → Export → Train GPU Colab → Đưa vào chạy

> **QUY TẮC QUAN TRỌNG:** Tuyệt đối **KHÔNG** cài PyTorch/Ultralytics hay chạy training bên trong container Docker HomeGuard AI. Toàn bộ code train nằm tách riêng trong thư mục `ml_training/`.

### Bước 1: Tích lũy dữ liệu thật (200–500 sự kiện)
- Trong quá trình sử dụng hằng ngày (`1–2 tuần`), mỗi khi mở `Sự kiện` hoặc `Thông báo`:
  - Bấm **`Báo nhầm`** cho những cảnh camera hay nhận sai (bóng cây, rèm cửa, ánh đèn xe, thú cưng). Hệ thống sẽ dùng chúng làm **Hard Negatives** (file nhãn `.txt` rỗng) khi train.
  - Bấm **`Đã xem`** / **`Lưu sao`** cho các sự kiện có người / xe / kiện hàng đúng thực tế.

### Bước 2: Xuất tập dữ liệu chuẩn YOLO (tự động che Privacy Mask)
Chạy lệnh xem trước (không ghi file):
```powershell
backend\.venv\Scripts\python.exe backend\scripts\export_training_dataset.py --dry-run
```
Hoặc chạy trong container nếu đang dùng PostgreSQL nội bộ Docker:
```powershell
docker compose exec -T homeguard python backend/scripts/export_training_dataset.py --dry-run
```
Khi đã đủ ảnh (>= 200 ảnh), xuất thật ra thư mục `ml_training/dataset_export`:
```powershell
docker compose exec -T homeguard python backend/scripts/export_training_dataset.py --out-dir /app/data/dataset_export
```
*Mọi ảnh xuất ra đều tự động chạy lại `apply_privacy_masks` để che đen hoàn toàn vùng riêng tư trước khi rời hệ thống.*

### Bước 3: Huấn luyện trên GPU / Google Colab
1. Nén thư mục `dataset_export` (`.zip`) tải lên Google Drive / Colab GPU (`T4` miễn phí chạy 40 epoch mất ~8–12 phút).
2. Cài đúng bộ thư viện training tách biệt:
   ```bash
   pip install -r ml_training/requirements-train.txt
   ```
3. Chạy fine-tune và tự động xuất `.onnx`:
   ```bash
   python ml_training/train_detector.py --data dataset_export/data.yaml --base-model yolo11n.pt --epochs 40 --imgsz 640 --export-onnx
   ```
4. Tải file `best.onnx` về máy chủ, sao lưu `backend/models/yolo11n.onnx` cũ rồi chép đè bản mới.

### Bước 4: Kiểm chuẩn trước khi bật Production
Chạy script đánh giá tốc độ ONNX & 15 kịch bản chuẩn:
```powershell
backend\.venv\Scripts\python.exe backend\scripts\eval_ai_pipeline.py
```
Kiểm tra:
- `ONNX p50` < `120ms` trên CPU (hoặc < `180ms` trên VPS 1 vCPU).
- **15/15 kịch bản PASS** (bao gồm 4 kịch bản chống spam & Safety Bypass).

---

## 4. Lưu ý Bản quyền Mô hình AI & Lộ trình Thương mại hóa

| Mô hình | Giấy phép | Phù hợp cho | Ghi chú triển khai |
| :--- | :--- | :--- | :--- |
| **`yolo11n.onnx`** (Ultralytics) | **AGPL-3.0** | Dùng cá nhân / Gia đình / Mã nguồn mở | Dù runtime chỉ dùng `onnxruntime` (không cài `ultralytics`), trọng số gốc vẫn chịu ràng buộc `AGPL-3.0` nếu bán SaaS đóng nguồn. |
| **`RT-DETR` / `YOLOX` / `PP-YOLOE`** | **Apache-2.0** | Thương mại hóa / SaaS đóng nguồn | Không vướng copyleft `AGPL-3.0`. Có thể xuất ra ONNX định dạng `(N, 6)` `[x1, y1, x2, y2, score, cls_id]` để `_OrtYoloSession` của HomeGuard đọc trực tiếp mà không phải viết lại pipeline! |
| **`YuNet` & `SFace`** (`opencv_zoo`) | **MIT / Apache-2.0** | Cá nhân & Thương mại | Nhẹ RAM, chạy thuần OpenCV CPU. |

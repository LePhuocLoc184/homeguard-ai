# HomeGuard AI — Kế hoạch Closed Beta (5–20 hộ/shop) & Tuân thủ Quyền riêng tư

> **Lưu ý pháp lý:** Các nội dung đối chiếu khung pháp lý Việt Nam (Luật Bảo vệ Dữ liệu Cá nhân `91/2025/QH15`, Nghị định `356/2025/NĐ-CP`, và Nghị định `330/2026/NĐ-CP` về xử phạt vi phạm hành chính / định mức áp dụng — nếu có hiệu lực sửa đổi tại thời điểm triển khai) chỉ mang tính **tham khảo kỹ thuật**. **Bắt buộc tham vấn luật sư chuyên ngành dữ liệu & thương mại điện tử trước khi thu phí chính thức hoặc mở rộng công khai.**

---

## 1. Lựa chọn Kiến trúc Triển khai Closed Beta (5–20 hộ / shop)

| Tiêu chí | Mô hình A: **1 Stack Docker / hộ** (Isolated Single-Tenant VPS) | Mô hình B: **SaaS chung PostgreSQL 17 RLS** (Shared Multi-Tenant) |
|---|---|---|
| **Cách ly dữ liệu** | Tuyệt đối ở mức OS/Volume/DB (`1 hộ = 1 container + 1 DB`) | Cách ly logic bằng PostgreSQL `FORCE ROW LEVEL SECURITY` + tách `HotCache`/SSE/Storage |
| **Công sức chuẩn bị trước Beta** | **Thấp (1–2 ngày):** Dùng ngay code hiện tại trên `main` (đồng bộ `2026-12-31`), tự động hóa script cấp phát `.env` + subdomain | **Cao (10–15 ngày công):** Phải hoàn thành toàn bộ refactor `MULTI_TENANT_RLS_DESIGN.md` và CI test RLS |
| **Chi phí hạ tầng (20 hộ)** | Cao hơn (~20 VPS nhỏ `1–2 GB RAM` hoặc 2–3 server to chạy nhiều Compose stack) | Rất tối ưu (~1–2 VPS `4 vCPU / 8 GB RAM` dùng chung 1 model `yolo11n.onnx` + `YuNet/SFace` trong RAM) |
| **Rủi ro hiệu ứng Domino** | Không ảnh hưởng hộ khác khi 1 hộ spam camera hoặc lỗi cấu hình | Cần `ai_queue` fair-share, nâng `max_connections` / PgBouncer và giám sát OOM chung |
| **Khuyến nghị thực tế** | **Nên dùng cho Giai đoạn 1 (5 hộ người thân / bạn bè đầu tiên)** để kiểm chứng sản phẩm ngay | **Chuyển sang cho Giai đoạn 2 (10–20+ hộ/shop & thu phí)** sau khi chạy xong bộ test RLS |

### Checklist Phần cứng, Mạng & Backup cho Closed Beta
- **Phần cứng:**
  - *Mô hình A (mỗi hộ 1 stack):* VPS `1–2 vCPU / 2 GB RAM` (`homeguard-ai` ~`121–244 MiB` + `postgres` `384 MiB`), SSD tối thiểu `20 GB`.
  - *Mô hình B (20 hộ chung):* VPS `4 vCPU / 8 GB RAM`, SSD NVMe `80–120 GB` (tính trung bình `3–5 GB`/hộ cho 14 ngày retention ảnh + thumbnail WebP).
- **Mạng & HTTPS:**
  - Reverse proxy Caddy/Nginx tự động HTTPS (bắt buộc cho iPhone PWA Web Push VAPID), `flush_interval -1` cho SSE (`/api/stream/*`).
  - Camera đẩy từ xa qua **Tailscale/WireGuard** hoặc **FTPS (`FTP_TLS_CERT`)** + mở passive ports `30000–30010` có giới hạn IP nếu cần.
- **Backup & Khôi phục:**
  - Chạy cron `backup_pg.py --keep 7` (mã hóa `.hgbackup` bằng `scrypt + Fernet`) hằng ngày và đồng bộ bản sao ra object storage khác vùng; test `--verify` hàng tuần.

---

## 2. Kịch bản Khảo sát Thực tế (2 Nhóm Khởi đầu)

### 2.1. Hai nhóm khách hàng mục tiêu
1. **Nhóm Gia đình (3–6 camera lẫn hãng):** Nhà phố/chung cư có người lớn tuổi (sử dụng sẵn chế độ UI **`Gia đình`** tối giản + **3 nấc cỡ chữ `normal`/`large`/`xlarge`** trong `useUiProfile.js` / `uiLabels.js`, chống spam sinh hoạt bằng Active Presence Session, phát hiện té ngã `F10` phá cooldown ngay, nhắc Night-Watch ban đêm) hoặc người giúp việc/người thân ra vào theo khung giờ.
2. **Nhóm Shop nhỏ / Kho mini (3–8 camera cũ):** Cửa hàng tạp hóa, quán cà phê, kho hàng dùng lẫn Hikvision/Dahua/Imou/EZVIZ/Tapo cũ, cần đếm/cảnh báo khu vực thu ngân/kho sau giờ đóng cửa (`vacation`/`away`), chống báo nhầm do xe chạy ngoài đường (`ignore` zone). *(Hiện khung từ điển `shop` đã được chuẩn bị sẵn trong `frontend/src/data/uiLabels.js` ở trạng thái chờ bật khi bước vào Beta cho nhóm cửa hàng.)*

### 2.2. Chỉ số đo lường hằng tuần (Weekly Metrics)
| Chỉ số | Cách thu thập (từ telemetry & phỏng vấn) | Ngưỡng mục tiêu Beta |
|---|---|---|
| **Tỷ lệ tự cài xong qua Wizard 4 bước** | Theo dõi `last_ingest_status = ok` trong tab `Kết nối` mà không cần admin cấu hình hộ | `>= 70%` camera đầu tiên tự nối xong trong `< 15 phút` |
| **Tỷ lệ báo nhầm (FP Rate) vs app hãng** | Tỷ lệ sự kiện bị gắn `is_false_positive = true` + khảo sát 1–5 sao cuối tuần | Giảm tối thiểu `50%` cảnh báo rác so với app gốc của camera |
| **Tính năng mở nhiều nhất** | Đếm lượt truy cập Timeline, Notification Drawer, Chat Hub (`AssistantChat`), Zone Studio, Wallboard | Xác định top 3 màn hình giữ chân người dùng |
| **Chi phí Vision LLM / hộ / tháng** | Thống kê `llm_called_ambiguous` + `llm_called_manual` vs `llm_skipped_by_offline_ai` (`/system-health`) | `< 15.000 – 30.000 VNĐ/hộ/tháng` nhờ Tuyến 1 Offline lọc trước |

### 2.3. Bộ câu hỏi khảo sát mức giá sẵn sàng trả (WTP — neo quanh ~567k VNĐ/tháng cho 4 cam cloud)
*(Giả định tham khảo: mức ~567.000 VNĐ/tháng cho gói Cloud 4 camera tương đương mặt bằng một số dịch vụ lưu trữ/AI camera phổ biến; cần kiểm chứng thực tế tại Việt Nam qua phỏng vấn.)*

1. *"Hiện tại mỗi tháng anh/chị đang trả bao nhiêu tiền (nếu có) cho cloud của hãng camera hoặc đầu ghi?"*
2. *"Nếu dùng chung lại toàn bộ camera cũ sẵn có, nhận cảnh báo ít báo nhầm hơn + phát hiện té ngã + hỏi đáp tiếng Việt trên iPhone/Web, mức **567.000 VNĐ/tháng cho 4 camera** anh/chị thấy thế nào?"* (Thang: Quá đắt không dùng / Hơi cao nhưng cân nhắc nếu ổn định / Hợp lý / Rẻ).
3. *"Mức giá nào anh/chị sẵn sàng rút ví trả ngay hàng tháng cho gia đình/cửa hàng mình (`< 150k` / `150k–250k` / `250k–400k` / `400k–567k`)?"*
4. *"Nếu trả theo năm hoặc mua gói cơ bản chỉ dùng AI Offline (`0` token LLM) với giá thấp hơn, anh/chị có ưu tiên hơn không?"*

---

## 3. Checklist Kỹ thuật Tham chiếu Khung Pháp lý Việt Nam

> **Tham chiếu:** Luật Bảo vệ Dữ liệu Cá nhân `91/2025/QH15`, Nghị định `356/2025/NĐ-CP`, Nghị định `330/2026/NĐ-CP` *(cần luật sư rà soát văn bản hiệu lực chính thức trước khi vận hành thương mại)*.

### 3.1. Luồng Đồng thuận (Consent) Tách Mục Đích
- Không gộp chung một nút "Đồng ý tất cả". Khi tạo hộ/shop hoặc thêm thành viên mới, tách tối thiểu **3 checkbox đồng thuận riêng biệt** (lưu `consent_version`, `consented_at`, `ip_address` trong bảng `tenant_consents` khi triển khai):
  1. `[Bắt buộc]` Xử lý ảnh snapshot tại máy chủ Việt Nam/nội bộ để phát hiện chuyển động & gửi thông báo an ninh.
  2. `[Tùy chọn]` Lưu trữ vector khuôn mặt sinh trắc học (`face_embeddings` — dữ liệu nhạy cảm) để phân biệt người quen/nhân viên và tự động giảm cảnh báo.
  3. `[Tùy chọn]` Gửi ảnh sự kiện mập mờ sang dịch vụ Vision LLM bên thứ ba (có thể đặt máy chủ ngoài lãnh thổ Việt Nam) để mô tả ngữ cảnh tiếng Việt.

### 3.2. Giảm thiểu Rủi ro Chuyển Dữ liệu Xuyên Biên Giới (DTIA) cho Vision LLM
- **Mặc định làm mờ khuôn mặt trước khi gửi ảnh sang Vision LLM nước ngoài** (`VISION_BLUR_FACES_BEFORE_LLM=true` khi `VISION_LLM_PROVIDER != mock` và `VISION_LLM_BASE_URL` không phải nội địa/local): dùng hộp mặt từ YuNet (`face_recognizer.py`) làm mờ Gaussian vùng mặt trên ảnh bản sao gửi API, chỉ giữ lại ngữ cảnh quần áo/hành vi/tư thế té ngã.
- Cho phép chủ hộ chọn **chế độ Offline-Only** (`VISION_LLM_GATE_MODE=off`) để 100% ảnh không bao giờ rời khỏi máy chủ lưu trữ.

### 3.3. Quyền Xóa Sạch Dữ liệu (Nhân viên / Người giúp việc / Tenant)
- **Nút xóa sạch 1 thành viên (`FaceManager.jsx`), dọn dữ liệu sự kiện/thông báo (`AdminSystemView.jsx` → `Dọn dẹp & Dung lượng`) & Privacy Mask khi huấn luyện:** Khi nhân viên nghỉ việc hoặc người giúp việc ngừng làm, xóa vĩnh viễn bản ghi `known_faces`, toàn bộ vector `face_embeddings`, toàn bộ file ảnh mẫu trong `/storage/faces/{tenant_id}/{face_id}/`, và gỡ tên khỏi `matched_faces_json` nếu được yêu cầu — kèm ghi nhận `audit_logs` (không lưu ảnh mặt). Chủ hộ cũng có thể tự dọn sự kiện/thùng rác (`POST /api/events/purge` giữ nguyên sao mặc định, cần Sudo `428`) và thông báo (`POST /api/notifications/clear`), trong khi **`audit_logs` vẫn giữ nguyên Append-Only SHA-256** để đảm bảo bằng chứng truy vết bảo mật. Khi chạy Active Learning (`export_training_dataset.py`), mọi ảnh xuất ra đều bắt buộc chạy lại `apply_privacy_masks` để che đen vùng riêng tư.
- **Nút "Xóa toàn bộ tài khoản & dữ liệu hộ/shop" (Offboarding Tenant):** Đặt trạng thái `deleted`, xóa cứng thư mục `/storage/snapshots/{tenant_id}/`, `/ftp_root/{tenant_id}/`, thu hồi toàn bộ `user_sessions` & `push_subscriptions`, và xóa dòng trong DB theo quy trình xóa an toàn trong `<= 72 giờ` (trừ dữ liệu tối thiểu buộc giữ theo quy định kế toán nếu có thu phí).

### 3.4. Quy trình Ứng phó Sự cố Dữ liệu (Mục tiêu `< 72 giờ`)
1. **Giờ 0–4 (Phát hiện & Cô lập):** Thu hồi toàn bộ `user_sessions` (tăng `token_version`), xoay `AUTH_SECRET_KEY` / `ingest_token` / `ftp_password` bị ảnh hưởng, khóa tạm IP/tenant nghi vấn, trích xuất `audit_logs` kiểm tra toàn vẹn hash chain (`verify_audit_chain`).
2. **Giờ 4–24 (Đánh giá phạm vi):** Xác định rõ loại dữ liệu bị ảnh hưởng (ảnh snapshot, vector mặt, thông tin đăng nhập), tenant bị tác động, và nguyên nhân gốc.
3. **Giờ 24–72 (Thông báo & Khắc phục):** Gửi thông báo sự cố tới chủ hộ/shop bị ảnh hưởng qua Web Notification + Email đã đăng ký, hoàn tất báo cáo cơ quan chức năng có thẩm quyền theo quy định hiện hành (nếu thuộc diện phải thông báo) và phát hành bản vá.

### 3.5. Mẫu Biển Thông báo Tại Cửa hàng / Khu vực Lắp Camera
> **[THÔNG BÁO KHU VỰC GIÁM SÁT AN NINH & XỬ LÝ HÌNH ẢNH]**
> Cửa hàng/Khu vực này có lắp đặt hệ thống camera AI phục vụ bảo vệ tài sản và an ninh trật tự.
> - **Mục đích:** Phát hiện xâm nhập ngoài giờ, hỗ trợ an toàn lao động (cảnh báo té ngã).
> - **Thời gian lưu trữ:** Tối đa `14 ngày` (tự động xóa sau thời hạn, trừ sự cố cần đối soát).
> - **Quyền của Quý khách / Nhân viên:** Quý khách có quyền yêu cầu xem thông tin xử lý dữ liệu hoặc đề nghị xóa dữ liệu hình ảnh/khuôn mặt liên quan (nếu có) qua quản lý cửa hàng: `[Tên đơn vị / SĐT / Email liên hệ]`.
> *(Không thu âm / Đã che vùng riêng tư bằng Privacy Mask nếu có).*

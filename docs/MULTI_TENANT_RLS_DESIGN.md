# HomeGuard AI — Thiết kế Kiến trúc Multi-Tenant & PostgreSQL 17 RLS

> **Trạng thái hiện tại:** `Single-Household Ready` | **Multi-Tenant SaaS:** `Chưa bật RLS` (đồng bộ ngày `2026-12-31` trên nhánh `main`, **không** sửa mã nguồn hay database đang chạy).
> **Ghi chú UI/UX v2:** Đã có lớp `ui_profile` (`family` / `admin` + cấu trúc `shop` ở trạng thái disabled trong `frontend/src/data/uiLabels.js`) sẵn sàng ánh xạ theo từng loại `tenant` (`home_4cam` vs `shop_8cam`) khi bật RLS.
> **Mục tiêu:** Chuyển đổi an toàn từ mô hình 1 hộ gia đình (`15` bảng ORM trong `backend/app/models.py`) sang kiến trúc **Multi-Tenant cách ly cứng ở tầng PostgreSQL 17 (`Row-Level Security`)**, tương thích PgBouncer transaction pooling và không rò rỉ dữ liệu qua RAM/SSE/Storage/FTP.

---

## 1. Phân loại 15 bảng ORM hiện tại & Bảng Multi-Tenant mới

### 1.1. Hai bảng mới cốt lõi
1. **`tenants`** — Đại diện cho 1 hộ gia đình hoặc 1 cửa hàng:
   - `id` (`UUID` hoặc `VARCHAR(36)` PK), `slug` (`VARCHAR(64)` UNIQUE), `name`, `plan_tier` (`beta_free` | `home_4cam` | `shop_8cam`), `status` (`active` | `suspended` | `deleted`), `max_cameras`, `max_daily_llm_calls`, `storage_quota_mb`, `created_at`, `deleted_at`.
2. **`tenant_members`** — Liên kết người dùng (`users`) với nhiều hộ/shop nếu cần:
   - `id` (`BIGSERIAL` PK), `tenant_id` (`FK tenants.id ON DELETE CASCADE`, NOT NULL), `user_id` (`FK users.id ON DELETE CASCADE`, NOT NULL), `role` (`owner` | `admin` | `viewer`), `invited_by`, `created_at`.
   - `UNIQUE (tenant_id, user_id)` và index `(user_id, tenant_id)`.

### 1.2. Chuyển đổi `system_state` (Singleton `id=1`) → `tenant_settings`
- `system_state` hiện dùng singleton `id=1` trong `models.py:259` cho toàn bộ cấu hình nhà (`house_mode`, `mode_profiles_json`, `pending_house_mode`, `panic_active_until`, `face_match_threshold`, `yolo_model_variant`, `vision_*`, `llm_skipped_by_*`, `vapid_public_key`, `vapid_private_key_enc`, `webhook_escalation_url_enc`).
- Khi lên multi-tenant: đổi thành **`tenant_settings`** với `tenant_id` làm **Primary Key** (`FK tenants.id ON DELETE CASCADE`), giữ nguyên toàn bộ cột nghiệp vụ hiện có và tách `vapid_public_key`/`vapid_private_key_enc` thành khóa cấp hệ thống (global config) hoặc cấp riêng theo domain nếu dùng custom domain.

### 1.3. Bảng tổng hợp 15 bảng ORM hiện có (`models.py`)

| Bảng hiện có (`models.py`) | Phạm vi Multi-Tenant | Thay đổi cột & ràng buộc UNIQUE | Index ghép khuyến nghị (`tenant_id, ...`) |
|---|---|---|---|
| `schema_migrations` | **Global** (không gắn `tenant_id`) | Giữ nguyên | — |
| `users` | **Global Identity** | Giữ nguyên (`username` UNIQUE toàn cục); quyền theo từng nhà chuyển sang `tenant_members` | — |
| `ip_lockouts` | **Global Guard** | Giữ nguyên `(ip_address, scope, username_key)` để chặn brute-force xuyên tenant | — |
| `user_sessions` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` (ngữ cảnh tenant đang chọn của phiên) | `(tenant_id, user_id, revoked_at, expires_at)` |
| `api_tokens` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` | `(tenant_id, revoked_at, created_at DESC)` |
| `audit_logs` | **Tenant-Scoped (Append-Only)** | Thêm `tenant_id NOT NULL`; tách chuỗi hash `prev_hash`/`entry_hash` theo từng `tenant_id` | `(tenant_id, id DESC)`, `(tenant_id, created_at DESC, action)` |
| `system_state` → `tenant_settings` | **Tenant-Scoped (1:1)** | Thay singleton `id=1` bằng `tenant_id` PK NOT NULL | PK `(tenant_id)` |
| `cameras` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL`; `ftp_username` giữ **UNIQUE toàn cục** (vì camera FTP login không gửi `tenant_id`), `id` giữ UNIQUE hoặc `UNIQUE(tenant_id, id)` | `(tenant_id, is_active, sort_order)`, `(tenant_id, group_name)` |
| `events` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` | `(tenant_id, camera_id, created_at DESC)`, `(tenant_id, alert_level, created_at DESC)`, `(tenant_id, deleted_at, created_at DESC)` + partial hot index `(tenant_id, created_at DESC) WHERE acknowledged = false AND deleted_at IS NULL` |
| `known_faces` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` | `(tenant_id, trust_level, name)` |
| `face_embeddings` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` (phi chuẩn hóa nhẹ để RLS kiểm tra trực tiếp không cần JOIN `known_faces`) | `(tenant_id, face_id)` |
| `house_mode_schedules` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` | `(tenant_id, is_enabled, trigger_time)` |
| `member_presences` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL`; đổi `UNIQUE(member_key)` → **`UNIQUE(tenant_id, member_key)`** | `(tenant_id, member_key)` |
| `notifications` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` | `(tenant_id, is_read, created_at DESC)`, `(tenant_id, expires_at)` |
| `push_subscriptions` | **Tenant-Scoped** | Thêm `tenant_id NOT NULL` | `(tenant_id, user_id, is_active)` |

---

## 2. Thiết kế PostgreSQL 17 Dual-Role & `FORCE ROW LEVEL SECURITY`

### 2.1. Cứng hóa Role `homeguard_app` (`deploy/postgres/init-roles.sh`)
Hiện tại `deploy/postgres/init-roles.sh:21` tạo `homeguard_app` với `NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT`. Để đảm bảo RLS **không bao giờ bị vượt qua**:
```sql
ALTER ROLE homeguard_app
  NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS;
```
- `homeguard_migrator` là owner của các bảng (chạy DDL/migration) và **không** được dùng cho runtime API.
- Vì owner bảng mặc định có thể bypass RLS nếu không ép, **bắt buộc dùng cả `ENABLE` lẫn `FORCE ROW LEVEL SECURITY`**.

### 2.2. Mẫu SQL Migration & Policy chuẩn (PostgreSQL 17)
```sql
-- Ví dụ áp dụng đồng nhất cho mọi bảng Tenant-Scoped (events, cameras, known_faces, ...)
ALTER TABLE events ENABLE ROW LEVEL SECURITY;
ALTER TABLE events FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS p_events_tenant_isolation ON events;
CREATE POLICY p_events_tenant_isolation ON events
  USING (
    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')
  )
  WITH CHECK (
    tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')
  );
```
> **Lưu ý an toàn (`fail-closed`):** Nếu quên gọi `SET LOCAL app.current_tenant_id`, hàm `NULLIF(current_setting('app.current_tenant_id', true), '')` trả về `NULL`. Vì `tenant_id = NULL` luôn cho `UNKNOWN` (falsy) trong SQL, PostgreSQL sẽ **trả 0 dòng khi `SELECT` và từ chối mọi `INSERT`/`UPDATE`/`DELETE`** thay vì làm lộ dữ liệu tenant khác.

### 2.3. FastAPI Dependency & Connection Pool / PgBouncer Transaction Pooling
Trong `backend/app/database.py`, mọi request HTTP đi qua `get_db()` và mọi tác vụ nền/FTP/AI Worker đi qua `db_session(tenant_id=...)`. Để an toàn tuyệt đối dưới `QueuePool` và **PgBouncer (`pool_mode = transaction`)**:
- **Tuyệt đối không** dùng `SET app.current_tenant_id = ...` ở cấp session (vì connection trả về pool sẽ giữ lại `tenant_id` cũ cho request sau!).
- **Bắt buộc** dùng `SET LOCAL` bên trong transaction đang mở:

```python
# Mẫu chuẩn trong database.py / deps.py (chưa sửa code thật)
def bind_tenant_rls(db: Session, tenant_id: str) -> None:
    if not tenant_id:
        raise ValueError("Missing tenant_id for RLS binding")
    # SET LOCAL chỉ có hiệu lực trong transaction hiện tại, tự reset khi COMMIT/ROLLBACK
    db.execute(
        text("SELECT set_config('app.current_tenant_id', :tid, true)"),
        {"tid": tenant_id},
    )
```
- **Lưu ý với Background Workers** (`retention_worker`, `health_check_worker`, `schedule_worker`, `escalation_worker`): các worker chạy vòng lặp toàn hệ thống cần duyệt danh sách `SELECT id FROM tenants WHERE status = 'active'` bằng một hàm riêng hoặc role tác vụ hệ thống có kiểm soát, sau đó mở `with db_session(tenant_id=t.id) as db:` riêng cho từng tenant để mọi truy vấn nghiệp vụ vẫn đi qua RLS.
- **Lưu ý Ingest / FTP (`POST /api/ingest/{camera_id}` và `ftp_server.py`):** Camera khi đẩy ảnh không biết `tenant_id` trước. Cần 1 hàm tra cứu tối thiểu (`resolve_camera_tenant(camera_id)` hoặc `resolve_ftp_camera_tenant(ftp_username)`) chạy qua **SECURITY DEFINER function** chỉ trả `(camera_id, tenant_id, is_active)` — sau đó mới `bind_tenant_rls(db, tenant_id)` cho toàn bộ pipeline.

---

## 3. Cách ly Chuỗi Audit, Cache RAM, SSE, Storage/FTP & AI Queue

### 3.1. `audit_logs` Hash Chain & `pg_advisory_xact_lock` theo `tenant_id` (`auth_service.py:39, 319-380`)
- Hiện tại `auth_service.py` dùng chung 1 `_AUDIT_WRITE_LOCK` và 1 khóa `pg_advisory_xact_lock(_AUDIT_PG_LOCK_ID)` toàn cục, nối `prev_hash` trên bảng `audit_logs` chung.
- Khi multi-tenant:
  1. Nếu để chung 1 chuỗi hash toàn cục, tenant A sẽ nghẽn lock khi tenant B ghi log, và tenant A không thể tự kiểm toán chuỗi của mình mà không đọc log của tenant khác.
  2. **Giải pháp:** Thêm `tenant_id NOT NULL` vào `audit_logs` và đưa `tenant_id` vào đầu vào `compute_audit_hash()`. Khóa advisory lock chuyển sang 2 tham số theo hash 32-bit của `tenant_id`:
     ```sql
     SELECT pg_advisory_xact_lock(88421, hashtext(:tenant_id));
     ```
  3. `verify_audit_chain(db)` khi chạy dưới RLS tự động chỉ kiểm tra chuỗi `GENESIS -> head_hash` của đúng `tenant_id` hiện tại.

### 3.2. Tách `HotCache` theo `tenant_id` (`backend/app/services/cache_service.py:72-95`)
Hiện tại `HotCache` dùng key phẳng hoặc singleton toàn cục — **nếu không tách sẽ rò rỉ dữ liệu giữa các hộ trong RAM**:

| Thành phần trong `HotCache` | Trạng thái hiện tại (`cache_service.py`) | Thiết kế Multi-Tenant bắt buộc |
|---|---|---|
| `_face_index` | 1 ma trận `CachedFaceIndex` duy nhất cho cả server | Đổi thành `Dict[str, CachedFaceIndex]` theo `tenant_id` (kèm LRU giới hạn tối đa `N` tenant nóng trong RAM) |
| `_cameras_meta`, `_state_meta` | Tuple đơn cho cả hệ thống | Đổi thành `Dict[str, Tuple[float, ...]]` theo `tenant_id` |
| `_camera_runtime` | Key `camera_id` | Key `(tenant_id, camera_id)` |
| `_heatmap_cache`, `_micro_cache` | Key `(camera_id, days)` và chuỗi path `"/api/system/status"` | Tiền tố bắt buộc `tenant_id`: `(tenant_id, camera_id, days)` và `f"{tenant_id}:{route_key}"` |
| `_appearances` (Re-ID HSV 10 phút) | 1 `deque(maxlen=120)` dùng chung | `Dict[str, Deque[CachedPersonAppearance]]` theo `tenant_id` (người đi qua shop A tuyệt đối không khớp Re-ID sang nhà B!) |
| `_assistant_sessions` | Key `session_key` | Key `f"{tenant_id}:{user_id}:{session_key}"` |
| `_manual_analyze_last` | Key `event_id` | Key `(tenant_id, event_id)` |
| `PresenceManager._sessions` (`presence_service.py`) & `_FEEDBACK_CACHE` (`ai_feedback_service.py`) | Key `camera_id` | Key `(tenant_id, camera_id)` để không lẫn phiên hiện diện hay bài học báo nhầm giữa các hộ |

### 3.3. Tách kênh `SSEHub` (`backend/app/services/sse_service.py:13-55`)
- Hiện tại `SSEHub._subscribers` là 1 `Set[asyncio.Queue]` phát broadcast mọi `new_event`, `panic`, `new_notification` cho tất cả client đang mở.
- **Bắt buộc:** Đổi `_subscribers` thành `Dict[str, Set[asyncio.Queue]]` theo `tenant_id`, hàm `subscribe(tenant_id)` và `publish(tenant_id, event_type, data)` chỉ đẩy sự kiện tới các tab đang mở của đúng `tenant_id` đó.

### 3.4. Cách ly Storage & FTP Root
- **Storage (`ingestion_service.py:272-276`, `camera_service.py:61-76`):**
  - Hiện tại: `settings.snapshots_dir / camera_id / "raw"`.
  - Multi-Tenant: **`/storage/snapshots/{tenant_id}/{camera_id}/raw/`** (và `annotated/`, `thumbs/`, `crops/`), `/storage/faces/{tenant_id}/{face_id}/`.
  - Endpoint `GET /storage/*` và `/api/media/*` (`media.py`) **phải** xác thực `subpath` bắt đầu đúng bằng `{tenant_id}/` khớp với phiên đăng nhập hoặc chữ ký HMAC `Signed Media URL` có nhúng `tid={tenant_id}`.
- **FTP Root (`ftp_server.py:109-115`):**
  - Hiện tại: `self.ftp_root / cam.id` (chroot).
  - Multi-Tenant: **`/ftp_root/{tenant_id}/{camera_id}/`** để cách ly hoàn toàn thư mục chroot giữa các hộ; `SQLiteCameraAuthorizer` (đổi tên thành `TenantCameraAuthorizer`) tra cứu `(tenant_id, camera_id)` qua `ftp_username` duy nhất toàn cục.

### 3.5. Quota `BoundedAIWorkerPool` (`backend/app/services/ai_queue.py:19-60`)
- Hiện tại `ai_queue.py` dùng chung 1 biến `_pending` tối đa `AI_QUEUE_MAX_SIZE=30`. Một hộ cấu hình camera spam 25 ảnh/giây có thể làm nghẽn toàn bộ hộ khác (`AIQueueFullError`).
- **Thiết kế công bằng (Fair-Queue / Per-Tenant Cap):**
  - Theo dõi `self._pending_by_tenant: Dict[str, int]`.
  - Giới hạn mỗi tenant tối đa `max(4, AI_QUEUE_MAX_SIZE // 3)` job đang chờ đồng thời (ví dụ 10/30), trả `HTTP 429` cho riêng tenant vượt ngưỡng trong khi các hộ khác vẫn xử lý bình thường.

---

## 4. Kịch bản CI Test Truy vấn Chéo Tenant (Pytest + PostgreSQL 17)

Mỗi PR chạm tới `models.py`, `database.py`, `routers/*`, `services/*` phải chạy job CI trên container `postgres:17-alpine` dùng đúng role `homeguard_app` (`NOBYPASSRLS`):

1. **Test 1 — Fail-Closed khi thiếu `app.current_tenant_id`:** Mở session với `homeguard_app`, không gọi `set_config`, chạy `SELECT count(*) FROM events` → bắt buộc trả `0`; chạy `INSERT INTO cameras ...` → bắt buộc ném `InsufficientPrivilege` (vi phạm RLS `WITH CHECK`).
2. **Test 2 — Cách ly chéo `SELECT / UPDATE / DELETE`:** Tạo `tenant_a` (`cam_a`, `event_a`, `face_a`, `notif_a`) và `tenant_b` (`cam_b`, `event_b`). Khi `set_config('app.current_tenant_id', tenant_a, true)`:
   - `GET /api/cameras`, `GET /api/events`, `GET /api/faces`, `GET /api/notifications` tuyệt đối chỉ trả bản ghi của `tenant_a`.
   - Gọi trực tiếp `PATCH /api/cameras/{cam_b_id}`, `POST /api/events/{event_b_id}/ack`, `GET /api/media/{tenant_b_id}/...` với cookie của `tenant_a` → bắt buộc trả `404` hoặc `403`.
3. **Test 3 — Connection Pool Contamination (PgBouncer simulation):** Với `pool_size=1, max_overflow=0`, chạy request cho `tenant_a`, kết thúc transaction, ngay lập tức chạy request tiếp theo trên cùng connection vật lý cho `tenant_b` (hoặc không bind tenant) → xác nhận `SET LOCAL` đã tự xóa ngữ cảnh `tenant_a`.
4. **Test 4 — `HotCache`, `SSEHub` & `audit_logs` chain:** Verify `verify_audit_chain` chạy độc lập cho `tenant_a` và `tenant_b` đều `MATCH`, và `HotCache` Re-ID không nối `incident_id` từ `cam_a` sang `cam_b`.

---

## 5. Lộ trình Rollout Ít Gián Đoạn từ Dữ liệu 1 Hộ Hiện Có

1. **Chuẩn bị hạ tầng (`docker-compose.yml`):**
   - Nâng `max_connections` PostgreSQL từ `25` lên `60–100` (hoặc chèn container `pgbouncer` mode `transaction` trước Postgres nếu > 20 tenant đồng thời).
   - Cập nhật `init-roles.sh` thêm `NOBYPASSRLS` cho `homeguard_app`.
2. **Migration 2 pha (Expand → Backfill → Enforce):**
   - **Bước A (Expand):** Tạo `tenants`, `tenant_members`, `tenant_settings`; tạo sẵn 1 bản ghi `default-home` trong `tenants`; thêm cột `tenant_id` (tạm `NULL`) trên 11 bảng tenant-scoped.
   - **Bước B (Backfill):** Copy dữ liệu từ `system_state` (`id=1`) sang `tenant_settings` (`tenant_id='default-home'`); cập nhật `tenant_id='default-home'` cho toàn bộ dòng cũ; chuyển file trên đĩa từ `/storage/snapshots/{cam_id}` → `/storage/snapshots/default-home/{cam_id}` và `/ftp_root/{cam_id}` → `/ftp_root/default-home/{cam_id}` (dùng script migration có `--dry-run`).
   - **Bước C (Enforce):** Đặt `ALTER TABLE ... ALTER COLUMN tenant_id SET NOT NULL`, tạo composite indexes `(tenant_id, ...)`, bật `ENABLE` + `FORCE ROW LEVEL SECURITY` và deploy phiên bản backend có `bind_tenant_rls`.

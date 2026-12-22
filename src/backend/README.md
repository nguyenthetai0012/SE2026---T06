# Backend API (bước 1B)

Khung Backend theo [baseline MVP](../../docs/decisions/mvp-baseline.md): FastAPI + Pydantic 2, SQLAlchemy 2 + psycopg 3, Alembic, PostgreSQL 16.
Phạm vi: **schema DB, migration, seed registry, DTO/OpenAPI, các API đọc** (bước 1B) và **MQTT worker** (bước 2B, xem mục cuối). Chưa có Docker Compose (bước 1D).
Contract: [`mvp-api.md`](../../docs/contracts/mvp-api.md); OpenAPI sinh từ code: [`mvp-openapi.json`](../../docs/contracts/mvp-openapi.json).

## Môi trường đã kiểm chứng

| Thành phần | Phiên bản | Ghi chú |
| --- | --- | --- |
| Python | 3.12.10 | `requires-python = ">=3.12"` trong `pyproject.toml` |
| PostgreSQL | 16.15 | extension `btree_gist` 1.7 (gói contrib) |
| Hệ điều hành | Windows 11 | kiểm chứng ngày 2026-11-12: migration, seed, pytest, `export_openapi.py --check` |

Linux: đã chạy lại ngày 2026-11-14 (Python 3.13.18, PostgreSQL 16.15 cài trực tiếp, không Docker): `pytest` và `export_openapi.py --check` đều pass. CI (Ubuntu 26.04, Python 3.12.16, PostgreSQL 16.15, image `eclipse-mosquitto:2.0.22`): [Worker CI run #9](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/49982462952) trên `cd0bd30`, 172 passed, 0 skipped, 0 failed, gồm 6 test qua Mosquitto. Docker Compose: **chưa xác minh** (bước 1D).

## Chạy

Cần PostgreSQL 16 có extension `btree_gist` và quyền `CREATE EXTENSION` cho lần `alembic upgrade head` đầu tiên.

Linux/macOS (bash):

```bash
cd src/backend
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DATABASE_URL='postgresql+psycopg://USER:PASSWORD@localhost:5432/energy'   # xem .env.example
alembic upgrade head                      # tạo schema
python -m app.seed                        # nạp registry từ seed/registry.json, chạy lại không nhân bản
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Windows (PowerShell):

```powershell
cd src/backend
py -3.12 -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
$env:DATABASE_URL = 'postgresql+psycopg://USER:PASSWORD@localhost:5432/energy'
alembic upgrade head
python -m app.seed
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Biến môi trường: `DATABASE_URL` (bắt buộc, không có mặc định), `DB_STATEMENT_TIMEOUT_MS` (mặc định 8000, nhỏ hơn timeout 10 s của Frontend), `CORS_ORIGINS` (danh sách origin, cấm `*`). Không có secret nào trong Git.

## Kiểm thử

`TEST_DATABASE_URL` phải trỏ tới database riêng có tên chứa "test", vì fixture sẽ `DROP SCHEMA public`.

```bash
export TEST_DATABASE_URL='postgresql+psycopg://USER:PASSWORD@localhost:5432/energy_test'
cd src/backend && pytest                  # 171 test trên PostgreSQL thật (76 contract, 95 worker), schema dựng bằng Alembic
python ../../tools/scripts/export_openapi.py --check   # file OpenAPI đã commit phải khớp app
```

```powershell
$env:TEST_DATABASE_URL = 'postgresql+psycopg://USER:PASSWORD@localhost:5432/energy_test'
cd src/backend; pytest
python ..\..\tools\scripts\export_openapi.py --check
```

Test dùng [`mvp-normal.json`](../../docs/testing/fixtures/mvp-normal.json) làm oracle (BLD-A 0.6 kWh, BLD-B 0.1 kWh, 2 alerts) và các biến thể trong ma trận [`mvp-acceptance.md`](../../docs/testing/mvp-acceptance.md): coverage partial, thiết bị disabled, null khác 0, biên `[start,end)` và `[start,end]`, biên offline/stale `>= 3*period`, phân trang, cursor không khớp, lỗi 404/422/503.
`tests/integration/backend/loader.py` chỉ nạp dữ liệu để kiểm đọc; **không phải worker ingestion**.

## Quyết định triển khai mà contract chưa nói (cần nhóm xác nhận)

1. `GET /health/ready` trả trong envelope `{"data":{"status":"ready"},"meta":{...}}` (bảng contract chỉ ghi `data`).
2. Building không có device enabled: `data_stale=false` (không có dữ liệu để coi là stale), `coverage=none`, `energy_kwh=null`.
3. `GET /buildings/summary` có `meta.next_cursor=null` và `meta.building_id` để giữ cùng hình dạng meta với các list khác.
4. Filter không áp dụng được echo là `null` trong `meta` (ví dụ `building_id: null`).
5. Cursor là opaque nhưng **không ký HMAC**: chỉ kiểm cấu trúc, kiểu và chữ ký truy vấn trước khi chạy SQL; không mang quyền.
6. Phương thức không phải GET trả 405 với mã lỗi `INVALID_QUERY` (contract chưa có mã riêng); đường dẫn lạ trả 404 `NOT_FOUND`.
7. `X-Request-ID` do client gửi chỉ được dùng lại nếu khớp `[A-Za-z0-9._-]{1,64}`; ngược lại sinh mới.

## Chưa làm / chưa kiểm chứng

- MQTT worker: đã có; các phần chưa kiểm chứng ghi ở cuối tài liệu này.
- Dockerfile, Compose: bước 1D (Ngọc), chưa có ở đây. CI cho Backend và worker: `.github/workflows/worker-ci.yml`.
- Không có test tải; truy vấn chưa được đo trên dữ liệu lớn. Index theo thiết kế baseline, chưa có `EXPLAIN` trên dữ liệu thật.

## MQTT worker (bước 2B, issue #37)

Mã: `worker/` (`validate.py`, `ingest.py`, `consumer.py`). Theo [`mvp-mqtt.md`](../../docs/contracts/mvp-mqtt.md): topic `campus/v1/+/+/readings`, QoS 1, retained bị từ chối.
Thứ tự kiểm tra: size/JSON/schema -> topic/registry (`UNKNOWN_DEVICE`, rồi `DEVICE_DISABLED`) -> idempotency (duplicate / `MESSAGE_ID_CONFLICT` / `READING_CONFLICT`) -> interval (`INTERVAL_OVERLAP`) -> ghi reading, `last_seen`, `latest_event_time`, alert trong một transaction. Bản bị từ chối không để lại dấu vết trong DB.

```bash
cd src/backend && pip install -r requirements.txt
export DATABASE_URL=...  MQTT_HOST=localhost  MQTT_PORT=1883   # MQTT_USERNAME/MQTT_PASSWORD/MQTT_CLIENT_ID tùy chọn
python -m worker.consumer
```

Kiểm thử (cùng `TEST_DATABASE_URL` như trên): `pytest`, gồm `tests/integration/backend/test_worker_ingest.py` (ma trận ingest), `test_worker_decisions.py` (quyết định 2, 4, 5 bên dưới) và `test_worker_live_mqtt.py` (qua broker thật).
Kết quả lịch sử trước khi sửa đồng bộ test: local ngày 2026-12-17 trên bản có `cd0bd30` (Windows 11, Python 3.11.9, PostgreSQL 16.16, Mosquitto 2.1.4; do Claude Code báo, chưa xác minh độc lập) đạt **172 passed, 0 skipped, 0 failed**. [Worker CI #10](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/49999407893) gắn với head `cee5bf5dd93d1110fcce8830340fd0dd5ed98c6b` đạt **172 passed**, gồm 6 test qua Mosquitto (Ubuntu 26.04, Python 3.12.16, PostgreSQL 16.15, image `eclipse-mosquitto:2.0.22`). Đây không phải CI cho thay đổi chuẩn bị review bên dưới.

### Kiểm chứng local khi chuẩn bị review PR #41 (2026-12-21)

- Base production Worker: `cee5bf5dd93d1110fcce8830340fd0dd5ed98c6b`; chỉ đổi test và README. Nội dung test đã chạy có Git blob `9913d152471dc92eeefaa864ca4131bf5de4bc4f` (`git hash-object tests/integration/backend/test_worker_live_mqtt.py`).
- Windows 11 Pro 10.0.22621, Python 3.11.9, PostgreSQL 16.16, Mosquitto 2.1.4, Paho MQTT 2.1.0, pytest 9.2.0. Lượt này kiểm trên Python 3.11.9, không thay yêu cầu runtime Python 3.12 của dự án.
- Tạo mới database disposable `energy_issue37_review_test_c83b8f76e8` trên PostgreSQL local; fixture dựng schema bằng Alembic. Broker do fixture khởi động riêng trên cổng ngẫu nhiên, chỉ bind `127.0.0.1`, `persistence false`; không dùng broker bên ngoài.
- Chạy từ `src/backend`, với `REQUIRE_MQTT_BROKER=1`, `PYTHONUTF8=1`, `PGCONNECT_TIMEOUT=1`, `TEST_DATABASE_URL` trỏ DB mới; không đặt `MQTT_TEST_EXTERNAL`:

```text
python -m pytest -q -ra --tb=short -p no:cacheprovider ../../tests/integration/backend/test_worker_boundaries.py ../../tests/integration/backend/test_worker_decisions.py ../../tests/integration/backend/test_worker_ingest.py ../../tests/integration/backend/test_worker_live_mqtt.py
```

Kết quả: **99 passed, 0 failed, 0 skipped**, 2 dependency deprecation warnings, 33.17 giây. Có 6 test live MQTT và 3 regression dùng mock clock/process cho readiness (marker mới thành công, timeout với log cũ, worker thoát sớm). Restart qua broker cũng kiểm marker mỗi lần start khác nhau.

Test helper dùng callback SUBACK chỉ trong tiến trình test để xác nhận broker chấp nhận QoS 1, marker riêng và log offset riêng cho từng lần start, timeout 15 giây theo monotonic clock. Không coi log gọi `subscribe()` là SUBACK. Test invalid chờ đủ log reject cuối; test retained chờ `RETAINED_MESSAGE` trước khi kiểm DB/dừng worker.

Giới hạn lượt mới: chỉ chạy bốn file worker, chưa chạy lại toàn bộ Backend suite, Linux/CI, OpenAPI check, load hoặc Dashboard. Không dùng 99 test local để suy ra CI đạt trên revision mới. Safety net ngoại lệ ngoài dự kiến và ACK failure thuộc PR #56/issue #53, chưa nằm trong PR #41.

### Quyết định triển khai ngoài chi tiết contract

An đã [review và đồng ý 1/2/4/5 trên `cee5bf5`](https://github.com/nguyenthetai0012/SE2026---T06/pull/41#pullrequestreview-6423190470); Ngọc cũng [xác nhận giữ các quyết định này cho MVP](https://github.com/nguyenthetai0012/SE2026---T06/pull/41#issuecomment-7868295461). Đây là xác nhận quyết định triển khai, không phải review Approve. #48 đã được tích hợp vào branch Worker của #41; giới hạn re-enable/backlog ở mục 3 vẫn giữ như mô tả.

1. Mã lỗi ngoài INVALID_VALUE/MESSAGE_ID_CONFLICT/READING_CONFLICT/INTERVAL_OVERLAP là tên nội bộ (`UNKNOWN_FIELD`, `MISSING_FIELD`, `INVALID_JSON`, `TOPIC_MISMATCH`, `UNKNOWN_DEVICE`, `DEVICE_DISABLED`, `FUTURE_EVENT_TIME`...).
2. Lỗi DB: không ACK rồi ngắt kết nối, nối lại sau 5 giây để broker gửi lại (session bền); bản bị từ chối vẫn được ACK. Log lỗi DB chỉ gồm tên lớp ngoại lệ, tên lỗi gốc của driver và topic; không có traceback hay nội dung lỗi vì chúng có thể chứa dữ liệu bản tin, nên khi có sự cố cần xem thêm log PostgreSQL (test: `test_database_error_on_insert_does_not_log_payload`). Test: `test_worker_decisions.py` (DB không kết nối được, lỗi lúc commit: không ACK, không ghi một phần, bản gửi lại ghi đúng một lần) và `test_live_db_error_is_not_acked_and_broker_redelivers_after_reconnect` (lỗi DB thật do khóa bảng + `statement_timeout`, qua Mosquitto).
3. Device `enabled=false`: **đã đổi theo quyết định ở #37** (https://github.com/nguyenthetai0012/SE2026---T06/issues/37#issuecomment-7003233916). Worker reject ở bước registry bằng mã nội bộ `DEVICE_DISABLED`, sau kiểm tra payload/topic và trước idempotency; không ghi reading/alert, không cập nhật `last_seen`/`latest_event_time`; lịch sử đã lưu vẫn truy vấn được. Thay đổi `enabled` và ingestion được tuần tự theo khóa dòng thiết bị (`SELECT ... FOR UPDATE`) của PostgreSQL: kết quả phụ thuộc transaction nào lấy khóa trước, không dựa trên `event_time`. Thứ tự lỗi: lỗi payload/topic và `UNKNOWN_DEVICE` (sai building) báo trước `DEVICE_DISABLED`; `DEVICE_DISABLED` báo trước duplicate/conflict/`INTERVAL_OVERLAP`. Test: `test_worker_ingest.py` và `test_live_disabled_rejects_new_reading_and_history_remains` (qua Mosquitto).
   **Giới hạn MVP, chưa phải chính sách đã chốt** (hành vi hiện tại, có test `test_reenabled_device_processes_backlog_and_preserves_dedup_and_history`): khi bật lại, bản tin tồn đọng được xử lý bình thường theo validation, dedup, late và out-of-order. Worker không lưu lịch sử bật/tắt và không đối chiếu `event_time` với các lần đổi trạng thái, nên bản tin được tạo trong lúc disabled vẫn được nhận nếu chỉ tới sau khi bật lại.
4. `value` làm tròn về 9 chữ số thập phân (kiểu `Numeric(24,9)`, `ROUND_HALF_EVEN` trong `validate.py`) trước khi lưu, so sánh duplicate và so ngưỡng alert. Test: `test_worker_decisions.py`.
   **Cap giá trị `value`:** `MAX_VALUE = 10^14` trong `worker/validate.py`; worker từ chối `value >= 10^14` bằng `INVALID_VALUE` (kiểm tra trước khi làm tròn), không ghi reading/alert, không cập nhật `last_seen`/`latest_event_time`. Đây là **giới hạn kỹ thuật MVP ở tầng ứng dụng** để giá trị nằm trong `Numeric(24,9)` (tối đa 15 chữ số phần nguyên); **chưa phải yêu cầu nghiệp vụ và chưa thuộc contract** (`docs/contracts/` không quy định cận trên). Test: `test_value_just_below_max_value_cap_is_accepted_and_stored_exactly`, `test_value_equal_to_max_value_cap_is_invalid_value_without_side_effects` trong `test_worker_ingest.py`.
5. `alert_id` = UUIDv5 (`NAMESPACE_URL`) của `alert:<message_id>`; `detected_at` = `received_at`. Test: `test_worker_decisions.py` (trong DB và qua `GET /api/v1/alerts`).

Đã chạy với broker thật (2026-11-14, Linux, Mosquitto 2.0.18 cài từ apt, listener localhost, anonymous; PostgreSQL 16.15; chạy tay): publish QoS 1 các ca hợp lệ, duplicate, `MESSAGE_ID_CONFLICT`, `INTERVAL_OVERLAP`, JSON lỗi, `value` kiểu chuỗi, device lạ, topic lệch, late, out-of-order đều cho kết quả đúng; bản gửi lúc worker tắt được nhận sau khi bật lại (session bền); DB dừng giữa chừng thì không ACK, worker nối lại sau 5 giây và broker gửi lại, bản tin được ghi đúng một lần sau khi DB chạy lại.
Lưu ý: Mosquitto chỉ giữ cờ retain khi gửi bản đã lưu cho subscriber mới (ngay sau subscribe); bản retained gửi tới subscriber đang online có cờ retain=false nên worker không thấy. Worker từ chối `RETAINED_MESSAGE` đúng khi nhận bản retained lúc (re)subscribe.

Test tự động qua broker: `tests/integration/backend/test_worker_live_mqtt.py`, 6 test: duplicate/conflict/invalid, số vượt phạm vi không chặn thiết bị khác, gửi khi worker tắt, lỗi DB rồi broker gửi lại, retained khi subscribe, device disabled. Cần lệnh `mosquitto` trong PATH, thiếu thì bỏ qua có lý do, đặt `REQUIRE_MQTT_BROKER=1` để coi là lỗi. Kịch bản dừng hẳn PostgreSQL giữa chừng mới chạy tay.

Chưa kiểm chứng: load, health endpoint của worker, Docker/Compose, broker có xác thực.

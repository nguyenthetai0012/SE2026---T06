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

Kiểm thử (cùng `TEST_DATABASE_URL` như trên): `pytest`, gồm `tests/integration/backend/test_worker_ingest.py` (ma trận ingest), `test_worker_decisions.py` (quyết định 2, 4, 5, 6 bên dưới) và `test_worker_live_mqtt.py` (qua broker thật).
Kết quả đã chạy cục bộ (do Claude Code chạy trên máy của Tài, chưa xác minh độc lập; 2026-12-17, mã có bản sửa log lỗi DB ở quyết định 2, Windows 11, Python 3.11.9, PostgreSQL 16.16, Mosquitto 2.1.4; `cd src/backend && REQUIRE_MQTT_BROKER=1 python -m pytest -rA -p no:cacheprovider`): **172 passed, 0 skipped, 0 failed**, gồm 6 test live MQTT. [Worker CI run #9](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/49982462952) trên `cd0bd30` (Ubuntu 26.04, Python 3.12.16, PostgreSQL 16.15, image `eclipse-mosquitto:2.0.22`; phiên bản Mosquitto lấy theo nhãn image): **172 passed, 0 skipped, 0 failed**, gồm 6 test qua Mosquitto.

Quyết định triển khai contract chưa nói (cần nhóm xác nhận):

1. Mã lỗi ngoài INVALID_VALUE/MESSAGE_ID_CONFLICT/READING_CONFLICT/INTERVAL_OVERLAP là tên nội bộ (`UNKNOWN_FIELD`, `MISSING_FIELD`, `INVALID_JSON`, `TOPIC_MISMATCH`, `UNKNOWN_DEVICE`, `DEVICE_DISABLED`, `FUTURE_EVENT_TIME`...).
2. Lỗi DB: không ACK rồi ngắt kết nối, nối lại sau 5 giây để broker gửi lại (session bền); bản bị từ chối vẫn được ACK. Log lỗi DB chỉ gồm tên lớp ngoại lệ, tên lỗi gốc của driver và topic; không có traceback hay nội dung lỗi vì chúng có thể chứa dữ liệu bản tin, nên khi có sự cố cần xem thêm log PostgreSQL (test: `test_database_error_on_insert_does_not_log_payload`). Test: `test_worker_decisions.py` (DB không kết nối được, lỗi lúc commit: không ACK, không ghi một phần, bản gửi lại ghi đúng một lần) và `test_live_db_error_is_not_acked_and_broker_redelivers_after_reconnect` (lỗi DB thật do khóa bảng + `statement_timeout`, qua Mosquitto).
3. Device `enabled=false`: **đã đổi theo quyết định ở #37** (https://github.com/nguyenthetai0012/SE2026---T06/issues/37#issuecomment-7003233916). Worker reject ở bước registry bằng mã nội bộ `DEVICE_DISABLED`, sau kiểm tra payload/topic và trước idempotency; không ghi reading/alert, không cập nhật `last_seen`/`latest_event_time`; lịch sử đã lưu vẫn truy vấn được. Thay đổi `enabled` và ingestion được tuần tự theo khóa dòng thiết bị (`SELECT ... FOR UPDATE`) của PostgreSQL: kết quả phụ thuộc transaction nào lấy khóa trước, không dựa trên `event_time`. Thứ tự lỗi: lỗi payload/topic và `UNKNOWN_DEVICE` (sai building) báo trước `DEVICE_DISABLED`; `DEVICE_DISABLED` báo trước duplicate/conflict/`INTERVAL_OVERLAP`. Test: `test_worker_ingest.py` và `test_live_disabled_rejects_new_reading_and_history_remains` (qua Mosquitto).
   **Giới hạn MVP, chưa phải chính sách đã chốt** (hành vi hiện tại, có test `test_reenabled_device_processes_backlog_and_preserves_dedup_and_history`): khi bật lại, bản tin tồn đọng được xử lý bình thường theo validation, dedup, late và out-of-order. Worker không lưu lịch sử bật/tắt và không đối chiếu `event_time` với các lần đổi trạng thái, nên bản tin được tạo trong lúc disabled vẫn được nhận nếu chỉ tới sau khi bật lại.
4. `value` làm tròn về 9 chữ số thập phân (kiểu `Numeric(24,9)`, `ROUND_HALF_EVEN` trong `validate.py`) trước khi lưu, so sánh duplicate và so ngưỡng alert. Test: `test_worker_decisions.py`.
5. `alert_id` = UUIDv5 (`NAMESPACE_URL`) của `alert:<message_id>`; `detected_at` = `received_at`. Test: `test_worker_decisions.py` (trong DB và qua `GET /api/v1/alerts`).
6. Ngoại lệ ngoài dự kiến khi xử lý bản tin (không phải `SQLAlchemyError`): phương án A đã được nhóm thống nhất cho MVP. Worker rollback, log ERROR chỉ gồm loại ngoại lệ và topic, tăng `unexpected_failures` (tách khỏi accepted/duplicate/rejected và `db_failures`), rồi ACK.
   - Đây là **ngoại lệ so với "chỉ ACK sau commit"**: bản tin lỗi **có thể bị mất**. Theo dõi dòng log `unexpected`; `unexpected_failures` đếm ngoại lệ riêng, không phải số bản tin.
   - Phạm vi: toàn bộ `on_message`, gồm đọc topic/payload và gửi ACK. Nếu ACK ném ngoại lệ hoặc trả mã khác `MQTT_ERR_SUCCESS` (gồm `MQTT_ERR_NO_CONN`), worker log an toàn, đếm rồi ngắt/nối lại như lỗi DB. Bản đã commit được gửi lại thành duplicate; bản chưa commit được xử lý lại.
   - `unexpected_failures` chưa có endpoint: mỗi lần lỗi có một dòng log, còn tổng số chỉ in khi worker dừng bình thường. Đây là giới hạn MVP cần xem xét lại khi triển khai thực tế.
   - Lỗi DB vẫn theo quyết định 2.
   - Test: `test_worker_decisions.py` (trước khi ghi, lúc commit, đọc topic/payload, gửi ACK) và hai test `test_live_unexpected_error_...`, `test_live_ack_error_...` (qua Mosquitto; lỗi do `faulty_worker.py` phía test tạo ra).

Đã chạy với broker thật (2026-11-14, Linux, Mosquitto 2.0.18 cài từ apt, listener localhost, anonymous; PostgreSQL 16.15; chạy tay): publish QoS 1 các ca hợp lệ, duplicate, `MESSAGE_ID_CONFLICT`, `INTERVAL_OVERLAP`, JSON lỗi, `value` kiểu chuỗi, device lạ, topic lệch, late, out-of-order đều cho kết quả đúng; bản gửi lúc worker tắt được nhận sau khi bật lại (session bền); DB dừng giữa chừng thì không ACK, worker nối lại sau 5 giây và broker gửi lại, bản tin được ghi đúng một lần sau khi DB chạy lại.
Lưu ý: Mosquitto chỉ giữ cờ retain khi gửi bản đã lưu cho subscriber mới (ngay sau subscribe); bản retained gửi tới subscriber đang online có cờ retain=false nên worker không thấy. Worker từ chối `RETAINED_MESSAGE` đúng khi nhận bản retained lúc (re)subscribe.

Test tự động qua broker: `tests/integration/backend/test_worker_live_mqtt.py`, 9 test: duplicate/conflict/invalid, số vượt phạm vi không chặn thiết bị khác, ngoại lệ ngoài dự kiến không chặn thiết bị khác, ACK exception và ACK mã lỗi rồi reconnect/redelivery, gửi khi worker tắt, lỗi DB rồi broker gửi lại, retained khi subscribe, device disabled. Cần lệnh `mosquitto` trong PATH, thiếu thì bỏ qua có lý do, đặt `REQUIRE_MQTT_BROKER=1` để coi là lỗi. Kịch bản dừng hẳn PostgreSQL giữa chừng mới chạy tay.

Chưa kiểm chứng: load, health endpoint của worker, Docker/Compose, broker có xác thực.

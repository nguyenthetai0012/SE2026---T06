# Báo cáo QA và bàn giao — Nguyễn Thị Hồng Ngọc

**Vai trò:** TV4 — Quality, Security & DevOps
**Ngày cập nhật:** 21/12/2026
**Repository:** `nguyenthetai0012/SE2026---T06`
**Branch công việc:** `feat/ngoc-qa-devops`

> **Lưu ý về bằng chứng:** Các kết quả bên dưới thuộc những commit, workflow run và môi trường khác nhau. Không được hiểu chúng là kết quả của một lần kiểm thử end-to-end trên cùng một revision tích hợp cuối cùng.

## 1. Phạm vi công việc

Các hạng mục QA/DevOps được thực hiện:

- Thiết lập Docker Compose cho PostgreSQL và MQTT phục vụ phát triển, kiểm thử.
- Xây dựng script hỗ trợ khởi tạo và quản lý môi trường local.
- Xây dựng workflow QA và các kiểm tra tự động.
- Bổ sung kiểm thử contract, migration, seed, index, API và database query.
- Chuẩn bị kiểm thử MQTT ingestion với worker thật.
- Ghi nhận bằng chứng kiểm thử, giới hạn và các phụ thuộc tích hợp.

Backend và Frontend đã được tích hợp vào `main` qua PR #30 và PR #29. Worker và Simulator có các PR, revision và workflow riêng; cần đối chiếu revision trước khi kết luận về tích hợp toàn hệ thống.

## 2. Môi trường QA và cách chạy local

### 2.1. Thành phần hạ tầng

Compose chính hiện khởi chạy:

- `db`: PostgreSQL.
- `mqtt`: Mosquitto.

Compose QA bổ sung môi trường database tạm và backend QA runner:

- `db-test`: PostgreSQL riêng cho kiểm thử, sử dụng tmpfs.
- `backend-qa`: chạy backend integration tests.

Compose hiện tại chưa khởi chạy đầy đủ API, Worker, Simulator và Frontend trong cùng một full-stack environment.

Các file liên quan:

- `infrastructure/docker/compose.yml`
- `infrastructure/docker/compose.backend-qa.yml`
- `infrastructure/docker/mosquitto.conf`
- `tools/scripts/dev.py`
- `.env.example`
- `.github/workflows/qa.yml`

### 2.2. Lệnh chạy môi trường

Chạy từ thư mục gốc repository:

```bash
python tools/scripts/dev.py init
python tools/scripts/dev.py config
python tools/scripts/dev.py up
python tools/scripts/dev.py smoke
python tools/scripts/dev.py status
```

Dừng môi trường:

```bash
python tools/scripts/dev.py down
```

`dev.py` quản lý việc truyền cấu hình `.env` cho Compose. Nếu chạy Docker Compose trực tiếp, cần chỉ định `--env-file .env` khi phù hợp.

Không commit `.env` hoặc mật khẩu local. Không dùng `down -v` nếu chưa có chủ đích xóa dữ liệu trong volumes.

### 2.3. Giới hạn smoke test

Smoke test xác minh:

- PostgreSQL có thể thực hiện `SELECT 1`.
- MQTT broker có thể publish/subscribe probe message.

Smoke test không chứng minh:

- Worker ingestion hoạt động.
- API hoạt động qua HTTP server thực.
- Frontend kết nối API thành công.
- Toàn bộ pipeline MQTT → Worker → Database → API → Dashboard hoạt động.

## 3. QA workflow và bằng chứng kiểm thử

### 3.1. QA run #5

**Workflow:** QA
**Run:** [QA run #5](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/44044222047)
**Commit:** `882590a`

Kết quả được ghi nhận:

| Hạng mục | Kết quả |
|---|---|
| Backend tests | 83 passed |
| Failed | 0 |
| Errors | 0 |
| Skipped | 0 |
| PostgreSQL | 16.15 |
| Python trong container | 3.12.12 |
| Test API | FastAPI TestClient |
| Artifact | `backend-qa-evidence` |

Bộ kiểm thử bao gồm backend integration tests hiện có và các kiểm thử QA bổ sung.

Đây là bằng chứng cho revision `882590a`, không tự động chứng minh revision mới hơn cũng có kết quả giống hệt.

### 3.2. PR checks

Các kiểm tra đã được ghi nhận xanh trên PR #35 ở revision trước đó:

- QA/Backend migration and API integration.
- QA/Documents and MQTT fixtures.
- QA/PostgreSQL and MQTT smoke.
- Frontend CI/frontend.

Khi thay đổi code hoặc workflow, cần kiểm tra lại trạng thái checks trên đúng commit mới nhất của PR #35.

### 3.3. Kiểm thử bổ sung trên môi trường local

Các bằng chứng trước đây được ghi nhận:

- `check_repo.py`: PASS.
- Contract tests: 9 tests PASS.
- Backend QA qua Docker: 83 tests PASS, 0 skipped.
- `dev.py config`: PASS.
- Khởi động PostgreSQL/MQTT: PASS.
- Smoke test PostgreSQL/MQTT: PASS.
- Frontend Vitest: 10 tests PASS trên môi trường Node 26.14.0.

Lưu ý: Frontend test được chạy trên Node 26.14.0, không phải Node 22.x đã khai báo trong `package.json`. Cần kiểm tra lại trên phiên bản Node được project hỗ trợ khi chuẩn hóa môi trường CI.

## 4. Migration, seed và database

Các kiểm thử QA bổ sung trong:

`tests/integration/qa_backend/test_ngoc_week3.py`

Các nội dung được kiểm tra:

1. Migration downgrade về `base`, upgrade lên `head`, sau đó chạy upgrade lần nữa.
2. Xác nhận revision hiện tại trong `alembic_version` khớp với Alembic head.
3. Seed chạy lặp lại không tạo bản ghi registry trùng.
4. Seed không làm mất readings hiện có.
5. Kiểm tra các index cần thiết cho devices, readings và alerts.
6. Kiểm tra history query, thứ tự event-time và pagination.
7. Kiểm tra response envelope và validation của API.

Migration test sử dụng:

```python
expected_head = ScriptDirectory.from_config(cfg).get_current_head()
assert expected_head is not None
```

Sau đó so sánh revision trong `alembic_version` với `expected_head`, thay vì hardcode revision `0001`.

Backend API tests sử dụng FastAPI TestClient kết hợp PostgreSQL. Đây là kiểm thử ở tầng API/database, không phải kiểm thử HTTP qua reverse proxy hoặc trình duyệt.

## 5. Contract và MQTT ingestion

### 5.1. Contract fixture

Bộ kiểm tra contract được sử dụng để xác minh:

- Trường bắt buộc và kiểu dữ liệu.
- Timestamp và định dạng UTC.
- Topic và registry.
- JSON key trùng.
- Kích thước payload.
- Các điều kiện biên của dữ liệu.

Fixture test không thay thế việc xác minh worker xử lý message thật.

### 5.2. MQTT integration tests

Suite MQTT thật được chuẩn bị để kiểm tra các tình huống như:

- Message hợp lệ.
- Duplicate/replay.
- Duplicate với thứ tự JSON key khác nhau.
- Xung đột message ID.
- Payload hoặc value không hợp lệ.

Các bài kiểm thử này cần worker thật, schema/database phù hợp và broker đang hoạt động.

Không được kết luận ingestion thành công chỉ từ việc publish/subscribe probe message hoặc từ fixture tests.

### 5.3. Bằng chứng live integration

Một đợt kiểm thử live pipeline đã được ghi nhận trên review worktree tại revision `136625c`.

Các tình huống được kiểm tra gồm:

- Normal message.
- Invalid message.
- Duplicate message.
- Late message.
- Out-of-order message.
- Worker offline/recovery.

Integration tests được ghi nhận: 24 tests passed, gồm 20 helper tests và 4 live tests.

Backend suite có 189 tests được thu thập trong đợt kiểm tra đó nhưng chưa được chạy toàn bộ. Kết quả live integration trên revision `136625c` không đồng nghĩa toàn bộ 189 Backend tests đã PASS.

## 6. Worker và Simulator — trạng thái phụ thuộc

Worker và Simulator có các thay đổi và workflow độc lập. Cần kiểm tra đúng commit được tích hợp trước khi chạy final QA.

Các nội dung cần tiếp tục xác minh:

- Worker xử lý message đúng contract.
- ACK/reconnect và xử lý exception đúng quyết định đã thống nhất.
- Duplicate không tạo dữ liệu trùng.
- History và alert được ghi nhận đúng.
- Simulator tạo dữ liệu đúng thời gian và không backdate ngoài dự kiến.
- Worker và Simulator cùng hoạt động trên revision tích hợp cuối.

Đặc biệt, cần xử lý và kiểm tra lại vấn đề Simulator normal mode có thể tạo timestamp lùi giữa các chu kỳ khi không sử dụng `--start`, trước khi xác nhận final integration.

Không xem kết quả test riêng của Worker hoặc Simulator là bằng chứng thay thế cho full-stack end-to-end.

## 7. Phạm vi Compose và trạng thái 1D

**Trạng thái: PARTIAL**

Compose chính hiện cung cấp PostgreSQL và MQTT. QA overlay cung cấp database tạm và backend QA runner.

Full application stack chưa được chứng minh khởi chạy đồng thời trong cùng Compose environment, bao gồm:

- Migration service.
- Seed service.
- API service và health readiness.
- Worker.
- Simulator.
- Frontend/Dashboard.

Do đó, không tuyên bố hoàn thành full-stack Compose hoặc browser-based Dashboard verification.

Phần mở rộng Compose cần được xử lý trong phạm vi tích hợp tiếp theo sau khi thống nhất dependencies và readiness giữa các thành phần.

## 8. Giới hạn và rủi ro còn lại

| Hạng mục | Trạng thái |
|---|---|
| PostgreSQL/MQTT local infrastructure | Đã có |
| QA Docker runner | Đã có |
| Backend QA run #5 | 83 tests PASS trên SHA `882590a` |
| Migration head assertion | Đã cập nhật trong test |
| Seed idempotency | Có kiểm thử |
| Contract fixture tests | Đã có bằng chứng PASS |
| Live MQTT pipeline | Có bằng chứng trên revision `136625c` |
| Full-stack Compose | Chưa xác nhận hoàn tất |
| Browser Dashboard | Chưa xác nhận |
| Final integrated E2E trên một revision thống nhất | Còn chờ |
| Simulator timestamp regression | Cần xử lý/xác minh |
| Backend suite 189 tests trên revision tích hợp cuối | Chưa xác nhận đã chạy |

### Finding cần nhóm rà soát

- Mock UI có reading trễ 130 giây nhưng `is_late=false`.
- Summary BLD-A có `data_stale=false` dù device enabled A-02 đang stale.

Đây là finding quan sát được trên fixture/mock, chưa phải kết luận về Backend production. Đề nghị Sương/Tài đối chiếu contract và logic hiển thị. Không tự sửa contract hoặc dữ liệu giao diện trong phạm vi PR QA này.

## 9. Kế hoạch bàn giao

### Ngọc — QA/Security/DevOps

- Duy trì QA workflow và local QA scripts.
- Cập nhật bằng chứng theo đúng commit và workflow run.
- Kiểm tra migration, seed, contract và integration tests sau khi các thành phần được tích hợp.
- Xác minh các checks của PR #35.
- Không tự xác nhận full-stack hoàn tất khi chưa có bằng chứng.

### Backend/Worker

- Xác nhận revision tích hợp.
- Cung cấp migration, seed và worker đã được review.
- Xác minh API, database và MQTT ingestion trên môi trường tích hợp.

### Simulator

- Xử lý regression về timestamp.
- Xác minh normal mode, replay và dữ liệu lỗi theo contract đã duyệt.

### Reviewer/Owner

- Xác nhận phạm vi PR.
- Review các thay đổi và checks.
- Quyết định merge theo quy trình của nhóm.

## 10. Kết luận

Các hạng mục QA/DevOps đã xây dựng được nền tảng kiểm thử cho PostgreSQL, MQTT, contract, migration, seed và Backend API. Đã có bằng chứng CI và live integration ở các revision cụ thể.

Tuy nhiên, các kết quả này thuộc nhiều revision và môi trường khác nhau. Full-stack Compose, Dashboard verification và final end-to-end trên một revision tích hợp thống nhất vẫn là các điều kiện cần hoàn tất trước khi kết luận toàn bộ APP-05 đã sẵn sàng.

**Nguyên tắc báo cáo:** Mọi kết quả PASS phải gắn với commit, workflow run hoặc môi trường thực tế; không suy rộng kết quả của một revision sang revision khác.

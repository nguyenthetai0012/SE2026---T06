# APP-05 — Kết quả kiểm chứng MVP ngày 2026-12-25

Người chạy: AI agent theo yêu cầu trưởng nhóm, trừ mục ghi rõ người chạy khác.
Số liệu là của một lần chạy trên dữ liệu mô phỏng, không phải SLA.

## Trên GitHub Actions (checkout sạch, Docker Compose)

PR #64, commit `a8605ca`: `up`, `seed`, Simulator một cycle, 6 reading (3 thiết bị, 2 metric) qua Nginx API,
5/5 live MQTT test, Backend 286 passed / 1 skipped.

## Trên máy agent (Linux, Python 3.13, PostgreSQL 16, Mosquitto, không Docker)

| Kiểm tra | Kết quả |
| --- | --- |
| Backend suite, bắt buộc broker (head `3ed1751`) | 279 passed, 1 skipped |
| Offline/recovery realtime (`APP05_LIVE_OFFLINE=1`, head `3ed1751`) | 1 passed, 241,75s |
| QA bổ sung `qa_backend` (head `3ed1751`) | 7/7 với host `db-test` giả lập cục bộ |
| Frontend: lint, typecheck, test, build (Node 22) | đạt; 26/26 test |
| Dashboard trên Chromium với dữ liệu qua MQTT | 4 màn hình tải được, không lỗi trang/HTTP; thiết bị offline sau >3 chu kỳ và online lại |
| Backend suite sau khi thêm heartbeat Worker | 282 passed, 1 skipped |
| Độ trễ publish → đọc được trong DB (200 message, tải nhẹ) | p50 2,7ms, p95 4,1ms |
| Độ trễ API `/devices`, `/alerts`, history, summary (100 request tuần tự mỗi loại, DB ~3200 reading) | p50 2,1–4,3ms, p95 2,6–5,1ms |
| Bản production của Dashboard sau Nginx (cấu hình `nginx.conf` của repo, không Docker) | 4 màn hình tải được, không lỗi trang/HTTP |
| Worker khi broker dừng 30s rồi chạy lại (mức tiến trình) | heartbeat ngừng (31s > ngưỡng 15s), sau đó cập nhật lại |
| Load: `--mode load --cycles 500 --rate 50 --seed 11` | 3000/3000 reading, khoảng 62s; 360 alert = 360 reading vượt ngưỡng; db_failures=0 |

## Đối chiếu AC-01…AC-12 của Dashboard

Sương bàn giao phần còn lại cho trưởng nhóm ngày 25/12. "Test" là test trong `src/frontend/src/test/`, chạy trong CI.
"Trình duyệt" là agent kiểm trên Chromium với Backend thật và dữ liệu qua MQTT. Đây không phải xác nhận của Sương.

| AC | Test | Trình duyệt |
| --- | --- | --- |
| 01 tổng quan theo tòa nhà | có | đạt |
| 02 đúng phạm vi tòa nhà | có | đạt: lọc A không còn B-01 |
| 03, 06 lịch sử theo thiết bị và khoảng thời gian | có | xem được lịch sử; chưa đổi khoảng thời gian bằng tay |
| 04 cảnh báo đúng đối tượng | có | đạt |
| 05 offline/online | có | đạt |
| 07 đang tải | có | chưa quan sát được |
| 08 rỗng | có | đạt: cảnh báo rỗng |
| 09 lỗi và thử lại | có | đạt: dừng Backend rồi thử lại |
| 10 đến trễ | có | đạt: nhãn "Đến trễ" |
| 11 lỗi tải khác offline | có | đạt |
| 12 không trộn đối tượng | có | đạt trong các màn đã xem |

ID thiết bị không tồn tại hiển thị lỗi kèm mã yêu cầu và nút thử lại.

## Kiểm trên Compose trong CI

Job `PostgreSQL and MQTT smoke` của `qa.yml` chạy thêm hai bước:

- `tests/e2e/frontend/compose-smoke.mjs`: Chrome mở Dashboard của container Nginx (cổng 8080): tổng quan, lọc thiết bị, lịch sử có bản ghi (mở thẳng URL con), cảnh báo.
- Dừng broker, chờ container Worker chuyển `unhealthy`; bật lại, chờ về `healthy`.

Lần chạy đầu (25/12, PR #70): Dashboard đạt; Worker `unhealthy` khoảng 72 giây sau khi dừng broker và về `healthy` khoảng 61 giây sau khi bật lại broker.

## Nghiệm thu tự động trên Compose

Workflow `Acceptance (Compose)` (`acceptance.yml`, chạy tay được trong tab Actions) chạy `tests/e2e/frontend/acceptance.mjs` trên checkout sạch của GitHub Actions. [Lượt đầu ngày 25/12](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/51755528352) (commit 7a3415e, seed 42) đạt:

- Normal 1 chu kỳ: 6 readings. Sau đó offline 5 chu kỳ, tổng 20 readings.
- Trên cùng tab Thiết bị, không tải lại: A-02 chuyển `Ngoại tuyến` rồi `Đang hoạt động` trở lại; A-01 vẫn hoạt động lúc A-02 offline.
- DB và API khớp 20 readings (message_id, thiết bị, metric, giá trị, event_time) và 3 cảnh báo.
- Ảnh bốn màn hình và log nằm trong artifact `acceptance-evidence` (giữ 30 ngày).

[Lượt chạy lại trên `main` 7299ca0](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/51809142302) (25/12, kích hoạt tay) đạt: kịch bản nghiệm thu và các bước `up`, `smoke`, `seed`, `down` đều thành công. Lượt này chỉ đối chiếu trạng thái các bước; chưa tải artifact để xem ảnh, log hay số readings và cảnh báo.

Các lượt trên đều là lượt tự động, không thay cho việc một thành viên tự làm theo runbook (#22).

## Tái lập trên máy của thành viên

Ngày 25/12, Tài clone mới `main` 19c6c04 và chạy trên Windows 11 (Docker Desktop, `MQTT_PORT=1884`, có AI hướng dẫn): 26 readings, A-02 offline rồi hoạt động lại. [Chi tiết và giới hạn](https://github.com/nguyenthetai0012/SE2026---T06/issues/22#issuecomment-8063683574).

## Chưa kiểm chứng / ngoài phạm vi

- Chưa đo nhiều người dùng đồng thời, tài nguyên DB/Worker hay tốc độ cập nhật UI; máy đo 2 CPU.
- Image node/nginx chưa ghim phiên bản.
- Broker cho phép anonymous, chỉ dùng demo nội bộ. TLS/LAN (#62), giao diện sáng/tối (#63) và xác nhận cảnh báo chưa đưa vào.

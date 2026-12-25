# APP-05 — Kết quả kiểm chứng MVP ngày 2026-12-25

Người chạy: AI agent theo yêu cầu trưởng nhóm. Chưa có thành viên khác tái lập thủ công.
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

## Chưa kiểm chứng / ngoài phạm vi

- Thành viên khác tự làm theo runbook trên máy của họ (#22).
- Dashboard chưa kiểm trên trình duyệt với chính container Nginx của Compose.
- Trạng thái `unhealthy` của container Worker chưa được quan sát trên Compose.
- Chưa đo nhiều người dùng đồng thời, tài nguyên DB/Worker hay tốc độ cập nhật UI; máy đo 2 CPU.
- Image node/nginx chưa ghim phiên bản.
- Broker cho phép anonymous, chỉ dùng demo nội bộ. TLS/LAN (#62), giao diện sáng/tối (#63) và xác nhận cảnh báo chưa đưa vào.

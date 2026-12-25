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
| Load: `--mode load --cycles 500 --rate 50 --seed 11` | 3000/3000 reading, khoảng 62s; 360 alert = 360 reading vượt ngưỡng; db_failures=0 |

## Chưa kiểm chứng / ngoài phạm vi

- Thành viên khác tự làm theo runbook trên máy của họ (#22).
- Dashboard trên trình duyệt chạy với bản Vite dev, chưa phải bản Nginx của Compose.
- Load test chỉ đo ingestion, chưa đo độ trễ API hay nhiều người dùng đồng thời.
- Worker chưa có health check trong Compose; image node/nginx chưa ghim phiên bản.
- Broker cho phép anonymous, chỉ dùng demo nội bộ. TLS/LAN (#62), giao diện sáng/tối (#63) và xác nhận cảnh báo chưa đưa vào.

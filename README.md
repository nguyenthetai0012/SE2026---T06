# APP-05 Smart Campus Energy Dashboard

Ứng dụng theo dõi năng lượng tại nhiều tòa nhà: nhận dữ liệu cảm biến giả lập qua MQTT, lưu và truy vấn lịch sử, hiển thị dashboard, cảnh báo bất thường và trạng thái thiết bị offline.

## Phạm vi dự án

- Danh mục thiết bị và dữ liệu cảm biến từ nhiều tòa nhà.
- Tiếp nhận dữ liệu MQTT; xử lý dữ liệu sai, trùng, đến trễ và sai thứ tự theo contract.
- Dashboard, lịch sử theo thời gian, cảnh báo và trạng thái offline.
- Simulator, schema contract, kiểm thử tích hợp và kiểm thử tải.

## Trạng thái triển khai

Thông tin kiểm tra ngày **25/12/2026**. MVP đã có trên `main`; phần chưa kiểm chứng ghi ở cuối mục kiểm thử.

Luồng dữ liệu: Simulator → Mosquitto (MQTT) → Worker → PostgreSQL → API (FastAPI) → Dashboard (React, qua Nginx).

| Thành phần | Trạng thái trên `main` | Vị trí |
| --- | --- | --- |
| Simulator | Kịch bản normal, invalid, duplicate, late, out-of-order, offline, load | `src/simulator/` |
| Worker MQTT | Kiểm tra, chống trùng, lưu, tạo cảnh báo, health check | `src/backend/worker/` |
| Backend API | Tổng quan tòa nhà, thiết bị, lịch sử, cảnh báo, readiness | `src/backend/app/` |
| Dashboard | Tổng quan, Thiết bị, Lịch sử, Cảnh báo; chế độ mock và API | `src/frontend/` |
| Docker Compose | Toàn hệ thống | `infrastructure/docker/` |

## Chạy nhanh

Cần Docker (Compose v2), Python 3.12, cổng 1883 và 8080 còn trống.

```bash
python tools/scripts/dev.py init
python tools/scripts/dev.py up
python tools/scripts/dev.py seed
python tools/scripts/dev.py simulator --mode normal --cycles 1
```

Mở <http://localhost:8080>. Dừng bằng `python tools/scripts/dev.py down` (giữ dữ liệu). Chi tiết: [hướng dẫn môi trường local và QA](docs/architecture/local-development.md).

## Kiểm thử và giới hạn

- CI trên `main`: tài liệu và fixture, Backend, Worker, Simulator, Frontend, và luồng dữ liệu thật qua Docker Compose.
- Số liệu cụ thể (offline/hồi phục, load, độ trễ, kiểm trên trình duyệt): [kết quả kiểm chứng MVP](docs/testing/mvp-results.md).
- Mới có một lượt tái lập thủ công trên máy Windows ([Issue #22](https://github.com/nguyenthetai0012/SE2026---T06/issues/22#issuecomment-8063683574)); chưa thử trên nhiều loại máy.
- Mỗi thành viên đã rà phần mình ở mức thiết kế; [baseline](docs/decisions/mvp-baseline.md) chưa được chốt Accepted đầy đủ.
- Ngoài phạm vi: xác thực người dùng, TLS/LAN, xác nhận cảnh báo, triển khai production. Broker cho phép anonymous, chỉ dùng demo nội bộ.

## Tài liệu

- [Kiến trúc](docs/architecture/mvp-system.md).
- [Baseline MVP và trạng thái quyết định](docs/decisions/mvp-baseline.md).
- [MQTT contract](docs/contracts/mvp-mqtt.md), [API](docs/contracts/mvp-api.md) và [OpenAPI](docs/contracts/mvp-openapi.json).
- [Kế hoạch triển khai MVP](docs/tasks/mvp-implementation.md).

## Phân công

| Thành viên | Vai trò | Phần phụ trách |
| --- | --- | --- |
| Tài | Backend/API | Registry, worker, API, lịch sử, cảnh báo và offline. |
| Sương | Frontend/Dashboard | Giao diện, phân trang, trạng thái và kiểm thử Dashboard. |
| An | Simulator/Data | Dữ liệu MQTT, kịch bản Simulator, schema và timestamp. |
| Ngọc | QA/Security/DevOps | CI, kiểm thử tích hợp/E2E/load, hạ tầng và hướng dẫn chạy. |

## Quy trình làm việc

Mỗi đầu việc được theo dõi trong Issue, thực hiện trên nhánh riêng và gửi PR kèm kết quả kiểm thử để thành viên khác review. Chỉ trưởng nhóm hoặc người được giao mới quyết định merge theo quy trình nhóm. Đọc [AGENTS.md](AGENTS.md) trước khi giao việc cho AI; không commit secrets, dependency đã cài hoặc sản phẩm build.

Các tài liệu nguồn về đề tài, phân công và kế hoạch được nhóm cung cấp ngoài repository. Nội dung còn đánh dấu đề xuất hoặc chờ xác nhận trong contract/ADR không tự động trở thành quyết định đã duyệt.

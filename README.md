# APP-05 Smart Campus Energy Dashboard

Ứng dụng theo dõi năng lượng tại nhiều tòa nhà: nhận dữ liệu cảm biến giả lập qua MQTT, lưu và truy vấn lịch sử, hiển thị dashboard, cảnh báo bất thường và trạng thái thiết bị offline.

## Phạm vi dự án

- Danh mục thiết bị và dữ liệu cảm biến từ nhiều tòa nhà.
- Tiếp nhận dữ liệu MQTT; xử lý dữ liệu sai, trùng, đến trễ và sai thứ tự theo contract.
- Dashboard, lịch sử theo thời gian, cảnh báo và trạng thái offline.
- Simulator, schema contract, kiểm thử tích hợp và kiểm thử tải.

## Trạng thái triển khai

Thông tin kiểm tra ngày **03/12/2026**. GitHub Issues và PR là nguồn cập nhật tiến độ; nội dung trong PR chưa được coi là có trên `main`.

| Thành phần | Trạng thái |
| --- | --- |
| Frontend Dashboard | Phiên bản dùng mock và CI Frontend đã vào `main` qua [PR #29](https://github.com/nguyenthetai0012/SE2026---T06/pull/29). Kết nối API và phân trang đang được review tại [PR #40](https://github.com/nguyenthetai0012/SE2026---T06/pull/40). |
| Backend API | API đọc, database, migration và seed đã vào `main` qua [PR #30](https://github.com/nguyenthetai0012/SE2026---T06/pull/30). |
| Worker MQTT | Đang review tại [PR #41](https://github.com/nguyenthetai0012/SE2026---T06/pull/41); thay đổi về thiết bị disabled có phụ thuộc [#49](https://github.com/nguyenthetai0012/SE2026---T06/pull/49) và [#48](https://github.com/nguyenthetai0012/SE2026---T06/pull/48). |
| Simulator | Đang review tại [PR #46](https://github.com/nguyenthetai0012/SE2026---T06/pull/46); chưa có trên `main` tại thời điểm kiểm tra. |
| QA và tích hợp | QA nền ở [PR #35](https://github.com/nguyenthetai0012/SE2026---T06/pull/35); [PR #47](https://github.com/nguyenthetai0012/SE2026---T06/pull/47) là nhánh thử nghiệm kết hợp các phần còn review, chưa phải phiên bản hoàn chỉnh trên `main`. |

## Kiểm thử và giới hạn

- Frontend CI trên `main` kiểm tra lint, typecheck, test và build. CI cho worker và Simulator có trên các PR tương ứng, chưa mặc định là workflow trên `main`.
- Trên nhánh tích hợp #47, [QA run #13](https://github.com/nguyenthetai0012/SE2026---T06/actions/runs/47069474894) tại `32e6d68` đạt 133 test Backend, bao gồm Simulator → Mosquitto → worker → PostgreSQL → API qua FastAPI TestClient. Đây là bằng chứng cho tổ hợp code của run đó.
- Chưa xác nhận toàn luồng qua HTTP server thật và Dashboard bằng dữ liệu MQTT; chế độ offline qua worker, load test và tái lập toàn hệ thống từ môi trường sạch vẫn cần hoàn thiện. Theo dõi [Issue #39](https://github.com/nguyenthetai0012/SE2026---T06/issues/39) và [Issue #22](https://github.com/nguyenthetai0012/SE2026---T06/issues/22).
- Workflow AI review không thay thế kiểm thử hoặc review của thành viên.

## Tài liệu và cách chạy

- [Baseline MVP và trạng thái quyết định](docs/decisions/mvp-baseline.md).
- [MQTT contract](docs/contracts/mvp-mqtt.md) và [OpenAPI](docs/contracts/mvp-openapi.json).
- [Hướng dẫn môi trường local và QA](docs/architecture/local-development.md).
- [Kế hoạch triển khai MVP](docs/tasks/mvp-implementation.md).

Làm theo hướng dẫn tương ứng với **nhánh đang sử dụng**. Các thành phần chưa merge có thể chưa có trong checkout `main`; không coi test trên nhánh tích hợp là bằng chứng toàn bộ hệ thống đã chạy trên `main`.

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

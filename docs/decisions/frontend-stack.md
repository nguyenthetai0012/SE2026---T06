# ADR: Stack Frontend cho APP-05

Liên quan [Issue #11](https://github.com/nguyenthetai0012/SE2026---T06/issues/11). Tài liệu này tổng hợp quyết định và bằng chứng đã có; không thay đổi trạng thái của [baseline MVP](mvp-baseline.md).

## Bối cảnh và lựa chọn

Nhóm triển khai Dashboard web trước; đóng gói desktop là hướng tương lai, chưa chọn công cụ. Dashboard cần trình bày dữ liệu của nhiều tòa nhà và các trạng thái thiết bị, lịch sử, cảnh báo, tải, rỗng và lỗi.

Frontend hiện dùng **React, TypeScript và Vite**, npm và Node 22 từ 22.12. [Baseline](mvp-baseline.md) ghi lựa chọn này; Tài đã đồng ý stack trong review [PR #27](https://github.com/nguyenthetai0012/SE2026---T06/pull/27#pullrequestreview-5676628813). Phần xác nhận baseline tổng thể vẫn có giới hạn như tài liệu đó ghi nhận. Scaffold và Frontend CI đã vào `main` qua [PR #29](https://github.com/nguyenthetai0012/SE2026---T06/pull/29).

## Phương án đã cân nhắc

| Phương án | Nhận xét trong đề xuất [PR #17](https://github.com/nguyenthetai0012/SE2026---T06/pull/17) |
| --- | --- |
| React + TypeScript + Vite | Có mẫu React/TypeScript; kiểu dữ liệu giúp mô tả view model và ranh giới API; web build có thể được đánh giá cho desktop về sau. |
| Vue + TypeScript + Vite | Cũng hỗ trợ ứng dụng web có kiểu dữ liệu; tại thời điểm đề xuất chưa xác định được lợi thế riêng hoặc mức quen thuộc của nhóm. |
| Chờ so sánh thêm trước khi chọn | Có thời gian đối chiếu năng lực nhóm nhưng làm chậm bước khởi tạo Frontend. |

PR #17 là đề xuất đã đóng vì được tổng hợp vào #27, không phải PR đã merge. So sánh Tauri và Electron chỉ là việc tương lai; chưa quyết định và không thêm dependency desktop.

## Chạy và kiểm chứng

Các phiên bản, lệnh `npm ci`, chạy development, lint, typecheck, test và build được duy trì trong [README Frontend](../../src/frontend/README.md). Tài ghi nhận đã chạy `npm ci`, lint, typecheck, test 10/10 và build tại `6cc2794` trong [PR #29](https://github.com/nguyenthetai0012/SE2026---T06/pull/29#issuecomment-6870850608). Đây là bằng chứng cho commit và môi trường được báo cáo, không khẳng định mọi lệnh trên mọi máy đã kiểm chứng.

## Còn mở

- Nhóm tiếp tục review các phần baseline và contract chưa xác nhận; xem [Issue #21](https://github.com/nguyenthetai0012/SE2026---T06/issues/21).
- Yêu cầu, công nghệ đóng gói và môi trường desktop sẽ được chọn riêng nếu triển khai giai đoạn đó.

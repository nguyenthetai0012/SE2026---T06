# Frontend APP-05

Ứng dụng web React + TypeScript + Vite theo stack được ghi trong baseline MVP trên `main` ([PR #27](https://github.com/nguyenthetai0012/SE2026---T06/pull/27)). DTO/API phía Frontend đối chiếu `docs/contracts/mvp-api.md` và OpenAPI sinh từ Backend; trạng thái baseline hiện được ghi tại [PR #32](https://github.com/nguyenthetai0012/SE2026---T06/pull/32).

## Yêu cầu môi trường

- Node.js `22.12.0` (hoặc Node 22 từ `22.12` trở lên).
- npm `10.9.0` khi dùng Node `22.12.0`.

Phiên bản Node được ghim trong `.nvmrc`; `package.json` giới hạn Node 22. Lệnh kiểm chứng trong môi trường này:

```sh
npx --yes --package=node@22.12.0 --package=npm@10.9.0 -c 'node --version && npm --version'
```

## Cài đặt và chạy

```sh
npm ci
npm run dev -- --host 127.0.0.1
```

Chế độ mặc định là mock. Khi Backend triển khai API theo contract được nhóm duyệt, đặt `VITE_DATA_MODE=api` và `VITE_API_BASE_URL`; chỉ `src/api/repository.ts` chọn repository, còn endpoint/wire DTO và mapping được cô lập trong `src/api/`.

Trong Vite development, có thể thêm `?demo=empty`, `?demo=error-once`, `?demo=error-refresh`, `?demo=delayed`, `?demo=zero` hoặc `?demo=null-energy` vào URL để xem các trạng thái mock. Các lựa chọn này chỉ tạo response cục bộ, không gửi dữ liệu giả tới Backend.

Mock tổng quan dùng một khoảng dữ liệu cố định; truy vấn khoảng khác thì mock trả rỗng thay vì gán số liệu cũ cho khoảng mới. Ở chế độ API, mỗi lần tải (tự cập nhật 15 giây) gửi khoảng 24 giờ kết thúc tại thời điểm đó.

## Kiểm tra

```sh
npm run lint
npm run typecheck
npm run test:run
npm run test:integration # cần Backend và VITE_TEST_API_URL
npm run build
```

`dist/` và `node_modules/` là đầu ra cục bộ, không commit. Không dùng dữ liệu mock để suy ra công thức năng lượng, ngưỡng cảnh báo hoặc chính sách online/offline.

Test đơn vị Vitest tạm đặt tại `src/frontend/src/test/` theo quyết định của Tài trong PR #29; test tích hợp và E2E đặt tại `tests/`. Test Frontend–Backend đặt tại `tests/integration/frontend/`; test trình duyệt đặt tại `tests/e2e/frontend/`. CI bắt buộc cấu hình `VITE_TEST_API_URL`, chạy test tích hợp với API và PostgreSQL, sau đó chạy test Chrome. Dependency của test Chrome được khóa riêng trong `tests/e2e/frontend/package-lock.json` và cài bằng `npm ci` tại thư mục đó.

## Chạy với API

Tạo `src/frontend/.env.local` (không commit) với `VITE_DATA_MODE=api` và `VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1`, rồi chạy lại Vite. Backend phải cho phép origin của frontend qua CORS hoặc dùng reverse proxy cùng origin. Các biến Vite hiển thị trong trình duyệt; không đặt secret vào đó. Mặc định không cấu hình thì dùng mock.

Danh sách thiết bị, cảnh báo và lịch sử có nút chuyển trang theo cursor. Đổi bộ lọc bắt đầu lại từ trang đầu; thử lại dùng cùng truy vấn. Cursor là live view, không phải snapshot: tải lại từ trang đầu để thấy bản ghi mới chèn trước cursor. CI đã kiểm tra Frontend với API của Backend và PostgreSQL thật bằng dữ liệu fixture; chưa xác minh Dashboard với dữ liệu đi qua MQTT.

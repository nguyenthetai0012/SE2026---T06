## Bối cảnh

Cấu hình Docker Compose ban đầu cung cấp các dịch vụ PostgreSQL và MQTT cùng với hạ tầng phục vụ kiểm thử QA. Tuy nhiên, cấu hình này chưa bao gồm đầy đủ các thành phần để chạy các thành phần chính của hệ thống APP-05.

Issue này nhằm mở rộng Docker Compose để tích hợp Backend và Frontend/Dashboard, thiết lập quan hệ phụ thuộc, health check và cung cấp môi trường phát triển/kiểm thử có thể khởi động, kiểm tra và tái hiện.

## Phạm vi công việc

- [x] Bổ sung dịch vụ Backend.
- [x] Bổ sung dịch vụ Frontend/Dashboard.
- [x] Thiết lập quan hệ phụ thuộc giữa các dịch vụ và health check.
- [x] Bổ sung file `.env.example`, mô tả các biến môi trường cần thiết và không chứa thông tin xác thực thực tế.
- [x] Cấu hình hướng dẫn khởi động, dừng và kiểm tra trạng thái dịch vụ.
- [x] Kiểm chứng Backend kết nối với PostgreSQL.
- [ ] Kiểm chứng kết nối MQTT giữa Worker và broker.
- [x] Kiểm chứng Frontend kết nối với Backend API qua Nginx.
- [x] Sử dụng named volumes riêng cho dữ liệu PostgreSQL và MQTT trong môi trường phát triển/QA.
- [ ] Kiểm chứng luồng dữ liệu tích hợp Simulator → MQTT → Worker → PostgreSQL → API → Dashboard.

## Tiến độ triển khai và bằng chứng kiểm thử

### 1. Docker Compose services

Đã bổ sung và cấu hình bốn dịch vụ trong Docker Compose:

- `db`: PostgreSQL 16.15 Alpine.
- `mqtt`: Eclipse Mosquitto 2.0.22.
- `backend`: Backend Python 3.12.
- `frontend`: Frontend được build bằng Node.js và phục vụ qua Nginx.

Các thành phần Docker đã bổ sung:

- `infrastructure/docker/Dockerfile.backend`
- `infrastructure/docker/Dockerfile.frontend`
- `infrastructure/docker/nginx.conf`

Cấu hình hiện tại đã thiết lập:

- Backend phụ thuộc PostgreSQL thông qua `condition: service_healthy`.
- Frontend phụ thuộc Backend thông qua `condition: service_healthy`.
- PostgreSQL có health check bằng `pg_isready`.
- MQTT broker có health check bằng `mosquitto_pub`.
- Backend có health check thông qua API `/api/v1/health/ready`.
- Frontend có health check thông qua HTTP request nội bộ tới Nginx.
- PostgreSQL và MQTT sử dụng named volumes riêng.
- Nginx reverse proxy các request `/api/` tới Backend.

### 2. Cấu hình biến môi trường

Đã bổ sung và cập nhật file `.env.example` để mô tả các biến môi trường phục vụ cấu hình Docker Compose:

- `POSTGRES_PASSWORD`: mật khẩu PostgreSQL, sử dụng placeholder để người dùng tự thay bằng giá trị ngẫu nhiên khi thiết lập môi trường local.
- `MQTT_PORT`: cổng MQTT broker được expose trên localhost.

File cũng mô tả các địa chỉ service nội bộ và cấu hình Frontend hiện tại.

Đã kiểm tra `.gitignore` và xác nhận:

- File `.env` được ignore.
- File `.env.example` vẫn được Git theo dõi.
- Không đưa thông tin xác thực thực tế vào `.env.example`.

Lưu ý: Việc bổ sung file mẫu đã hoàn thành, nhưng chưa xác nhận toàn bộ quy trình khởi tạo từ môi trường sạch chỉ bằng file mẫu.

### 3. Kết quả kiểm thử đã thực hiện

Môi trường kiểm thử: Windows PowerShell và Docker Compose.

| Hạng mục | Kết quả |
|---|---|
| Kiểm tra cú pháp Compose bằng `docker compose config --quiet` | PASS |
| Build Backend image | PASS |
| Build Frontend image | PASS |
| PostgreSQL health check | PASS |
| MQTT broker health check | PASS |
| Backend health check | PASS |
| Frontend health check | PASS |
| Truy cập Frontend qua `http://localhost:8080` | HTTP 200 |
| Backend readiness API qua Nginx | HTTP 200 |
| Devices API qua Nginx | HTTP 200 |
| Restart toàn bộ Compose services | PASS |
| Kiểm tra health sau restart | 4/4 services healthy |
| Kiểm tra readiness API sau restart | HTTP 200 |
| Kiểm tra Devices API sau restart | HTTP 200 |
| Kiểm tra file `.env.example` và quy tắc ignore file `.env` | PASS |

Backend container được cấu hình thực hiện migration và seed dữ liệu trong quá trình khởi động.

Đã kiểm tra dữ liệu PostgreSQL và xác nhận có ba thiết bị:

- A-01 thuộc BLD-A.
- A-02 thuộc BLD-A.
- B-01 thuộc BLD-B.

Danh sách thiết bị trong database khớp với registry đã kiểm tra.

### 4. Những phần chưa được xác nhận

Các nội dung sau vẫn cần tiếp tục kiểm chứng:

- MQTT health check hiện xác nhận broker có thể nhận publish nội bộ, chưa chứng minh Worker subscribe và xử lý bản tin thành công.
- Chưa kiểm chứng Worker kết nối và trao đổi dữ liệu với MQTT broker trong Compose.
- Worker chưa được tích hợp vào Compose hiện tại.
- Simulator chưa được tích hợp vào Compose hiện tại.
- Chưa kiểm chứng luồng dữ liệu end-to-end trên revision tích hợp cuối.
- Chưa xác nhận quá trình khởi tạo hoàn toàn mới từ môi trường sạch.
- Đã bổ sung `.env.example` và kiểm tra quy tắc ignore `.env`; tuy nhiên, chưa xác nhận toàn bộ quy trình khởi tạo từ môi trường sạch chỉ bằng file mẫu.
- Chưa có bằng chứng CI cuối cùng cho toàn bộ Compose stack.

## Tiêu chí nghiệm thu

- [ ] Có thể khởi động toàn bộ dịch vụ bằng lệnh Docker Compose đã được hướng dẫn và kiểm chứng từ môi trường sạch.
- [x] Migration và seed dữ liệu đã chạy trong môi trường Compose hiện tại.
- [x] Backend API đạt trạng thái sẵn sàng và kết nối được với PostgreSQL.
- [ ] Kết nối MQTT giữa Worker và broker được kiểm tra và xác nhận hoạt động.
- [x] Frontend kết nối được với Backend API qua Nginx.
- [ ] Kiểm chứng thành công ít nhất một kịch bản luồng dữ liệu tích hợp end-to-end.
- [x] Health check và quan hệ phụ thuộc giữa các dịch vụ đã được thiết lập.
- [x] Có file `.env.example` mô tả cấu hình hiện tại và không chứa thông tin xác thực thực tế.
- [ ] Có kết quả CI hoặc bằng chứng kiểm thử tích hợp có thể tái hiện.
- [x] Các hạn chế và phần chưa được kiểm chứng đã được ghi rõ.

## Công việc liên quan

Phối hợp với:

- PR #30: Backend.
- PR #41: Worker.
- PR #46: Simulator.
- PR #47: Kiểm thử tích hợp.
- Issue #22: Hướng dẫn chạy và kiểm chứng môi trường phát triển cục bộ.

Các thay đổi tích hợp cần được kiểm tra lại khi những thành phần liên quan có revision phù hợp.

## Ngoài phạm vi

Không bao gồm:

- Triển khai production.
- Hạ tầng đám mây.
- Quản lý thông tin xác thực production.
- Cấu hình và vận hành hệ thống production.

## Ghi chú

Issue này theo dõi việc hoàn thiện môi trường Docker Compose cho hệ thống APP-05.

Issue này không thay thế Issue #22, vốn tập trung vào việc viết hướng dẫn chạy môi trường phát triển cục bộ và kiểm chứng độc lập quy trình tích hợp.

Các tiêu chí chưa được kiểm chứng sẽ tiếp tục được xử lý khi Worker, Simulator và nhánh tích hợp có revision phù hợp.

Mọi thông tin xác thực thực tế phải được lưu bên ngoài repository, không commit file `.env` hoặc khóa bí mật lên Git.
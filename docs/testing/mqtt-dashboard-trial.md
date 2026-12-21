# Bản thử nghiệm Simulator → Dashboard

Đây là tổ hợp thử nghiệm của Issue #39, không phải bằng chứng nghiệm thu trên
`main`. Không dùng cấu hình này cho dữ liệu thật hoặc môi trường công khai.
Database chạy trên tmpfs, chỉ dùng cho lần thử và mất dữ liệu khi container DB
dừng. MQTT không mở cổng ra máy host, không xác thực và chỉ dùng trong network
Docker thử nghiệm. Dashboard chỉ bind `127.0.0.1:18081`.

## Các phiên bản được ghép

- Nhánh PR #47: `136625c` (kịch bản tích hợp).
- PR #41: `cee5bf5` (Worker).
- PR #40: `9a33573` (Dashboard API).
- PR #57: `e448717` (Dockerfile Backend/Frontend và Nginx).
- PR #46: `aab91db` (Simulator đã có trong #47). Bản này còn góp ý P2
  về timestamp của normal nhiều chu kỳ; không dùng kết quả ở đây để chốt P2.

Các PR vẫn cần được review/merge theo quy trình của nhóm. Không đưa cả nhánh
thử nghiệm này vào main để thay thế các PR thành phần.

## Chạy trên máy có Docker

Từ gốc checkout của nhánh thử nghiệm:

```powershell
docker compose -f infrastructure/docker/compose.mqtt-trial.yml config --quiet
docker compose -f infrastructure/docker/compose.mqtt-trial.yml up -d --build backend mqtt worker frontend
docker compose -f infrastructure/docker/compose.mqtt-trial.yml logs --tail=30 worker
docker compose -f infrastructure/docker/compose.mqtt-trial.yml run --rm --no-deps simulator --mode normal --cycles 1 --seed 42
```

Chỉ chạy Simulator sau khi log Worker xác nhận đã kết nối và subscribe.
Mở http://127.0.0.1:18081/ và kiểm tra Tổng quan, Thiết bị, Lịch sử, Cảnh báo.
Một lần chạy normal 1 chu kỳ phát sáu bản tin cho ba thiết bị; kết quả broker
ACK không tự chứng minh Worker đã lưu. Đối chiếu database, API và Dashboard:

```powershell
docker compose -f infrastructure/docker/compose.mqtt-trial.yml exec -T db psql -U app05_trial -d app05_trial -c "select device_id, metric, value, event_time from readings order by device_id, metric;"
curl.exe http://127.0.0.1:18081/api/v1/devices
curl.exe http://127.0.0.1:18081/api/v1/alerts
```

Giữ thời điểm bắt đầu và seed nếu cần phát lại cùng message_id. Không chạy
test reset schema với database khác. Để dừng bản thử, dùng lệnh dưới đây;
thao tác này làm mất database tmpfs của bản thử:

```powershell
docker compose -f infrastructure/docker/compose.mqtt-trial.yml down
```

## Kết quả thử ngày 21/12/2026

Đã chạy bản ghép tại `fc39afd` cùng cấu hình thử nghiệm trong nhánh này.
Docker Engine 29.10.1; PostgreSQL 16.15-alpine; Mosquitto 2.0.22;
Backend Python 3.12; Frontend Node 22 build và Nginx; Chrome headless.

- DB ban đầu có 0 reading. Normal seed 42, start `2026-12-21T14:35:00Z`,
  một chu kỳ phát 6 bản tin; DB có 6 reading của A-01, A-02 và B-01.
- API thực qua HTTP/Nginx trả 3 thiết bị thuộc 2 tòa nhà. Chrome hiển thị
  Tổng quan BLD-A 0,162 kWh, BLD-B 0,108 kWh; Lịch sử A-01 hiển thị
  3,968 kW, phù hợp với DB và làm tròn giao diện.
- Phát lại cùng dữ liệu qua duplicate (12 lần publish) và 6 bản tin invalid:
  DB vẫn có 6 reading. Worker ghi sáu mã từ chối tương ứng các biến thể invalid.
- Normal seed 13, start `2026-12-21T14:38:00Z`: API và Chrome hiển thị
  hai cảnh báo: A-01 11,497 kW, B-01 10,008 kW; ngưỡng seed 10 kW.
- Đây là smoke thủ công qua Chrome headless, không phải bộ E2E tự động.
- `npm ci` lúc build báo 14 cảnh báo dependency (9 moderate, 1 high,
  4 critical); cần Ngọc đánh giá, không tự chạy cập nhật dependency.

## Kiểm tra bổ sung trên bản thử nghiệm

Thực hiện trên cùng tổ hợp mã và các container ở trên; commit `38b4fad` bổ
sung cấu hình thử nghiệm. Các mốc dưới đây dùng UTC, không phải giờ Việt Nam.

- **Đến trễ:** Simulator mode `late`, seed 702, một chu kỳ. Cả 6 reading
  tại `2026-12-21T13:44:00Z` được lưu với `is_late=true`; chúng cũng
  `is_out_of_order=true` vì dữ liệu mới hơn đã có. API và trang Lịch sử
  A-01 trong Chrome thể hiện giá trị 9,472 kW cùng hai nhãn.
- **Sai thứ tự:** mode `out-of-order`, seed 701, start
  `2026-12-21T14:42:00Z`, hai chu kỳ. Sáu reading của thời điểm 14:44
  được nhận trước và không gắn cờ; sáu reading của 14:43 nhận sau đều được
  gắn `is_out_of_order=true` và cũng là late. API sắp theo event_time;
  trang Lịch sử A-01 hiển thị 8,935 kW ở 14:43 với hai nhãn.
- **Load hữu hạn:** mode `load`, seed 703, 3 thiết bị, 10 chu kỳ, rate 5,
  start `2026-11-01T00:00:00Z`. Simulator báo 60 logical messages,
  60 publish attempts; sau khi xử lý, database có 60 reading của khoảng
  này, và có 6 alert khớp 6 reading power vượt ngưỡng seed. Do dùng thời
  gian lịch sử, cả 60 được đánh dấu late và out-of-order. Đây chỉ là một
  profile nhỏ, không chứng minh SLA, giới hạn tải hay độ bền lâu dài.
- **Offline/phục hồi:** mode `offline`, seed 704, năm chu kỳ, start lịch
  sử `2026-12-20T00:00:00Z`; chu kỳ thiết bị 60 giây. API quan sát
  14:49:12: A-02 offline, A-01 và B-01 online. Sau khi gửi lại, API lúc
  14:50:13 ghi cả ba online. Chrome headless mở mới trang Thiết bị ở hai
  thời điểm xác nhận A-02 lần lượt là Ngoại tuyến và Đang hoạt động.
  DB ghi A-01: 10, A-02: 4, B-01: 10 reading, khớp kịch bản.
  Thời gian đo lịch sử được chọn để không chồng dữ liệu; cả ba thiết bị
  báo dữ liệu cũ. Kiểm tra này mở trang mới khi quan sát hai trạng thái.
- **Polling trang Thiết bị:** trên cùng tổ hợp mã, Chrome headless với
  Playwright giữ một tab đang hiển thị tại `/devices`; B-01 ban đầu
  offline. Simulator gửi normal một chu kỳ, seed 813, start
  `2026-12-21T14:55:00Z` qua broker thật. Tab chuyển sang Đang hoạt động
  sau 14,566 giây tính từ trước lệnh phát, có request API thành công mới
  và không điều hướng/tải lại trang. Đây là một lần quan sát trang Thiết
  bị, không thay thế test polling của Tổng quan và Cảnh báo, hoặc kiểm
  thử bản tích hợp cuối.

Những kết quả này chưa kiểm tra toàn bộ chức năng Dashboard, chưa thay thế
CI hoặc nghiệm thu trên `main`, và phải được chạy lại khi Simulator P2 sửa
xong cùng các PR thành phần được tích hợp. Chưa có ngưỡng hiệu năng được duyệt.

# Kiểm thử tải

Tải được tạo bằng chế độ `load` của Simulator nên thư mục này không có mã riêng.

## Chạy lại trên stack Compose

Chỉ dùng database thử nghiệm: lệnh thêm dữ liệu lịch sử và cảnh báo vào database. Cần stack đang chạy và đã seed.

```powershell
python tools/scripts/dev.py simulator --mode load --cycles 500 --rate 50 --seed 11
```

Mỗi chu kỳ gửi 6 reading (3 thiết bị, 2 metric), tổng 3000 reading ở khoảng 50 message/giây.

## Kết quả đã ghi nhận

Một lần chạy ngày 25/12/2026 trên máy của agent (Linux, PostgreSQL 16, Mosquitto, **không qua Docker**): 3000/3000 reading trong khoảng 62 giây, 360 cảnh báo đúng bằng số reading vượt ngưỡng, `db_failures=0`. Xem [mvp-results.md](../../docs/testing/mvp-results.md).

Đây không phải SLA: chưa đo nhiều người dùng đồng thời, chưa đo tài nguyên database hay Worker, và lệnh Compose ở trên chưa được chạy với đúng tham số này.

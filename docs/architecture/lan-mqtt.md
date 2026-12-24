# Kết nối Simulator qua mạng nội bộ

Tài liệu này hướng dẫn thử nghiệm với PR Compose #57. Broker có hai cổng: 1883 chỉ công bố trên loopback của máy chủ cho cấu hình cũ, còn 8883 chỉ công bố trên địa chỉ LAN được chỉ định, dùng TLS và tài khoản giới hạn quyền gửi. Các container trong mạng Docker của dự án vẫn dùng listener 1883 không xác thực, vì vậy chỉ chạy trên máy chủ và mạng Docker tin cậy. Đây chưa phải cấu hình vận hành sản xuất.

## Chuẩn bị

1. Hai máy liên lạc được trong cùng mạng nội bộ. Máy chủ chạy Compose #57, máy gửi có Python và các phụ thuộc trong `src/simulator/requirements.txt`.
2. Xác định địa chỉ IP nội bộ cố định của máy chủ. Chứng chỉ server phải có Subject Alternative Name (SAN) đúng IP đó hoặc tên DNS được máy gửi sử dụng. Chỉ cấp quyền mở cổng LAN MQTT cho các máy cần thiết. Không mở cổng này ra Internet.
3. Tạo một thư mục bí mật ngoài repository, ví dụ `/secure/app05-lan`. Cấp quyền truy cập tối thiểu cho máy chủ và chỉ chia sẻ chứng chỉ CA cùng tài khoản cho máy gửi được phép. Không chia sẻ server.key.
4. Cấp chứng chỉ `server.crt` và khóa `server.key` do CA tin cậy ký, tương ứng SAN ở bước 2. Với demo có thể dùng CA tự ký riêng. Cần bảo vệ khóa riêng và xác thực CA qua kênh tin cậy. Khóa và chứng chỉ phải đọc được bởi tiến trình Mosquitto trong container. Trên Windows, quyền của thư mục bind từ ổ C: có thể khiến Mosquitto không đọc được khóa; kiểm tra bằng log và dùng thư mục Linux hoặc volume Docker được bảo vệ với quyền phù hợp. Không giải quyết bằng cách chạy broker dưới quyền root.
5. Tạo `passwords` bằng `mosquitto_passwd -c passwords campus-simulator` và nhập mật khẩu bằng lời nhắc. Không đưa mật khẩu vào lệnh, file theo dõi Git hoặc ảnh chụp màn hình.
6. Tạo file `acl` trong cùng thư mục với nội dung:

```text
user campus-simulator
topic write campus/v1/+/+/readings
```

Chỉ cấp quyền gửi dữ liệu; không cấp quyền đọc dữ liệu hoặc quản trị. Với MQTT 3.1.1, broker có thể xác nhận SUBSCRIBE nhưng không chuyển bản tin bị ACL chặn, vì vậy cần kiểm tra dữ liệu nhận được chứ không chỉ SUBACK. Tài khoản này có thể gửi cho mọi thiết bị trong phạm vi trên, chưa có phân quyền riêng theo tòa nhà.

## Chạy phía máy chủ

Chạy từ thư mục `infrastructure/docker` trên bản PR #57. Đặt `LAN_BIND_IP` thành IP LAN máy chủ, `LAN_MQTT_PORT` tùy chọn mặc định 8883 và `LAN_MQTT_SECRETS_DIR` thành đường dẫn tuyệt đối chứa bốn file. Không dùng địa chỉ `0.0.0.0`.

```text
docker compose --env-file ../../.env -f compose.yml -f compose.lan.yml config --services
docker compose --env-file ../../.env -f compose.yml -f compose.lan.yml up -d --build
```

Chạy seed theo hướng dẫn PR #57 trước khi phát dữ liệu. Chỉ dùng cơ sở dữ liệu thử nghiệm khi chạy kịch bản có reset dữ liệu. Không dùng cờ xóa volume trên dữ liệu cần giữ.

## Chạy phía máy gửi

Đặt `MQTT_HOST` đúng IP/tên DNS trong SAN, `MQTT_PORT=8883`, `MQTT_USERNAME=campus-simulator`, `MQTT_PASSWORD` và `MQTT_CA_CERT` là đường dẫn tới chứng chỉ CA trên máy gửi. Cấp mật khẩu qua môi trường bảo mật của máy gửi, không ghi vào Git.

```text
python -m src.simulator.simulator --mode normal --cycles 1 --seed 42
```

Máy gửi cần có registry trùng với database đã seed. Kiểm tra mã thiết bị, số phép đo mới trong database, phản hồi API và Dashboard. Xác nhận thêm rằng sai mật khẩu, sai CA, sai tên máy và truy cập ngoài topic được cấp đều bị từ chối. Thành công chỉ xác nhận được môi trường và revision đã thử.

Nếu mất LAN, Simulator hiện báo lỗi khi không phát được. Cấu hình này chưa lưu dữ liệu tại máy gửi để phát bù, chưa bảo vệ hoặc cấp quyền truy cập Dashboard từ máy khác, và chưa kiểm chứng Internet hoặc thiết bị thật.

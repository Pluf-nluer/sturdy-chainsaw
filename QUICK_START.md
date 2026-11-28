[Điều hướng tài liệu](NAVIGATION.md)

# Bắt đầu nhanh

Xem [phạm vi fuzcake hiện có](documents/FUZCAKE.md) trước khi khởi chạy: ví có mua đơn một shop và đấu giá bằng credit thử nghiệm; setup gọi importer sản phẩm/ảnh, tạo tám gói grading và năm auction showcase cuối 2027, không bịa lịch sử đơn/review. [Phạm vi backend](documents/BACKEND_DISTRIBUTION.md) phân biệt các phương thức và giới hạn.

Cài Docker Engine/Desktop với Compose v2, dùng Linux containers. Mở terminal tại root `fuzzy-pancake/`. Không cần Python/Node trên host để chạy bộ tích hợp Docker.

## Backend không seed dữ liệu mẫu

```powershell
.\scripts\devctl.cmd bootstrap
```

```bash
bash scripts/devctl.sh bootstrap
```

Bootstrap chạy API, Saleor, database/cache và worker/beat, không tạo persona hoặc credit fuzcake. Cấu hình phương thức thanh toán theo hợp đồng được chọn; không coi việc backend đã chạy là tiền thật đã được xác nhận.

## Profile fuzcake dựng sẵn

```powershell
.\scripts\devctl.cmd fuzcake-setup
```

```bash
bash scripts/devctl.sh fuzcake-setup
```

Đọc thông báo bản quyền/AGPL và cảnh báo dữ liệu/tài khoản đặc quyền; nhập `USE FUZCAKE SETUP`. Automation có thể truyền `--yes`. Thêm `--api-only` để chuẩn bị profile/dataset mà không mở Dashboard hoặc frontend; cờ này vẫn thực hiện các bước seed đã được xác nhận. Bộ tích hợp khởi chạy API, Saleor, Mailpit, worker/beat, Saleor Dashboard và giao diện builtin, rồi in một bảng URL theo cổng Docker thực tế. [SERVICE_URLS](documents/SERVICE_URLS.md) liệt kê đầy đủ cả process không có HTTP.

Customer mẫu: `john.atkinson@fuzcake.set`, password ở `BUILTIN_CUSTOMER_PASSWORD`. Seller mẫu: `rebecca.knight@fuzcake.set`, password ở `BUILTIN_SELLER_PASSWORD`. Admin nền tảng và staff Saleor có trường email/password riêng trong `.env.fuzcake`; không gửi file này vào chat/log. Customer đăng nhập trên marketplace; staff đăng nhập Dashboard.

Đã có API/dữ liệu thì dùng `frontend-builtin` để bật Dashboard và giao diện mà không seed lại. `urls` xem địa chỉ; `stop` dừng cả giao diện; `start` chạy lại runtime container có sẵn; `up` áp dụng source/env mới. `down` giữ volumes. `destroy --yes` xóa dữ liệu/runtime và không cần để nâng cấp.

Nâng cấp từ bộ cũ: giữ `.env`, các file cấu hình cũ và volumes, cập nhật source, chạy `fuzcake-setup`; init nhập cấu hình vào `.env.fuzcake` rồi lưu bản sao riêng trong `.local/config-migration`. Xem [BUILTIN_SETUP](documents/BUILTIN_SETUP.md) trước khi xử lý xung đột tài khoản.

[Điều hướng tài liệu](NAVIGATION.md)

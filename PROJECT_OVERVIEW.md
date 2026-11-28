[🧭 Điều hướng tài liệu](NAVIGATION.md)

# fuzzy-pancake

fuzzy-pancake là mã nguồn marketplace có thể tái sử dụng cho nhiều lĩnh vực. Tên hiển thị của từng triển khai do người vận hành đặt bằng `PLATFORM_NAME`. fuzcake là bản dựng sẵn cho lĩnh vực sưu tầm, gồm cấu hình, dữ liệu mẫu và frontend theo phiên bản, dùng chung backend. `bootstrap` khởi động backend mà không seed dữ liệu của bản dựng sẵn. Dữ liệu mẫu dùng thẻ sưu tầm để trải nghiệm mua bán, gian hàng, đấu giá, grading và lưu kho; cấu hình, nguồn dữ liệu và giới hạn từng workflow được mô tả tại [FUZCAKE](documents/FUZCAKE.md).

Tài liệu này giới thiệu mục đích và cách tiếp cận của dự án.
[QUICK_START](QUICK_START.md) hướng dẫn chạy môi trường; [NAVIGATION](NAVIGATION.md) là bản đồ tài liệu.

## Notification center

Customer, seller và admin có inbox riêng, danh mục thông báo, filter/sort và read state. Có follow shop,
product/auction; seller đăng tin công khai. Các nguồn đơn hàng, đấu giá/SCO và favorite phát thông báo qua
outbox/worker, độc lập với telemetry. [API và vận hành](documents/modules/NOTIFICATIONS.md).

## Dành cho ai?

- **Người mua:** khám phá sản phẩm, mua hàng, theo dõi giao dịch và quản lý các yêu cầu dịch vụ.
- **Người bán:** quản lý gian hàng, hàng hóa và phần giao dịch thuộc gian hàng.
- **Nhân sự nền tảng:** xét duyệt, xử lý nghiệp vụ, kho, grading và quản trị theo quyền.
- **Nhà phát triển:** tích hợp API và bổ sung nghiệp vụ theo module.

## Cách tiếp cận

Backend riêng của fuzzy-pancake dùng Python/Django và GraphQL. Saleor là commerce engine độc lập,
phụ trách catalog, checkout và order; các nghiệp vụ marketplace nằm trong fuzzy-pancake.
PostgreSQL lưu dữ liệu, Valkey/Celery hỗ trợ tác vụ nền. Docker Compose tổ chức môi trường phát triển.

API kiểm tra quyền và ownership ở server. Seller có năng lực mua hàng và quyền bổ sung theo gian hàng;
quyền admin không được suy ra chỉ từ giao diện. Các quy trình thanh toán, đấu giá và grading
cần trạng thái, bằng chứng và lịch sử xử lý rõ ràng.

## Đọc tiếp

- 🚀 [Chạy môi trường](QUICK_START.md)
- 🧭 [Kiến trúc và trách nhiệm module](documents/ARCHITECTURE.md)
- 📚 [Phạm vi chức năng](documents/FEATURE_CATALOG.md)
- 🛠️ [Cấu hình và phát triển](GUIDE.md)
- ⚖️ [Giấy phép](LICENSE_GUIDE.md)

Giới thiệu và hướng dẫn mô tả mục đích/quy ước của dự án, không chứng nhận tính năng đã được triển khai.
Đọc [BACKEND_DISTRIBUTION](documents/BACKEND_DISTRIBUTION.md) để chọn phạm vi backend và nguồn xác nhận của từng phương thức; hợp đồng module quy định input, quyền, trạng thái và giới hạn vận hành.

---

[🧭 Điều hướng tài liệu](NAVIGATION.md)

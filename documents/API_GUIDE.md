[🧭 Điều hướng](../NAVIGATION.md)

# 🚀 Calling the API

Lấy URL bằng `scripts/devctl.sh urls` hoặc `scripts\devctl.cmd urls`; API host port được Docker cấp phát. GraphQL ở `/graphql/`, IDE theo DEBUG hiệu lực; tunnel mode tắt IDE và debug. Không đưa Saleor app token vào client.

## Session và CSRF

1. GET `/auth/csrf/`, lưu cookie và csrfToken trả về.
2. POST GraphQL với cùng cookie jar, Content-Type application/json và header X-CSRFToken.
3. Sau login hoặc changePassword, lấy lại csrfToken vì Django có thể rotate CSRF secret; giữ session cookie mới từ response.
4. Với browser, gửi credentials cùng request. Dùng same-origin proxy cho frontend; API không tự cấp wildcard CORS.

```bash
curl -c cookies.txt "$API_URL/auth/csrf/"
# Copy csrfToken from the response into CSRF_TOKEN.
curl -b cookies.txt -c cookies.txt "$API_URL/graphql/" \
  -H 'Content-Type: application/json' -H "X-CSRFToken: $CSRF_TOKEN" \
  --data '{"query":"{ publicConfig { version username { minLength maxLength } usernamePresets } }"}'
```

API_URL là URL đã lấy từ devctl; không hardcode port cấp phát. Cookie jar chứa dữ liệu phiên, không commit vào repository. Không đưa password/token vào query URL hoặc log.

| Nhóm | Contract |
|---|---|
| Tài khoản / session / email / password | [ACCOUNTS](modules/ACCOUNTS.md) |
| Chuẩn bị checkout | [CHECKOUT_PREPARATION](modules/CHECKOUT_PREPARATION.md) |
| Sổ địa chỉ | [ADDRESS_BOOK](modules/ADDRESS_BOOK.md) |
| Hồ sơ người bán | [SELLER_ONBOARDING](modules/SELLER_ONBOARDING.md) |
| Bình luận và seller reply | [PRODUCT_COMMENTS](modules/PRODUCT_COMMENTS.md) |
| Ảnh đại diện gian hàng | [STORE_LOGOS](modules/STORE_LOGOS.md) |
| Báo cáo sản phẩm, bình luận, gian hàng | [VIOLATION_REPORTS](modules/VIOLATION_REPORTS.md) |
| Quản trị tài khoản | [ACCOUNT_ADMINISTRATION](modules/ACCOUNT_ADMINISTRATION.md) |
| Sản phẩm nổi bật | [PRODUCT_HIGHLIGHTS](modules/PRODUCT_HIGHLIGHTS.md) |
| Quản lý sản phẩm seller/admin | [PRODUCT_MANAGEMENT](modules/PRODUCT_MANAGEMENT.md) |
| Gian hàng và tìm kiếm shop | [STORES](modules/STORES.md) |
| Preset sản phẩm | [PRODUCT_PRESETS](PRODUCT_PRESETS.md) |
| Saleor staff/token/Dashboard | [SALEOR_INTEGRATION](SALEOR_INTEGRATION.md) |
| Giỏ hàng | [SHOPPING_CART](modules/SHOPPING_CART.md) |
| Danh sách yêu thích | [FAVORITES](modules/FAVORITES.md) |
| Test HTTPS bằng ngrok | [NGROK_GUIDE](NGROK_GUIDE.md) |
| Dữ liệu mẫu | [SAMPLE_DATA](SAMPLE_DATA.md) |
| Catalog Saleor | [CATALOG](modules/CATALOG.md) |
| Hoạt động và thống kê riêng theo tài khoản | [ACTIVITY](modules/ACTIVITY.md) |
| Kiến trúc API activity / SQLite riêng | [ACTIVITY_API_DESIGN](modules/ACTIVITY_API_DESIGN.md); cách dùng thực tế ở ACTIVITY |
| Cấu hình / preset | [CONFIGURATION](CONFIGURATION.md) |
| Lỗi / warning | [ERRORS](ERRORS.md) |

Schema introspection là contract tên field/kiểu. Có thể xuất SDL bằng Django/Graphene tooling để đối chiếu khi sửa API. Thay đổi input bắt buộc, enum hoặc nullability cần cân nhắc client đang sử dụng; mã lỗi ổn định không đổi nghĩa âm thầm.

## Service metadata

`serviceVersion` mặc định trả phiên bản ba số từ tệp VERSION được đóng gói cùng source. Nếu người vận hành đặt SERVICE_VERSION trong `.env`, backend dùng giá trị đó; để trống sẽ dùng VERSION, còn giá trị không có đủ ba số bị từ chối khi khởi động. Xem [VERSIONING](../VERSIONING.md) để biết ý nghĩa từng số và cách giữ các phiên bản đã có. Số này giúp nhận diện bản đang chạy, không cho biết có bao nhiêu chức năng đã nghiệm thu. `publicConfig.version` là POLICY_VERSION của định dạng cấu hình, không thay thế phiên bản source hoặc trạng thái nghiệp vụ.

## Complete contracts

[MODULE_REFERENCE](MODULE_REFERENCE.md) tập trung mọi module; bộ GraphQL reference ghi toàn bộ argument,
req/opt/default/type và selection ví dụ. [HTTP_API_REFERENCE](HTTP_API_REFERENCE.md) liệt kê endpoint ngoài
GraphQL. Schema Python và [SDL ứng dụng](graphql/schema.graphql) là nguồn contract, khác SDL Saleor pin.
Các thao tác đơn hàng có counterparty consent và private complaint theo [ORDER_GOVERNANCE](modules/ORDER_GOVERNANCE.md);
chuyển khoản giữ/điều kiện giải ngân theo [HELD_TRANSFERS](modules/HELD_TRANSFERS.md).

[🧭 Điều hướng](../NAVIGATION.md)

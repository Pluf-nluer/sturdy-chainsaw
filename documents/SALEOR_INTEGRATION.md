[Điều hướng tài liệu](../NAVIGATION.md)

# Tích hợp native Saleor

## Ranh giới và tài khoản

fuzzy-pancake gọi GraphQL native Saleor để đọc catalog, chuẩn bị checkout và tạo/quản lý order theo các hợp đồng module. Không ghi bảng Saleor qua ORM từ backend fuzzy-pancake. Job provisioning duy nhất chạy bên trong Saleor image được pin, có xác nhận builtin setup, để tạo apps và native staff. fuzzy-pancake CUSTOMER/SELLER/ADMIN là identity khác với staff Saleor Dashboard.

## Credential và quyền

| Credential | Chức năng |
|---|---|
| SALEOR_APP_TOKEN | App server cho catalog/product; không đưa browser |
| SALEOR_ORDERS_APP_TOKEN | App checkout/order/payment server |
| SALEOR_SHIPPING_APP_TOKEN | App chuẩn bị shipping độc lập |
| BUILTIN_SALEOR_ADMIN_EMAIL/PASSWORD | Native staff đăng nhập Dashboard, chỉ setup jobs nhận |

Các token mới raw dài 30 ký tự theo bản Saleor 3.23.44 được pin. App catalog cần manage_products/manage_channels/manage_product_types_and_attributes; app orders cần handle_checkouts/manage_orders/manage_channels/handle_payments; app shipping cần manage_shipping/manage_products/manage_channels. App đã cấu hình giữ nguyên; preflight kiểm identity/permissions. Reserved app/token mismatch không tự xoay credential hoặc thêm quyền tùy ý. Identifier/named token cũ được giữ để tái sử dụng app hiện có.

Job native staff dùng management command createsuperuser của Saleor 3.23.44 khi email chưa có và password qua validation; không gọi UserManager.create_superuser vì manager native không có hàm này. Command xử lý customer type và nhóm quyền native; script kiểm tra lại account sau command. Password chỉ truyền qua biến môi trường tạm thời, được khôi phục kể cả khi command lỗi, và stdout/stderr command được giữ nội bộ; account có sẵn phải active/staff/superuser và password đúng. Sai thì dừng, không promote hoặc reset. Init nhập email/password Saleor từ cấu hình local cũ vào .env.fuzcake; password không được in log.

## Channel, catalog và shipping

Builtin data importer dùng channel/currency đã chuẩn bị theo cấu hình, giữ các native binding và managed ownership. Phương án giao hàng công bố bởi seller được lưu/kiểm ở fuzzy-pancake, khác native checkout method. Shipping seeder lưu kho–channel, zone–channel rồi mới gắn kho–zone; tạo/kiểm method/channel price sau đó. Retry đọc trạng thái trước, không tự retry mutation có outcome chưa rõ. Giá reserved đã sửa được giữ và báo đối soát.

[CATALOG](modules/CATALOG.md), [PRODUCT_MANAGEMENT](modules/PRODUCT_MANAGEMENT.md), [CHECKOUT_PREPARATION](modules/CHECKOUT_PREPARATION.md), [ORDER_PLACEMENT](modules/ORDER_PLACEMENT.md), [SELLER_DELIVERY](modules/SELLER_DELIVERY.md) chứa chi tiết revision/idempotency/quyền và giới hạn.

## Dashboard và kiểm tra

Builtin setup bật Dashboard trên loopback và đồng bộ URL host thực tế; frontend-builtin cũng bật Dashboard cho stack có sẵn. /graphql/ của Dashboard proxy tới Saleor, không nhầm với fuzzy-pancake GraphQL. Không tự publish staff UI qua tunnel. URL/cổng/process và readiness ở [SERVICE_URLS](SERVICE_URLS.md).

Dùng saleor-check để đọc app/version/permissions; thêm --channels để kiểm channel. Source hợp đồng GraphQL native được pin trong fixtures và kiểm bằng SDL; mock/SDL không chứng minh mọi validation business trên server. [TESTING](../TESTING.md) ghi rõ live Docker/PowerShell nào đã hoặc chưa chạy.

[Điều hướng tài liệu](../NAVIGATION.md)

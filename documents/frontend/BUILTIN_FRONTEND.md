[Điều hướng tài liệu](../../NAVIGATION.md)

# Marketplace builtin

`frontend-builtin/` là bộ giao diện marketplace có sẵn của fuzzy-pancake, dùng React + Ant Design,
GraphQL và cookie session. Đây là thành phần tùy chọn: backend/Saleor vẫn hoạt động khi không build giao diện;
giao diện khác có thể sử dụng cùng API với quyền, session và CSRF tương ứng.

| Nội dung | Hướng dẫn chính thức |
|---|---|
| Docker, Vite, truy cập, proxy | [Khởi động](QUICK_START.md) |
| Trung tâm thông báo, follow và tin shop | [Notification center](../modules/NOTIFICATIONS.md) |
| Màn hình và quyền | [Màn hình marketplace](WORKBENCH.md) |
| Luồng sử dụng với dữ liệu active | [Luồng sử dụng](USAGE_FLOWS.md) |
| Cấu trúc API, schema và đồng bộ client | [Tổ chức API](API_ORGANIZATION.md) |
| Material Symbols, motion, browser controls | [Hệ thống giao diện](DESIGN_SYSTEM.md) |
| Dependency và thông báo giấy phép | [Dependencies](DEPENDENCIES.md) |
| Di chuyển cấu hình hiện có | [Migration](MIGRATION.md) |
| Tích hợp toàn nền tảng | [Builtin frontend](../BUILTIN_FRONTEND.md) |

Checkout tự lưu email tài khoản và dùng địa chỉ mặc định khi thông tin native còn thiếu. Sổ địa chỉ cho phép chọn default; bước review hiển thị ảnh/số lượng/giá sản phẩm và dùng luồng placement có đối soát. Trang chi tiết sản phẩm hiển thị gian hàng cùng tên công khai của người bán. Xem [Accounts](../modules/ACCOUNTS.md), [Checkout preparation](../modules/CHECKOUT_PREPARATION.md) và [Catalog](../modules/CATALOG.md) về quy tắc giữ dữ liệu đã chọn và quyền truy cập.

Toàn bộ tài liệu frontend nằm trong bộ tài liệu chính thức `documents/frontend/` và được gộp vào
`FUZZY_PANCAKE_DOCUMENTATION.md`; không còn bộ tài liệu độc lập trong thư mục mã giao diện.

Mã có copyright và giữ giấy phép AGPL-3.0-only đã có của dự án. Tên `frontend-builtin` biểu thị bộ mã giao diện
được cung cấp sẵn có giấy phép, không phải thay đổi mã AGPL thành mã độc quyền. Quyền tác giả thuộc các chủ thể
sở hữu tương ứng; [COPYRIGHT](../../frontend-builtin/COPYRIGHT) và [LICENSE](../../frontend-builtin/LICENSE)
là thông báo áp dụng. Không tự nhận quyền sở hữu thành phần upstream.

[Marketplace auctions, simulated payment và SCO](../modules/MARKETPLACE_AUCTIONS.md)

[Điều hướng tài liệu](../../NAVIGATION.md)

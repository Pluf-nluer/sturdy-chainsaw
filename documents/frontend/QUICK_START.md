[Điều hướng tài liệu](../../NAVIGATION.md)

# Dùng giao diện builtin

Chạy devctl builtin-setup theo [hướng dẫn tích hợp](../BUILTIN_SETUP.md). Lệnh in copyright/AGPL, cảnh báo credential/đặc quyền và yêu cầu USE BUILTIN SETUP trước khi tạo dữ liệu. Hai UI Dashboard và marketplace đều được bật, trừ --api-only.

Mở URL frontend-builtin trong bảng cuối. Customer mẫu customer001@example.test dùng BUILTIN_CUSTOMER_PASSWORD; seller demo_seller001@example.test dùng BUILTIN_SELLER_PASSWORD. Admin dùng cấu hình riêng. Saleor Dashboard dùng BUILTIN_SALEOR_ADMIN_EMAIL/PASSWORD; không dùng session fuzzy-pancake cho Saleor.

API/dữ liệu đã có thì dùng frontend-builtin, không seed lại. devctl urls đọc lại cổng thực tế; stop/down xử lý cả hai UI, start/restart chỉ runtime container có sẵn. Chi tiết màn hình: [WORKBENCH](WORKBENCH.md); kiến trúc/proxy: [BUILTIN_FRONTEND](BUILTIN_FRONTEND.md); toàn bộ dịch vụ: [SERVICE_URLS](../SERVICE_URLS.md).

[Điều hướng tài liệu](../../NAVIGATION.md)

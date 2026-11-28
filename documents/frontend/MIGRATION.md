[Điều hướng tài liệu](../../NAVIGATION.md)

# Nâng cấp sang builtin setup

Profile chuẩn hiện là `.env.fuzcake`. Init nhập `.env.builtin` cũ và chỉ archive riêng sau khi các file đích được khởi tạo thành công; xung đột cần đối soát, không reset credential. Lệnh chuẩn là `fuzcake-setup`, `builtin-setup` là alias. Persona fuzcake được tạo từ danh sách tên riêng; không tự chuyển Admin cũ thành persona hoặc xóa dữ liệu giao dịch cũ. Các đoạn dưới mô tả chuyển đổi kỹ thuật trước đây; khi khác luồng mới, dùng [FUZCAKE](../FUZCAKE.md).


Giữ nguyên env, database volumes, media, activity namespace và mọi password đang dùng trước khi thay source. Bộ mới dùng frontend-builtin/, compose.builtin.yaml, .env.builtin và lệnh builtin-setup. Không giữ hai bản source song song để chạy hai setup khác nhau.

1. Cập nhật đầy đủ source, không chép đè runtime env bằng template.
2. Chạy builtin-setup; thông báo giấy phép và đặc quyền được in trước xác nhận.
3. Init nhập cấu hình cũ, giữ canonical value đã có; archived files nằm riêng trong .local/config-migration sau khi đích hoàn tất.
4. Migration đổi role tài khoản sang CUSTOMER và requester kind tương ứng, giữ ID/password hash/FK/ownership/order.
5. Native staff Saleor được kiểm/tạo từ email/password đã nhập. Các app/token và native product/shipping bindings được dùng lại.
6. Cả Dashboard và marketplace được khởi chạy, bảng URL chỉ in một lần. Guest buying requests dùng gate cùng component với auctions/storage.

Old commands/aliases và active local config đã gỡ; không có luồng bootstrap thứ hai. Không cần destroy để đổi tên. Khi credential khác DB, phục hồi cấu hình khớp hoặc đối soát chủ động; setup không tự reset. Existing local admin chỉ được chuyển khỏi cờ local-only nếu là đúng profile admin đã xác minh; các local identity khác không tự thành tài khoản deployment.

Các endpoint/type business có tên lịch sử vẫn là hợp đồng kỹ thuật nếu không thuộc role chuẩn hóa; không đổi order/token/native ID chỉ vì đổi nhãn giao diện. Contract reference được xuất lại từ schema hiện hành. [BUILTIN_SETUP](../BUILTIN_SETUP.md) là hướng dẫn canonical; [SERVICE_URLS](../SERVICE_URLS.md) liệt kê đủ dịch vụ và job.

[Điều hướng tài liệu](../../NAVIGATION.md)

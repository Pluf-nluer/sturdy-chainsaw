[Điều hướng tài liệu](NAVIGATION.md)

# Điều hướng fuzzy-pancake

## Bắt đầu và vận hành

- [Quy tắc phiên bản dự án](VERSIONING.md)

| Mục đích | Tài liệu |
|---|---|
| Phạm vi backend và thanh toán | [BACKEND_DISTRIBUTION](documents/BACKEND_DISTRIBUTION.md) |
| Khởi chạy bộ tích hợp đầy đủ | [Builtin setup](documents/BUILTIN_SETUP.md) |
| Bắt đầu nhanh | [QUICK_START](QUICK_START.md) |
| Tất cả lệnh và vòng đời | [SCRIPTS](SCRIPTS.md) |
| Tất cả URL, cổng và process | [SERVICE_URLS](documents/SERVICE_URLS.md) |
| Tài khoản và dữ liệu mẫu | [SAMPLE_DATA](documents/SAMPLE_DATA.md) |
| Cấu hình, secret và nâng cấp | [CONFIGURATION](documents/CONFIGURATION.md) |
| Database, backup và destroy | [DATABASE_GUIDE](documents/DATABASE_GUIDE.md) |
| Chẩn đoán và khôi phục dịch vụ | [STARTUP_RECOVERY](STARTUP_RECOVERY.md) |

## Nền tảng và chức năng

[PROJECT_OVERVIEW](PROJECT_OVERVIEW.md) giải thích phạm vi; [ARCHITECTURE](documents/ARCHITECTURE.md) mô tả ranh giới hệ thống. [BUILTIN_FRONTEND](documents/BUILTIN_FRONTEND.md) giới thiệu giao diện đi kèm; [WORKBENCH](documents/frontend/WORKBENCH.md) mô tả màn hình/thao tác. [API_GUIDE](documents/API_GUIDE.md), [MODULE_REFERENCE](documents/MODULE_REFERENCE.md) và các reference GraphQL/HTTP chứa hợp đồng kỹ thuật. [SALEOR_INTEGRATION](documents/SALEOR_INTEGRATION.md) mô tả tích hợp native.

[FUZCAKE](documents/FUZCAKE.md) mô tả setup mới, frontend có phiên bản và giới hạn dữ liệu hiện có. [Xác minh email và khôi phục tài khoản](documents/modules/ACCOUNT_ACCESS.md) hướng dẫn mã email, đổi/reset mật khẩu và cấu hình SMTP. [Chính sách và đăng ký](documents/modules/LEGAL_POLICIES.md) hướng dẫn đọc, công bố và lưu đúng văn bản được chấp nhận. [Ví fuzcake](documents/modules/FUZCAKE_WALLET.md) mô tả số dư, nạp credit giả lập, biên nhận và phục hồi yêu cầu.

[DOCUMENTATION_INDEX](DOCUMENTATION_INDEX.md) liệt kê các hướng dẫn sản phẩm và hợp đồng module. [FUZZY_PANCAKE_DOCUMENTATION](FUZZY_PANCAKE_DOCUMENTATION.md) là bản gộp để tra cứu; khi thay đổi hành vi, cập nhật chương nguồn tương ứng.

## Khám phá và danh tính tài khoản

[Bộ sưu tập công khai mới](documents/frontend/PUBLIC_COLLECTION.md) mô tả sản phẩm, tìm kiếm, gian hàng và lịch sử tìm trên thiết bị. [Fuzcake account](documents/modules/PLATFORM_ACCOUNT_IDENTITY.md) giải thích danh tính email và ranh giới với quyền/đăng nhập dùng chung.

[Giỏ hàng theo tài khoản](documents/frontend/SHOPPING_BAG.md) hướng dẫn chọn biến thể, thêm/sửa/xóa, tổng tiền ước tính và kiểm tra sau khi mất phản hồi.

[Tìm kiếm nâng cao cho Customer](documents/frontend/CUSTOMER_SEARCH.md) mô tả từ khóa, giá, stock, location, người bán, sort và giữ điều kiện khi mở chi tiết.

## Quy tắc sử dụng

Tên chuẩn là **fuzcake setup**; lệnh chính là `fuzcake-setup`, `builtin-setup` là alias; cấu hình riêng là `.env.fuzcake`, giao diện chạy từ `frontend-builtin-vN/`. Tài khoản fuzzy-pancake có role CUSTOMER, SELLER hoặc ADMIN. Saleor Dashboard dùng tài khoản staff Saleor riêng. Giữ thông báo bản quyền/giấy phép theo [LICENSE_GUIDE](LICENSE_GUIDE.md); tên builtin không thay quyền và nghĩa vụ AGPL-3.0-only.


- [Platform order management for administrators](documents/modules/ADMIN_ORDERS.md)


## Dữ liệu tái sử dụng

- [Fuzcake Universe](fuzcake-data/DESCRIPTION.md): dữ liệu, thương hiệu, giấy phép và ghi công.

## Điều phối fuzcake Delivery

[fuzcake Delivery](documents/modules/FUZCAKE_DELIVERY.md) mô tả lịch lấy hàng, cấp mã/phí và điều phối riêng theo từng bên.

## Đánh giá sản phẩm sau mua

[Đánh giá sản phẩm sau mua](documents/modules/PRODUCT_REVIEWS.md) giải thích quyền đánh giá theo đơn, phản hồi seller, quản trị, báo cáo và thống kê.

## Mua hàng bằng credit fuzcake

[Mua hàng bằng credit fuzcake](documents/modules/WALLET_ORDER_PAYMENTS.md) hướng dẫn giữ credit theo đơn, đối soát, nhận hàng, hoàn và giải ngân.


## Nhắn tin riêng

[Hội thoại, tệp đính kèm và vòng đời media](documents/modules/DIRECT_MESSAGES.md).

## Media sản phẩm

[Upload, tham chiếu tệp và đóng gian hàng vĩnh viễn](documents/modules/PRODUCT_MEDIA.md).

## Sổ ví credit

[WALLET_STATEMENT](documents/modules/WALLET_STATEMENT.md) — giao dịch, khoản giữ, liên kết đơn/đấu giá/SCO và đối soát local.

## Hành trình GradeSubmit

[GRADESUBMIT](documents/modules/GRADESUBMIT.md) mô tả catalog 22 mốc, scope/preview, lịch sử chỉnh sửa, nhánh kết thúc và thao tác Admin trong profile fuzcake.

[Điều hướng tài liệu](NAVIGATION.md)

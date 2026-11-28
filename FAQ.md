[Điều hướng tài liệu](NAVIGATION.md)

# Câu hỏi thường gặp

## Dùng lệnh nào để chạy đầy đủ?

Dùng builtin-setup. Đây là luồng duy nhất tạo bộ tích hợp, account mẫu, native Saleor staff và hai UI. Bootstrap chỉ dựng backend; frontend-builtin bật hai UI cho stack đã có mà không seed. Xem [SCRIPTS](SCRIPTS.md).

## Tại sao login Dashboard khác marketplace?

Marketplace xác thực CUSTOMER/SELLER/ADMIN trong fuzzy-pancake. Dashboard xác thực native Saleor staff; password nằm ở trường Saleor riêng trong .env.fuzcake. Không copy app token vào browser hoặc dùng token làm password.

## Cổng/URL ở đâu?

Dùng urls, không đoán cổng. [SERVICE_URLS](documents/SERVICE_URLS.md) liệt kê đủ GraphQL/UI, health, SMTP, database/cache và worker/job không có HTTP. Job exit 0 là đã hoàn tất, không phải service bị tắt lỗi.

## Có mất dữ liệu khi đổi sang builtin không?

Init giữ canonical credential, nhập cấu hình cũ và lưu backup riêng; migration giữ ID và password hash. Dữ liệu không liên quan không bị xóa. Không cần destroy. Xung đột identity/password làm setup dừng để đối soát, không tự reset.

## Có thể xóa hoàn toàn môi trường không?

Destroy --yes xóa resource/runtime, cả backup nằm trong project; giữ source. Muốn giữ backup thì chuyển ra ngoài trước. Down giữ volumes, db-clear reset business data/queue/activity nhưng giữ media/config. Xem [DATABASE_GUIDE](documents/DATABASE_GUIDE.md).

## Builtin có còn điều kiện giấy phép không?

Có. Tên builtin không thay copyright/AGPL-3.0-only và notice bên thứ ba. Đọc [LICENSE_GUIDE](LICENSE_GUIDE.md). Không có proprietary grant mới hoặc quyền thương hiệu mặc nhiên.

## Account mẫu có tự verified/thanh toán/giao hàng không?

Không. Chúng dùng normal API/policy. Auction có payment mô phỏng được ghi rõ; grading/storage/receipt và native payment không bị giả thành sự kiện thật. Hợp đồng module ghi rõ nguồn và giới hạn.

[Điều hướng tài liệu](NAVIGATION.md)

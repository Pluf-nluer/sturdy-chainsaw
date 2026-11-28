[Điều hướng tài liệu](../../NAVIGATION.md)

# Cộng đồng công khai và đánh giá sản phẩm

## Phạm vi và quyền

API same-origin tại `/api/community/` sử dụng cổng POLICY_BUYING_REQUESTS_ENABLED. Guest đọc bài/bình luận/lịch sử đang được hiển thị. Tài khoản active tạo nội dung; chỉ tác giả chỉnh sửa bài hoặc bình luận của mình. Vai trò và display name lấy từ tài khoản trên server. Email, username và ID tài khoản không xuất hiện trong danh tính công khai. API không chuyển proposal riêng tư cũ thành bình luận.

Request ghi dùng session và CSRF chuẩn của Django; không đặt csrf_exempt. Response cộng đồng và review có Cache-Control private/no-store. Server khóa actor trước aggregate; unique reference chặn tạo trùng, revision chặn ghi đè thay đổi mới hơn. Khóa SQLite trong test không chứng minh khóa đồng thời trên PostgreSQL.

## Bài viết và bình luận

| Method và đường dẫn | Dữ liệu và kết quả |
|---|---|
| GET /api/community/ | page, search tối đa 200 ký tự, status OPEN/CLOSED và sort newest/oldest; trả items, total, page, pageSize=10 |
| POST /api/community/ | title tối đa 180 ký tự, body tối đa 10.000 ký tự, clientReference UUID; trả post, HTTP 201 khi mới tạo |
| GET /api/community/ID/ | post, 50 bình luận đầu, hasMoreComments và endComment; afterComment lấy trang tiếp theo |
| PATCH /api/community/ID/ | revision hiện tại và action edit với title/body, hoặc action close; bài đóng không mở lại hoặc chỉnh sửa |
| GET /api/community/ID/history/ | Tối đa 100 phiên bản bài mới nhất, gồm thời gian, nội dung và số phiên bản |
| POST /api/community/ID/comments/ | body tối đa 5.000 ký tự, clientReference UUID, parentId tùy chọn; parent phải thuộc đúng bài đang hiển thị |
| PATCH /api/community/ID/comments/COMMENT/ | revision hiện tại và body; chỉ tác giả, bài còn mở |
| GET /api/community/ID/comments/COMMENT/history/ | Tối đa 100 phiên bản bình luận mới nhất |

Gửi lại cùng clientReference và cùng nội dung tạo trả lại kết quả cũ; thay nội dung trả 409. Nội dung tạo ban đầu được đối chiếu với phiên bản 1, kể cả khi sau đó tác giả đã sửa. Chỉ thành công ở server mới làm UI xóa reference đang chờ. Giới hạn mỗi giờ mặc định 20 bài mới và 60 bình luận mới mỗi tài khoản; retry đúng reference không dùng thêm quota. Vượt giới hạn trả 429 cùng lời báo dễ hiểu.

Dữ liệu hidden hoặc tác giả inactive không được trả công khai; lịch sử không được dùng để đọc lại nội dung đã ẩn. UI có form tạo/sửa/đóng bài, lọc trong menu, phân trang, phản hồi và đọc lịch sử. Chưa có phần ghi chú bổ sung, GIF/sticker, báo cáo/moderation cho cây nội dung mới, liên kết nhắn tin từ avatar hoặc trình bày đầy đủ cây phản hồi hai cấp. Chưa có API duyệt toàn bộ lịch sử quá 100 phiên bản.

## Đánh giá một sản phẩm trong một lần mua

API review HTTP hiện có và GraphQL dùng chung [PRODUCT_REVIEWS](PRODUCT_REVIEWS.md). Hợp đồng này mô tả đầy đủ điều kiện receipt/hạn đánh giá, từng lần mua, bất biến sau gửi, seller phản hồi, Admin ẩn/hiện, báo cáo vi phạm, thống kê, phân quyền riêng, cấu hình và nâng cấp. GET `/api/purchases/ORDER/review-eligibility/` và GET/POST `/api/product-reviews/` giữ đường dẫn tương thích; không có PATCH sửa đánh giá. GIF/sticker và upload vào review không được mở từ các API này.

## Kiểm chứng và vận hành

Model và migration nằm trong apps.fuzcake; các API community/review dùng được ngoài chế độ fuzcake khi cổng tính năng tương ứng bật. Tên app không làm review thành dữ liệu thử nghiệm. Chỉ seed persona/credit có cổng FUZCAKE_ENABLED. Chạy migration trước khi mở API; giữ backup cả database và media theo loại dữ liệu. [FUZCAKE](../FUZCAKE.md) phân biệt phần đã có với các yêu cầu media, ví, fixtures và vận chuyển còn thiếu.

[Điều hướng tài liệu](../../NAVIGATION.md)

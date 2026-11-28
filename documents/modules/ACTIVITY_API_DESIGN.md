[🧭 Điều hướng](../../NAVIGATION.md)

# Activity API architecture decisions

Module activity được hiện thực theo nguyên tắc gọi API tường minh và SQLite riêng. [ACTIVITY](ACTIVITY.md) là hợp đồng vận hành duy nhất cho cấu hình, endpoint, payload và ví dụ gọi; tài liệu này ghi các lựa chọn kiến trúc.

- Giữ cùng Django backend và session/role hiện có, không phụ thuộc catalog/search/article/Saleor để ghi event.
- Chỉ POST /api/activity/events/ ghi event. Không ghi qua middleware, signal, query sản phẩm, tìm kiếm hoặc login. Response cache middleware chỉ đặt no-store, không ghi hoạt động.
- Cổng ghi, cổng xem, role allowlist và switch từng loại độc lập. Consent scope được xác định từ phiên bản mục đích và tập type bật; thay đổi scope cần đồng ý lại.
- SQLite alias activity có router riêng cho read/write/migration, scalar subject key, không FK xuyên database. Subject key gắn namespace, account ID và dateJoined server-owned để giảm rủi ro ID reuse/restore.
- Bản đầu dùng DELETE journal và IMMEDIATE write transaction với timeout hữu hạn. Không bật WAL, broker hoặc index engine; không mở rộng sang nhiều host chia sẻ file.
- API chỉ xác nhận đã lưu sau commit. Consent/quota/dedupe/event cùng file; rút consent và xóa lịch sử có transaction chung. Không có distributed transaction với identity database.
- Metric phản ánh event đã lưu, không chứng minh hoạt động vật lý đầy đủ. Thời lượng do client báo, không dùng cho thanh toán hoặc xác minh gian lận.
- Runtime file ở volume riêng, không public hoặc đóng gói trong source. API và worker maintenance cùng host được mount file; beat chỉ gửi task dọn retention, không đọc event.
- Bootstrap/init, backup và reset có thao tác activity riêng; backup tuần tự không phải snapshot đồng thời với identity database.

Hướng mở rộng phải bắt đầu từ nhu cầu/tải đo được; không thêm cơ chế realtime, queue offline bền vững, pipeline phân tích hoặc dịch vụ riêng chỉ để chuẩn bị trước.

Nguồn: [Django multi-database](https://docs.djangoproject.com/en/5.2/topics/db/multi-db/), [SQLite transactions](https://docs.djangoproject.com/en/5.2/ref/databases/#sqlite-notes).

[🧭 Điều hướng](../../NAVIGATION.md)

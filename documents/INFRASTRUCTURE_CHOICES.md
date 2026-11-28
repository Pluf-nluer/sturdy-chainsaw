[🧭 Điều hướng](../NAVIGATION.md)

# Search and messaging infrastructure

Lựa chọn hạ tầng dựa trên yêu cầu và phép đo. Catalog, quyền hiển thị, giá và tồn kho thuộc Saleor; các dữ liệu nghiệp vụ local dùng Django ORM/PostgreSQL. Celery của fuzzy-pancake dùng broker URL cấu hình trong `.env`/Compose; cấu hình broker của Saleor được quản lý riêng.

## Search engine

Elasticsearch thích hợp khi cần tìm kiếm relevance phức tạp, fuzzy search, analyzer/ngôn ngữ, facet hoặc tải truy vấn mà cơ chế tìm kiếm hiện có không đáp ứng được theo benchmark. Tốc độ không được suy ra chỉ từ tên công nghệ. Đo độ trễ, thông lượng, dữ liệu, chất lượng kết quả và chi phí tài nguyên trước khi đưa thêm một search cluster vào kiến trúc.

Search index phải là dữ liệu dẫn xuất có thể dựng lại. Nguồn sự thật vẫn là Saleor/PostgreSQL; đồng bộ cần xử lý cập nhật/xóa, reindex, retry và mức độ trễ chấp nhận được. Kết quả tìm kiếm phải tôn trọng channel, quyền hiển thị và dữ liệu nhạy cảm. Không dùng giá/tồn cũ trong index để quyết định thanh toán hoặc nhận đơn.

Kiểm tra giấy phép đúng phiên bản và artifact được phân phối, gồm image/binary và plugin. Không suy ra rằng giấy phép một phần source đồng nghĩa mọi distribution dùng cùng giấy phép. Tham khảo [Elastic licensing FAQ](https://www.elastic.co/pricing/faq/licensing).

## Message broker và chat

RabbitMQ là lựa chọn cho task/event khi cần routing, fan-out, acknowledge, retry/dead-letter hoặc cô lập worker với yêu cầu vận hành rõ. Cần xác định delivery semantics, xử lý lặp, ordering, backoff, outbox/transaction và phục hồi. Không hứa exactly-once chỉ bằng việc thêm broker.

| Trách nhiệm | Thành phần phù hợp |
|---|---|
| Lưu hội thoại/tin nhắn và quyền truy cập lâu dài | Database/ORM của module hội thoại |
| Gửi task hoặc event cho worker xử lý | Message broker và consumer |
| Đẩy cập nhật realtime tới client | Transport như WebSocket/SSE theo thiết kế API |
| Xác thực, phân quyền hội thoại | Backend ứng dụng |

RabbitMQ không thay thế lịch sử chat hoặc tự cung cấp giao diện chat. Celery hỗ trợ broker RabbitMQ và Redis; việc chuyển broker cần kiểm tra đúng phiên bản Celery, vận hành queue và khả năng tương thích. Không tự đổi broker của Saleor khi đổi broker cxtra. Tham khảo [Celery brokers](https://docs.celeryq.dev/en/stable/getting-started/backends-and-brokers/).

Các điều kiện quyết định được ghi trong bộ nguyên tắc phát triển riêng. Tài liệu này là quy tắc lựa chọn, không phải khai báo rằng Elasticsearch/RabbitMQ đã được cài hoặc tích hợp. Compose chỉ nên bổ sung dependency khi có yêu cầu thực tế cùng cấu hình env, image pin, healthcheck, tài nguyên và hướng dẫn vận hành tương ứng.

[🧭 Điều hướng](../NAVIGATION.md)

[🧭 Điều hướng tài liệu](../NAVIGATION.md)

# Feature catalog

Danh mục mô tả phạm vi nghiệp vụ và nơi chịu trách nhiệm trong kiến trúc cxtra.
Danh mục không thể hiện trạng thái triển khai. Nguồn chi tiết ở
[SOURCE_REQUIREMENTS](references/SOURCE_REQUIREMENTS.md).

Module Notifications: [Notification center](modules/NOTIFICATIONS.md), gồm catalog/filter/sort,
private inbox, follow, preference và tin shop. Không đổi số ID trong danh mục nguồn gốc.

| ID | Module nguồn | Chức năng | Namespace |
|---|---|---|---|
| F001 | Registration | Đăng ký bằng email | `accounts` |
| F002 | Registration | Đăng ký bằng số điện thoại | `accounts` |
| F003 | Registration | Đăng ký bằng Google | `accounts` |
| F004 | Registration | Đăng ký bằng Facebook | `accounts` |
| F005 | Authentication | Đăng nhập vào tài khoản | `accounts` |
| F006 | Authentication | Đăng xuất tài khoản | `accounts` |
| F007 | Authentication | Đăng nhập bằng Google hoặc Facebook trên tài khoản đã liên kết | `accounts` |
| F008 | Seller Onboarding | Đăng ký trở thành người bán | `stores` |
| F009 | Seller Onboarding | Theo dõi kết quả đăng ký người bán | `stores` |
| F010 | Contact Verification | Xác thực email đã đăng ký | `accounts` |
| F011 | Contact Verification | Xác thực số điện thoại đã đăng ký | `accounts` |
| F012 | Password Recovery | Khôi phục mật khẩu | `accounts` |
| F013 | Login & Recovery Settings | Xem các phương thức đăng nhập đã liên kết | `accounts` |
| F014 | Login & Recovery Settings | Liên kết hoặc hủy liên kết phương thức đăng nhập | `accounts` |
| F015 | Login & Recovery Settings | Đổi mật khẩu khi đang đăng nhập | `accounts` |
| F016 | Profile Management | Cập nhật thông tin cá nhân | `accounts` |
| F017 | Address Book | Xem danh sách địa chỉ đã lưu | `accounts` |
| F018 | Address Book | Thêm địa chỉ nhận hàng | `accounts` |
| F019 | Address Book | Chỉnh sửa địa chỉ nhận hàng | `accounts` |
| F020 | Address Book | Xóa địa chỉ nhận hàng | `accounts` |
| F021 | Product Browsing | Xem danh sách sản phẩm | `catalog` |
| F022 | Product Browsing | Xem chi tiết sản phẩm | `catalog` |
| F023 | Product Browsing | Tìm kiếm sản phẩm | `catalog` |
| F024 | Product Highlights | Khám phá sản phẩm nổi bật | `catalog` |
| F025 | Store Browsing | Tìm kiếm người bán / gian hàng | `stores` |
| F026 | Store Browsing | Xem thông tin gian hàng | `stores` |
| F027 | Favorites | Quản lý danh sách sản phẩm yêu thích | `catalog` |
| F028 | Ratings & Reputation | Đánh giá người bán sau giao dịch | `catalog` |
| F029 | Ratings & Reputation | Xem đánh giá | `catalog` |
| F030 | Ratings & Reputation | Người bán phản hồi đánh giá | `catalog` |
| F031 | Shopping Cart | Quản lý giỏ hàng | `commerce` |
| F032 | Shopping Cart | Thêm sản phẩm vào giỏ hàng | `commerce` |
| F033 | Order Placement | Tạo đơn đặt mua | `commerce` |
| F034 | Order Tracking & History | Xem danh sách đơn hàng của mình | `commerce` |
| F035 | Order Tracking & History | Xác nhận đã nhận hàng | `commerce` |
| F036 | Order Cancellation | Hủy đơn hàng | `commerce` |
| F037 | Seller Order Fulfilment | Tiếp nhận và xử lý đơn bán | `commerce` |
| F038 | Seller Order Fulfilment | Người bán hủy đơn hàng | `commerce` |
| F039 | Checkout Payment Methods | Thanh toán khi nhận hàng | `payments` |
| F040 | Checkout Payment Methods | Thanh toán trực tuyến | `payments` |
| F041 | Checkout Payment Methods | Thanh toán nghĩa vụ đơn đấu giá | `payments` |
| F042 | Checkout Payment Methods | Tra cứu kết quả và giải tỏa khoản bảo đảm đấu giá | `payments` |
| F043 | Payment Status | Xem tình trạng thanh toán và lịch sử giao dịch | `payments` |
| F044 | Customer Shipment Visibility | Theo dõi trạng thái giao hàng của đơn mua | `fulfilment` |
| F045 | Storefront Profile | Cập nhật tên, ảnh, mô tả và chính sách gian hàng | `stores` |
| F046 | Storefront Profile | Thiết lập trạng thái tạm nghỉ bán | `stores` |
| F047 | Buying Request Publishing | Xem danh sách phản hồi từ người bán | `buying_requests` |
| F048 | Auction Discovery | Xem danh sách phiên đấu giá | `auctions` |
| F049 | Auction Discovery | Theo dõi phiên đấu giá | `auctions` |
| F050 | Auction Discovery | Xem chi tiết phiên đấu giá | `auctions` |
| F051 | Bidding | Đặt giá đấu | `auctions` |
| F052 | Bidding | Đăng ký tham gia phiên đấu giá và xác lập khoản bảo đảm | `auctions` |
| F053 | Bidding | Đăng ký hạn mức đấu giá dự kiến | `auctions` |
| F054 | Bidding | Xem trạng thái và nghĩa vụ bảo đảm đấu giá | `auctions` |
| F055 | Auction Creation & Configuration | Tạo và cấu hình phiên đấu giá | `auctions` |
| F056 | Auction Creation & Configuration | Chỉnh sửa phiên đấu giá trước khi khóa cấu hình | `auctions` |
| F057 | Auction Creation & Configuration | Kết thúc hoặc hủy phiên đấu giá khi được phép | `auctions` |
| F058 | Auction Closure | Theo dõi và xử lý trường hợp người thắng không hoàn tất thanh toán | `auctions` |
| F059 | Auction Closure | Xem kết quả kết thúc phiên đấu giá | `auctions` |
| F060 | Auction Closure | Đề nghị chuyển quyền mua theo Second Chance Offer (SCO) | `auctions` |
| F061 | Auction Closure | Phản hồi đề nghị mua Second Chance Offer | `auctions` |
| F062 | Auction Closure | Xem tiến độ hoàn tất giao dịch sau đấu giá | `auctions` |
| F063 | Auction Moderation & Disputes | Xem danh sách phiên đấu giá toàn nền tảng | `auctions` |
| F064 | Auction Moderation & Disputes | Tạm dừng hoặc gỡ phiên đấu giá vi phạm | `auctions` |
| F065 | Auction Moderation & Disputes | Admin duyệt phiên đấu giá | `auctions` |
| F066 | Auction Moderation & Disputes | Xét duyệt yêu cầu rút giá đấu | `auctions` |
| F067 | Bid Controls | Xem lịch sử đặt giá của chính mình | `auctions` |
| F068 | Card Condition Assessment | Đánh giá tình trạng thẻ qua ảnh | `grading_ai` |
| F069 | Grade Prediction | Dự đoán điểm grading từ ảnh hai mặt thẻ | `grading_ai` |
| F070 | Grade Prediction | Xem lại các lần dự đoán điểm grading của thẻ | `grading_ai` |
| F071 | Grade Prediction | Lưu kết quả dự đoán vào hồ sơ thẻ | `grading_ai` |
| F072 | Submission Registration | Tạo và gửi yêu cầu grading qua nền tảng trung gian | `grading` |
| F073 | Submission Registration | Xem tiến độ xử lý yêu cầu grading | `grading` |
| F074 | Submission Registration | Hủy yêu cầu grading của mình | `grading` |
| F075 | Submission Registration | Xem chi tiết yêu cầu grading đã gửi | `grading` |
| F076 | Submission Registration | Xác nhận thông tin thẻ sau khi kho tiếp nhận | `grading` |
| F077 | Submission Administration | Tiếp nhận và xử lý hồ sơ grading | `grading` |
| F078 | Grading Fulfilment | Theo dõi trạng thái lô hàng quốc tế | `grading` |
| F079 | Grading Fulfilment | Lập lô và gửi thẻ đến tổ chức grading | `grading` |
| F080 | Grading Fulfilment | Tiếp nhận và xử lý yêu cầu về thẻ grading bị chậm hoặc thất lạc | `grading` |
| F081 | Grading Fulfilment | Tiếp nhận kết quả và thẻ grading từ tổ chức chấm điểm | `grading` |
| F082 | Grading Fulfilment | Xem danh sách lô grading và hồ sơ liên kết | `grading` |
| F083 | Post-Grading Choices | Yêu cầu trả thẻ về quốc gia người dùng | `grading` |
| F084 | Post-Grading Choices | Yêu cầu đăng bán ngay trên nền tảng | `grading` |
| F085 | Post-Grading Choices | Xem điểm grading và tra cứu chứng nhận chính thức | `grading` |
| F086 | Post-Grading Choices | Xác nhận kết quả grading và chọn phương án xử lý thẻ | `grading` |
| F087 | Grading Service Guide | So sánh gói dịch vụ và mức phí theo tổ chức grading | `grading` |
| F088 | Storage Retention | Yêu cầu gia hạn lưu kho hoặc rút thẻ | `warehouse` |
| F089 | Storage Retention | Xem thẻ đang lưu kho và chi phí lưu giữ | `warehouse` |
| F090 | Customer Conversations | Bình luận sản phẩm | `conversations` |
| F091 | Customer Conversations | Chặn hoặc báo cáo cuộc trò chuyện không phù hợp | `conversations` |
| F092 | Seller Conversations | Trả lời bình luận của người mua | `conversations` |
| F093 | Seller Conversations | Báo cáo tin nhắn đáng ngờ | `conversations` |
| F094 | User Reporting | Báo cáo người dùng vi phạm | `moderation` |
| F095 | Violation Handling | Tiếp nhận và xử lý báo cáo vi phạm | `moderation` |
| F096 | Comment Moderation | Ẩn hoặc xóa bình luận vi phạm | `conversations` |
| F097 | Fraud Reporting | Báo cáo sản phẩm nghi giả hoặc chứng chỉ nghi giả | `moderation` |
| F098 | User Account Administration | Tra cứu và xem hồ sơ người dùng | `accounts` |
| F099 | User Account Administration | Admin kiểm duyệt hồ sơ xác thực định danh | `accounts` |
| F100 | User Account Administration | Khóa và mở khóa tài khoản người dùng | `accounts` |
| F101 | Revenue Overview | Xem tổng quan doanh thu và đơn hàng | `reporting` |
| F102 | Seller Sales Dashboard | Xem doanh thu, số đơn, số lượng bán theo thời gian | `reporting` |

## Quy tắc bổ sung phạm vi

- Bài tìm mua cần xác định đầy đủ thao tác tạo bài, phản hồi và quyền xem, ngoài chức năng xem phản hồi.
- CRUD sản phẩm phải giới hạn theo shop và đối chiếu Saleor catalog/variant/stock.
- Payment, cancellation, refund và dispute cần state machine cùng điều kiện nghiệp vụ rõ ràng.
- Mỗi operation có actor, quyền dữ liệu, lỗi và cơ chế gửi lại theo hợp đồng module.
- Bảng này mô tả phạm vi chức năng và module chịu trách nhiệm; không dùng số lượng ID làm mức sẵn sàng vận hành.

---

## Order responsibilities and cross-cutting contracts

Các chức năng theo dõi/xử lý đơn customer/seller, hủy đơn và thanh toán dùng
[ORDER_GOVERNANCE](modules/ORDER_GOVERNANCE.md), [SELLER_ORDERS](modules/SELLER_ORDERS.md),
[ORDER_CANCELLATIONS](modules/ORDER_CANCELLATIONS.md) và [HELD_TRANSFERS](modules/HELD_TRANSFERS.md).
Khiếu nại có scope riêng từng seller slice; trạng thái prepare/handover tự suy từ hành động đã lưu;
manual custody không đồng nghĩa ngân hàng giữ hạn mức. [MODULE_REFERENCE](MODULE_REFERENCE.md) nối các
namespace với contract, không thay đổi danh mục yêu cầu nguồn 102 chức năng.

## GradeSubmit backend

[GradeSubmit](modules/GRADESUBMIT.md) quản lý 22 mốc theo hồ sơ/thẻ/lô/kiện, preview affected set, lịch sử kiểm lại, Admin owner actions trong namespace fuzcake và ba nhánh trả thẻ/đăng bán/lưu kho. Source workflows giữ authority; draft khác public observation, delivered khác owner confirmation. API đọc/ghi có hợp đồng riêng; giao diện mới cần triển khai trên các API này.

[🧭 Điều hướng tài liệu](../NAVIGATION.md)

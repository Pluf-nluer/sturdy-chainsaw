[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Source feature requirements

Nội dung yêu cầu do chủ dự án cung cấp. Tên TCG trong nội dung dưới đây là tên của tài liệu nguồn.
[Bản gốc nguyên byte](ORIGINAL_FEATURE_REQUIREMENTS.txt) được lưu để đối chiếu.

---

Tiêu chí lựa chọn: Theo trạng thái: Thực hiện = Đã tích; FE = Không lọc; BE = Không lọc; kết hợp: khớp tất cả điều kiện

# Identity & Access Context — Định danh và truy cập

## Account Registration & Authentication — Đăng ký và xác thực tài khoản

### Module: Registration

- **Đăng ký bằng email**
  - Mô tả: Người dùng tạo tài khoản bằng địa chỉ email và chấp thuận điều khoản sử dụng/chính sách bảo mật trong quá trình đăng ký. Không yêu cầu xác thực email để hoàn tất đăng ký; email được ghi nhận ở trạng thái chưa xác thực. Người dùng có thể xác thực sau khi tạo tài khoản qua chức năng “Xác thực email đã đăng ký” ở Module: Contact Verification.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng ký bằng số điện thoại**
  - Mô tả: Người dùng tạo tài khoản bằng số điện thoại và chấp thuận điều khoản sử dụng/chính sách bảo mật trong quá trình đăng ký. Không yêu cầu xác thực số điện thoại để hoàn tất đăng ký; số điện thoại được ghi nhận ở trạng thái chưa xác thực. Người dùng có thể xác thực sau khi tạo tài khoản qua chức năng “Xác thực số điện thoại đã đăng ký” ở Module: Contact Verification.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng ký bằng Google**
  - Mô tả: Người dùng tạo tài khoản qua Google; xác nhận đồng ý điều khoản/chính sách trong luồng tạo tài khoản.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng ký bằng Facebook**
  - Mô tả: Người dùng tạo tài khoản qua Facebook; xác nhận đồng ý điều khoản/chính sách trong luồng tạo tài khoản.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Authentication

- **Đăng nhập vào tài khoản**
  - Mô tả: Người dùng đăng nhập bằng phương thức đã đăng ký. Việc chưa xác thực email/số điện thoại không tự động tạo thêm bước xác thực thông tin liên hệ ở thời điểm đăng ký hoặc đăng nhập; các yêu cầu xác minh bảo mật bổ sung (nếu có theo chính sách) thuộc luồng đăng nhập và không thay thế chức năng xác thực thông tin liên hệ sau đăng ký.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng xuất tài khoản**
  - Mô tả: Người dùng thực hiện truy cập hay công bố theo quyền hiện có đối với “đăng xuất tài khoản”. Phạm vi giới hạn trong Authentication; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng nhập bằng Google hoặc Facebook trên tài khoản đã liên kết**
  - Mô tả: Người dùng thực hiện truy cập hay công bố theo quyền hiện có đối với “đăng nhập bằng Google hoặc Facebook trên tài khoản đã liên kết”. Phạm vi giới hạn trong Authentication; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Seller Onboarding

- **Đăng ký trở thành người bán**
  - Mô tả: Gửi hồ sơ xin quyền bán hàng; nhập thông tin và thực hiện định danh trong quy trình xét duyệt người bán.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Theo dõi kết quả đăng ký người bán**
  - Mô tả: Người nộp hồ sơ xem trạng thái xét duyệt, lý do chưa được chấp thuận và yêu cầu bổ sung (nếu có); không thực hiện tác vụ duyệt hồ sơ.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Account Recovery & Security — Khôi phục và bảo mật tài khoản

### Module: Contact Verification — Xác thực thông tin liên hệ sau đăng ký

- **Xác thực email đã đăng ký**
  - Mô tả: Chủ tài khoản chủ động yêu cầu xác thực địa chỉ email đã gắn với tài khoản sau khi đăng ký; hệ thống gửi phương thức xác nhận đến email đó, kiểm tra bằng chứng xác thực và cập nhật trạng thái email thành đã xác thực khi hợp lệ. Có thể thực hiện từ phần thiết lập tài khoản; không tạo tài khoản mới và không thuộc luồng đăng ký.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xác thực số điện thoại đã đăng ký**
  - Mô tả: Chủ tài khoản chủ động yêu cầu xác thực số điện thoại đã gắn với tài khoản sau khi đăng ký; hệ thống gửi phương thức xác nhận đến số điện thoại đó, kiểm tra bằng chứng xác thực và cập nhật trạng thái số điện thoại thành đã xác thực khi hợp lệ. Có thể thực hiện từ phần thiết lập tài khoản; không tạo tài khoản mới và không thuộc luồng đăng ký.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Password Recovery

- **Khôi phục mật khẩu**
  - Mô tả: Khởi tạo yêu cầu, xác minh quyền sở hữu tài khoản và thiết lập mật khẩu mới trong một quy trình liên tục.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Login & Recovery Settings — Thiết lập đăng nhập và khôi phục tài khoản

- **Xem các phương thức đăng nhập đã liên kết**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem các phương thức đăng nhập đã liên kết”. Phạm vi giới hạn trong Login & Recovery Settings – Thiết lập đăng nhập và khôi phục tài khoản; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Liên kết hoặc hủy liên kết phương thức đăng nhập**
  - Mô tả: Người dùng khởi tạo trao đổi với đối tượng liên quan đối với “liên kết hoặc hủy liên kết phương thức đăng nhập”. Phạm vi giới hạn trong Login & Recovery Settings – Thiết lập đăng nhập và khôi phục tài khoản; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đổi mật khẩu khi đang đăng nhập**
  - Mô tả: Chủ tài khoản thay đổi mật khẩu hiện tại khi còn truy cập được tài khoản, với kiểm tra bảo mật phù hợp; khác khôi phục mật khẩu khi mất quyền truy cập.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Personal Account — Tài khoản cá nhân

### Module: Profile Management — Quản lý hồ sơ cá nhân

- **Cập nhật thông tin cá nhân**
  - Mô tả: Người dùng điều chỉnh thông tin hoặc trạng thái đối với “cập nhật thông tin cá nhân”. Phạm vi giới hạn trong Profile Management – Quản lý hồ sơ cá nhân; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem thông tin cá nhân.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Address Book — Sổ địa chỉ

- **Xem danh sách địa chỉ đã lưu**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem danh sách địa chỉ đã lưu”. Phạm vi giới hạn trong Address Book – Sổ địa chỉ; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Chọn địa chỉ mặc định.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Thêm địa chỉ nhận hàng**
  - Mô tả: Người dùng tạo mục dữ liệu mới đối với “thêm địa chỉ nhận hàng”. Phạm vi giới hạn trong Address Book – Sổ địa chỉ; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Chỉnh sửa địa chỉ nhận hàng**
  - Mô tả: Người dùng cập nhật nội dung đã có đối với “chỉnh sửa địa chỉ nhận hàng”. Phạm vi giới hạn trong Address Book – Sổ địa chỉ; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xóa địa chỉ nhận hàng**
  - Mô tả: Người dùng loại bỏ mục đã chọn đối với “xóa địa chỉ nhận hàng”. Phạm vi giới hạn trong Address Book – Sổ địa chỉ; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Product Catalog & Discovery Context — Danh mục và khám phá sản phẩm

## Product Discovery — Khám phá sản phẩm

### Module: Product Browsing

- **Xem danh sách sản phẩm**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem danh sách sản phẩm”. Phạm vi giới hạn trong Product Browsing; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Sắp xếp danh sách sản phẩm; Lọc danh sách sản phẩm.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem chi tiết sản phẩm**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem chi tiết sản phẩm”. Phạm vi giới hạn trong Product Browsing; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Tìm kiếm sản phẩm**
  - Mô tả: Người dùng tìm kết quả phù hợp đối với “tìm kiếm sản phẩm”. Phạm vi giới hạn trong Product Browsing; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Product Highlights

- **Khám phá sản phẩm nổi bật**
  - Mô tả: Xem các tập hợp như bán chạy, mới nhất, gợi ý và được xem nhiều; mỗi tập hợp là bộ lọc/kiểu hiển thị của một chức năng khám phá.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Store Discovery — Khám phá gian hàng

### Module: Store Browsing

- **Tìm kiếm người bán / gian hàng**
  - Mô tả: Người dùng tìm kết quả phù hợp đối với “tìm kiếm người bán / gian hàng”. Phạm vi giới hạn trong Store Browsing; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem sản phẩm của gian hàng; Xem chính sách mua bán và thông tin xác minh của gian hàng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem thông tin gian hàng**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem thông tin gian hàng”. Phạm vi giới hạn trong Store Browsing; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Product Engagement — Quan tâm và đánh giá sản phẩm

### Module: Favorites

- **Quản lý danh sách sản phẩm yêu thích**
  - Mô tả: Xem danh sách, lưu hoặc bỏ lưu sản phẩm; danh sách được cập nhật theo các thao tác.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Ratings & Reputation

- **Đánh giá người bán sau giao dịch**
  - Mô tả: Người dùng ghi nhận đánh giá hoặc phản hồi có nội dung đối với “đánh giá người bán sau giao dịch”. Phạm vi giới hạn trong Ratings & Reputation; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem thống kê uy tín.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem đánh giá**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem đánh giá”. Phạm vi giới hạn trong Ratings & Reputation; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Người bán phản hồi đánh giá**
  - Mô tả: Người dùng thực hiện công việc và ghi nhận kết quả đối với “người bán phản hồi đánh giá”. Phạm vi giới hạn trong Ratings & Reputation; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Shopping & Orders Context — Mua sắm và đơn hàng

## Cart & Checkout — Giỏ hàng và đặt mua

### Module: Shopping Cart — Giỏ hàng

- **Quản lý giỏ hàng**
  - Mô tả: Xem và điều chỉnh số lượng, xóa mục hàng; hệ thống cập nhật tồn khả dụng, giá, phí và tạm tính trong giỏ.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Thêm sản phẩm vào giỏ hàng**
  - Mô tả: Người dùng tạo mục dữ liệu mới đối với “thêm sản phẩm vào giỏ hàng”. Phạm vi giới hạn trong Shopping Cart – Giỏ hàng; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Order Placement

- **Tạo đơn đặt mua**
  - Mô tả: Từ giỏ hàng hoặc trực tiếp từ tin đăng mà không cần thêm vào giỏ (mua ngay), xác nhận người nhận, địa chỉ, vận chuyển và tổng tiền trước khi đặt đơn; cả hai lối vào dùng chung nghiệp vụ tạo đơn.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Customer Order Management — Quản lý đơn hàng của người mua

### Module: Order Tracking & History

- **Xem danh sách đơn hàng của mình**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem danh sách đơn hàng của mình”. Phạm vi giới hạn trong Order Tracking & History; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem chi tiết đơn hàng; Theo dõi trạng thái đơn hàng; Lọc lịch sử theo trạng thái và thời gian.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xác nhận đã nhận hàng**
  - Mô tả: Người dùng thực hiện công việc và ghi nhận kết quả đối với “xác nhận đã nhận hàng”. Phạm vi giới hạn trong Order Tracking & History; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Order Cancellation

- **Hủy đơn hàng**
  - Mô tả: Người dùng chấm dứt đối tượng hoặc yêu cầu theo điều kiện áp dụng đối với “hủy đơn hàng”. Phạm vi giới hạn trong Order Cancellation; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem điều kiện hủy đơn hàng; Theo dõi kết quả yêu cầu hủy.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Seller Order Operations — Xử lý đơn hàng của người bán

### Module: Seller Order Fulfilment — Xử lý đơn hàng của người bán

- **Tiếp nhận và xử lý đơn bán**
  - Mô tả: Người bán tiếp nhận đối tượng vào quy trình xử lý đối với “tiếp nhận và xử lý đơn bán”. Phạm vi giới hạn trong Seller Order Fulfilment – Xử lý đơn hàng của người bán; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Người bán cập nhật trạng thái đơn hàng; Xem danh sách đơn theo trạng thái và hạn xử lý; Xác nhận chuẩn bị hàng cho đơn đã tiếp nhận; Ghi nhận lý do từ chối/hủy để người mua biết.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Người bán hủy đơn hàng**
  - Mô tả: Người bán thực hiện công việc và ghi nhận kết quả đối với “người bán hủy đơn hàng”. Phạm vi giới hạn trong Seller Order Fulfilment – Xử lý đơn hàng của người bán; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Payments, Returns & Disputes Context — Thanh toán, trả hàng và tranh chấp

## Payments — Thanh toán

### Module: Checkout Payment Methods

- **Thanh toán khi nhận hàng**
  - Mô tả: Người dùng hoàn thành nghĩa vụ thanh toán đối với “thanh toán khi nhận hàng”. Phạm vi giới hạn trong Checkout Payment Methods; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem các hình thức thanh toán áp dụng cho đơn hàng; Xem chi tiết phí, giảm giá và tổng tiền trước thanh toán.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Thanh toán trực tuyến**
  - Mô tả: Người dùng hoàn thành nghĩa vụ thanh toán đối với “thanh toán trực tuyến”. Phạm vi giới hạn trong Checkout Payment Methods; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Thanh toán nghĩa vụ đơn đấu giá**
  - Mô tả: Người thắng trong phương án trả sau thanh toán giá thắng và các khoản phí công bố trong hạn; trong phương án bảo đảm toàn phần, hoàn tất thu đúng nghĩa vụ từ khoản cấp phép thông qua PSP khi đủ điều kiện (có thể cần xác nhận bổ sung). Chỉ ghi nhận đã thanh toán khi PSP báo thành công; xử lý phần bảo đảm dư/không sử dụng theo quy tắc giải tỏa.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Tra cứu kết quả và giải tỏa khoản bảo đảm đấu giá**
  - Mô tả: Người dự đấu xem kết quả giải tỏa bảo đảm do PSP xử lý khi hết nghĩa vụ, bị vượt giá hoặc SCO không được chấp nhận. Nền tảng hiển thị số tiền, trạng thái và mã tham chiếu, không hứa thời điểm tiền khả dụng trở lại trước xác nhận từ ngân hàng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Payment Status

- **Xem tình trạng thanh toán và lịch sử giao dịch**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem tình trạng thanh toán và lịch sử giao dịch”. Phạm vi giới hạn trong Payment Status; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Fulfilment & Delivery Context — Hoàn tất đơn và vận chuyển

## Delivery Tracking — Theo dõi vận chuyển

### Module: Customer Shipment Visibility

- **Theo dõi trạng thái giao hàng của đơn mua**
  - Mô tả: Người mua xem mã vận đơn, mốc vận chuyển và dự kiến giao trên đơn đã đặt; không sửa vận đơn.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Seller Store & Listings Context — Gian hàng và tin đăng bán

## Storefront Operations — Hồ sơ và vận hành gian hàng

### Module: Storefront Profile — Hồ sơ gian hàng

- **Cập nhật tên, ảnh, mô tả và chính sách gian hàng**
  - Mô tả: Người bán điều chỉnh thông tin hoặc trạng thái đối với “cập nhật tên, ảnh, mô tả và chính sách gian hàng”. Phạm vi giới hạn trong Storefront Profile – Hồ sơ gian hàng; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem trước trang gian hàng như khách mua.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Thiết lập trạng thái tạm nghỉ bán**
  - Mô tả: Người bán lưu cấu hình được chọn đối với “thiết lập trạng thái tạm nghỉ bán”. Phạm vi giới hạn trong Storefront Profile – Hồ sơ gian hàng; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Marketplace Requests to Buy Context — Bài đăng tìm mua thẻ

## Customer Requests — Nhu cầu tìm mua

### Module: Buying Request Publishing — Đăng bài tìm mua

- **Xem danh sách phản hồi từ người bán**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem danh sách phản hồi từ người bán”. Phạm vi giới hạn trong Buying Request Publishing – Đăng bài tìm mua; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Auctions Context — Đấu giá

## Auction Discovery & Participation — Khám phá và tham gia đấu giá

### Module: Auction Discovery

- **Xem danh sách phiên đấu giá**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem danh sách phiên đấu giá”. Phạm vi giới hạn trong Auction Discovery; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Tìm kiếm phiên đấu giá; Xem chi tiết phiên đấu giá.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Theo dõi phiên đấu giá**
  - Mô tả: Người dùng kiểm tra tiến độ và các thay đổi đối với “theo dõi phiên đấu giá”. Phạm vi giới hạn trong Auction Discovery; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem chi tiết phiên đấu giá**
  - Mô tả: Người tham gia xem vật phẩm, thể lệ, giá hiện tại, lịch sử công khai và thời gian còn lại trong một phiên; không thực hiện đặt giá.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Bidding

- **Đặt giá đấu**
  - Mô tả: Người tham gia nhập và xác nhận mức giá theo bước giá, thời gian, giới hạn số lượt đã công bố. Chỉ ghi nhận giá hợp lệ khi đã đáp ứng bảo đảm thanh toán do PSP xác nhận: với cơ chế thanh toán sau là khoản bảo đảm tham gia; với cơ chế bảo đảm toàn phần là hạn mức đủ cho giá và phí bắt buộc. Yêu cầu PSP đang xử lý/chưa rõ kết quả không được coi là giá hợp lệ; kiểm tra lại cạnh tranh trước khi ghi nhận giá đấu.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng ký tham gia phiên đấu giá và xác lập khoản bảo đảm**
  - Mô tả: Người dự đấu đọc và chấp thuận thể lệ, phí, trách nhiệm tài chính của phiên; chuyển sang giao diện ngân hàng/PSP để xác thực và tạm giữ khoản bảo đảm trước khi được quyền đặt giá. Với cơ chế thanh toán sau, bảo đảm là phần trăm/mức tối thiểu đã công bố; với bảo đảm toàn phần, người dùng chọn tạm giữ theo từng mức giá hoặc hạn mức dự kiến trước. Nền tảng chỉ nhận kết quả và tham chiếu giao dịch, không thu/lưu dữ liệu tài khoản hoặc thẻ ngân hàng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đăng ký hạn mức đấu giá dự kiến**
  - Mô tả: Trong phiên sử dụng bảo đảm toàn phần, người tham gia chọn số tiền trần cần được PSP tạm giữ trước; khi xác thực thành công, được đặt các mức giá có tổng nghĩa vụ không vượt hạn mức còn hiệu lực mà không phải xác thực từng lần, nếu PSP hỗ trợ. Khác với thao tác đặt giá và không áp dụng cho cơ chế chỉ giữ khoản bảo đảm.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem trạng thái và nghĩa vụ bảo đảm đấu giá**
  - Mô tả: Người tham gia xem hạn mức đã xác thực, khoản đang tạm giữ, tình trạng hết hạn/đang xử lý, tổng nghĩa vụ giá và phí của từng phiên cùng các yêu cầu giải tỏa; không xem hoặc sửa dữ liệu ngân hàng gốc.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Seller Auction Operations — Vận hành phiên đấu giá của người bán

### Module: Auction Creation & Configuration — Tạo và thiết lập phiên đấu giá

- **Tạo và cấu hình phiên đấu giá**
  - Mô tả: Người tổ chức nhập sản phẩm và thông tin liên quan, giá khởi điểm, bước giá, thời điểm bắt đầu/kết thúc, số lượt đặt giá tối đa (0 = không giới hạn), điều kiện tham gia, thời hạn thanh toán, quy tắc hủy/rút giá và lựa chọn một trong hai cơ chế: (1) thanh toán sau khi thắng kèm khoản bảo đảm tham gia; (2) bảo đảm đủ nghĩa vụ theo mức giá đặt. Hệ thống hiển thị rõ điều kiện, khoản phí, bồi thường và SCO trước khi công bố. Đây là một Feature khởi tạo thống nhất, không tách từng trường cấu hình.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Chỉnh sửa phiên đấu giá trước khi khóa cấu hình**
  - Mô tả: Người tổ chức sửa thông tin và thể lệ khi phiên chưa vào giai đoạn khóa chỉnh sửa; mọi thay đổi ảnh hưởng quyền lợi người dự đấu phải tuân thủ chính sách công bố và không được sửa hồi tố mức giá hợp lệ.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Kết thúc hoặc hủy phiên đấu giá khi được phép**
  - Mô tả: Người dùng thực hiện công việc và ghi nhận kết quả đối với “kết thúc hoặc hủy phiên đấu giá khi được phép”. Phạm vi giới hạn trong Auction Creation & Configuration – Tạo và thiết lập phiên đấu giá; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Auction Closure

- **Theo dõi và xử lý trường hợp người thắng không hoàn tất thanh toán**
  - Mô tả: Người tổ chức theo dõi hạn thanh toán và kết quả vi phạm; nền tảng/nhân viên có thẩm quyền xác minh nguyên nhân, tranh chấp và áp dụng khoản bồi thường, phí dịch vụ đúng điều khoản và phạm vi PSP cho phép. Khoản đã tạm giữ không mặc nhiên được thu toàn bộ. Việc mời người dự đấu tiếp theo được xử lý tại chức năng SCO độc lập.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem kết quả kết thúc phiên đấu giá**
  - Mô tả: Người tổ chức xem mức giá hợp lệ cuối cùng, người thắng, phí và hạn thanh toán đã được hệ thống xác định từ quy tắc phiên; không được tự ý chọn hoặc sửa người thắng. Nếu không có giá hợp lệ thì phiên không phát sinh người thắng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Đề nghị chuyển quyền mua theo Second Chance Offer (SCO)**
  - Mô tả: Sau khi xử lý xong thất bại thanh toán/tranh chấp của người thắng, người tổ chức quyết định có mời người có giá hợp lệ kế tiếp hay không. Hệ thống gửi đề nghị theo đúng giá hợp lệ của chính người nhận, phí và thời hạn công bố. Khi người được mời từ chối hoặc hết hạn, người tổ chức có thể tiếp tục lượt SCO tiếp theo; không tự động coi người sau là người thắng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Phản hồi đề nghị mua Second Chance Offer**
  - Mô tả: Người có giá hợp lệ kế tiếp được mời chủ động chấp nhận hoặc từ chối trong thời hạn SCO, biết rõ mức giá là mức chính mình đã đặt và tổng phí. Từ chối SCO không bị phạt; nếu đồng ý, hệ thống kiểm tra lại bảo đảm tài chính và tạo nghĩa vụ thanh toán mới trước khi chuyển xử lý đơn hàng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem tiến độ hoàn tất giao dịch sau đấu giá**
  - Mô tả: Người tổ chức theo dõi người thắng/SCO đã chấp nhận, trạng thái thanh toán của PSP, hạn xử lý và tiến trình chuyển thành đơn hàng; chỉ xem thông tin giao dịch cần thiết, không xem tài khoản ngân hàng của người mua.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Auction Platform Administration — Quản trị đấu giá

### Module: Auction Moderation & Disputes

- **Xem danh sách phiên đấu giá toàn nền tảng**
  - Mô tả: Nhân sự được phân quyền truy cập và xem thông tin đối với “xem danh sách phiên đấu giá toàn nền tảng”. Phạm vi giới hạn trong Auction Moderation & Disputes; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem chi tiết phiên đấu giá; Tạm dừng phiên đấu giá bị nghi ngờ vi phạm.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Tạm dừng hoặc gỡ phiên đấu giá vi phạm**
  - Mô tả: Nhân sự được phân quyền thực hiện công việc và ghi nhận kết quả đối với “tạm dừng hoặc gỡ phiên đấu giá vi phạm”. Phạm vi giới hạn trong Auction Moderation & Disputes; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Admin duyệt phiên đấu giá**
  - Mô tả: Nhân sự được phân quyền thực hiện công việc và ghi nhận kết quả đối với “admin duyệt phiên đấu giá”. Phạm vi giới hạn trong Auction Moderation & Disputes; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xét duyệt yêu cầu rút giá đấu**
  - Mô tả: Nhân viên được phân quyền xem lý do và chứng cứ, quyết định chấp thuận hoặc từ chối yêu cầu rút vì nguyên nhân chính đáng, ghi biên bản và xử lý lại kết quả đấu giá/bảo đảm liên quan theo chính sách; khác với người tham gia gửi yêu cầu.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Bidder Safeguards — Bảo vệ người tham gia

### Module: Bid Controls

- **Xem lịch sử đặt giá của chính mình**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem lịch sử đặt giá của chính mình”. Phạm vi giới hạn trong Bid Controls; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem giá hiện tại, bước giá và thời gian còn lại của phiên đấu giá.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Card Grading Services Context — Dịch vụ đánh giá và chấm điểm thẻ

## Card Assessment — Đánh giá tình trạng thẻ

### Module: Card Condition Assessment

- **Đánh giá tình trạng thẻ qua ảnh**
  - Mô tả: Người dùng tải ảnh theo hướng dẫn và nhận kết quả đánh giá; AI là phương thức hỗ trợ xử lý chứ không phải chức năng độc lập trùng mục đích.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Grade Prediction

- **Dự đoán điểm grading từ ảnh hai mặt thẻ**
  - Mô tả: Người dùng tải ảnh mặt trước và mặt sau của cùng một thẻ để hệ thống ước tính điểm grading và cung cấp giải thích/độ tin cậy nếu có. Kết quả mang tính tham khảo hỗ trợ quyết định có gửi tổ chức grading hay không, không thay thế chứng nhận/chấm điểm chính thức và không tự động tạo yêu cầu gửi thẻ.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem lại các lần dự đoán điểm grading của thẻ**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem lại các lần dự đoán điểm grading của thẻ”. Phạm vi giới hạn trong Grade Prediction; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Lưu kết quả dự đoán vào hồ sơ thẻ**
  - Mô tả: Người dùng chủ động gắn kết quả dự đoán cụ thể vào hồ sơ thẻ của mình để đối chiếu về sau; không tạo lần dự đoán mới.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Grading Submissions — Yêu cầu gửi thẻ đi grading

### Module: Submission Registration

- **Tạo và gửi yêu cầu grading qua nền tảng trung gian**
  - Mô tả: Người dùng chọn các thẻ, tổ chức grading và gói dịch vụ; xem phí dự kiến, thời hạn, trách nhiệm vận chuyển/lưu giữ; xác nhận hồ sơ và nhận hướng dẫn gửi thẻ tới điểm tiếp nhận của TCG Ecom. Nền tảng là bên trung gian gom lô và chuyển thẻ đến tổ chức grading, không trực tiếp cấp điểm hoặc chứng nhận.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem tiến độ xử lý yêu cầu grading**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem tiến độ xử lý yêu cầu grading”. Phạm vi giới hạn trong Submission Registration; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Hủy yêu cầu grading của mình**
  - Mô tả: Người gửi hủy hồ sơ grading trước mốc không thể hủy theo chính sách, theo dõi kết quả hủy; không thay đổi yêu cầu của người khác.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem chi tiết yêu cầu grading đã gửi**
  - Mô tả: Người dùng tra cứu danh sách thẻ, gói dịch vụ, phí, địa chỉ và chứng từ của hồ sơ; khác xem tiến độ trạng thái.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xác nhận thông tin thẻ sau khi kho tiếp nhận**
  - Mô tả: Sau khi người gửi khai hồ sơ grading trên nền tảng và chuyển giao thẻ vật lý cho TCG Ecom (qua đơn vị vận chuyển hoặc bàn giao trực tiếp), người gửi xem và xác nhận danh sách thẻ thực nhận do kho ghi nhận. Kho chụp ảnh mới từng thẻ và kiện/bao bì, ghi nhận thông tin trên nhãn gửi và phiếu kê trong kiện, số lượng, mã/đặc điểm nhận dạng và tình trạng quan sát được; đối chiếu với khai báo ban đầu và liên kết ảnh/chứng từ vào hồ sơ. Người gửi xác nhận thông tin khớp hoặc yêu cầu kiểm tra/điều chỉnh khi có sai lệch. Bàn giao trực tiếp có thể rút gọn chứng từ vận chuyển nhưng vẫn phải hoàn tất xác nhận trên nền tảng. Hồ sơ chưa được chuyển sang bước gom lô/gửi tổ chức grading cho đến khi sai lệch được xử lý và thông tin thực nhận được xác nhận theo quy trình; mọi xác nhận và thay đổi được lưu lịch sử.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Submission Administration — Quản trị yêu cầu grading

- **Tiếp nhận và xử lý hồ sơ grading**
  - Mô tả: Nhân viên TCG Ecom tiếp nhận hồ sơ và thẻ vật lý, ghi nhận phương thức bàn giao (qua đơn vị vận chuyển hoặc trực tiếp), thời điểm nhận, tình trạng kiện/bao bì, thông tin trên nhãn gửi và phiếu kê trong kiện; chụp ảnh mới kiện hàng và từng thẻ, kiểm đếm số lượng, đối chiếu mã/đặc điểm nhận dạng và tình trạng quan sát được với hồ sơ, ảnh và khai báo ban đầu của người gửi. Liên kết ảnh/chứng từ vào hồ sơ; nếu thiếu, sai lệch hoặc hư hỏng thì ghi nhận bằng chứng, yêu cầu bổ sung/điều chỉnh và giữ hồ sơ ở trạng thái chờ xử lý. Sau khi kho hoàn tất ghi nhận, nền tảng yêu cầu người gửi xem và xác nhận thông tin thực nhận trước khi thẻ được gom lô/gửi tổ chức grading. Bàn giao trực tiếp có thể rút gọn bước vận chuyển nhưng không bỏ qua việc xác nhận trên nền tảng. Cập nhật tiến độ và lưu lịch sử thay đổi; TCG Ecom không trực tiếp cấp điểm grading chính thức.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Grading Processing & Results — Xử lý chấm điểm và kết quả

### Module: Grading Fulfilment

- **Theo dõi trạng thái lô hàng quốc tế**
  - Mô tả: Người dùng kiểm tra tiến độ và các thay đổi đối với “theo dõi trạng thái lô hàng quốc tế”. Phạm vi giới hạn trong Grading Fulfilment; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Gom lô thẻ theo ngưỡng số lượng; Lập hồ sơ gửi tổ chức grading; Tra cứu lịch sử bàn giao thẻ và chứng từ giao nhận.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Lập lô và gửi thẻ đến tổ chức grading**
  - Mô tả: Nhân viên TCG Ecom gom các thẻ đã tiếp nhận, lập danh sách/thông tin theo tổ chức và cấp dịch vụ, đối soát với từng hồ sơ rồi gửi lô tới đối tác grading; ghi nhận mã vận chuyển, chứng từ bàn giao và liên kết từng thẻ với lô. Đây là thao tác của nhân viên, không phải người dùng tự gửi trực tiếp đến tổ chức grading.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Tiếp nhận và xử lý yêu cầu về thẻ grading bị chậm hoặc thất lạc**
  - Mô tả: Người dùng tiếp nhận đối tượng vào quy trình xử lý đối với “tiếp nhận và xử lý yêu cầu về thẻ grading bị chậm hoặc thất lạc”. Phạm vi giới hạn trong Grading Fulfilment; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Tiếp nhận kết quả và thẻ grading từ tổ chức chấm điểm**
  - Mô tả: Nhân viên TCG Ecom tiếp nhận lô thẻ trả về từ tổ chức grading, đối chiếu số lượng, chủ sở hữu, mã chứng nhận và tình trạng từng thẻ với hồ sơ ban đầu; chụp/cập nhật ảnh thực tế sau grading, liên kết dữ liệu thẻ, kết quả chính thức và chứng từ chứng nhận do tổ chức grading cung cấp. Không tự sửa điểm hoặc chứng nhận do tổ chức grading cấp. Sau đối soát, cập nhật trạng thái thẻ đã về kho, thông báo chủ sở hữu xem và xác nhận ảnh/dữ liệu/kết quả, đồng thời chọn phương án xử lý tiếp theo. Thẻ được giữ trong thời hạn chờ phản hồi theo chính sách lưu kho đã cấu hình; thời hạn đề xuất 7 ngày cần được phê duyệt trước khi áp dụng. Ghi nhận thời điểm bắt đầu/kết thúc thời hạn, thông báo nhắc và lịch sử xử lý.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem danh sách lô grading và hồ sơ liên kết**
  - Mô tả: Nhân viên vận hành tra cứu các lô đang gom, đã gửi, đang xử lý hoặc đã nhận lại; xem thành phần, tổ chức grading, trạng thái chứng từ và yêu cầu người dùng gắn với lô để phục vụ đối soát, khác thao tác lập/gửi lô.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Post-Grading Choices

- **Yêu cầu trả thẻ về quốc gia người dùng**
  - Mô tả: Thực hiện phương án hồi hương mà người dùng đã chọn sau khi xem và xác nhận thông tin/kết quả grading trong chức năng “Xác nhận kết quả grading và chọn phương án xử lý thẻ”. Người dùng xác nhận địa chỉ nhận, phương án vận chuyển và chi phí phát sinh theo chính sách; nền tảng tạo yêu cầu hoàn trả, cập nhật trạng thái và cho phép theo dõi tiến trình. Không tự động gửi thẻ nếu người dùng chưa chọn và xác nhận phương án hồi hương.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Yêu cầu đăng bán ngay trên nền tảng**
  - Mô tả: Thực hiện phương án đăng bán mà người dùng đã chủ động chọn sau khi xem và xác nhận thông tin/kết quả grading trong chức năng “Xác nhận kết quả grading và chọn phương án xử lý thẻ”. Khi được đồng ý, nền tảng khởi tạo hoặc hoàn thiện tin đăng theo dữ liệu thẻ và chứng nhận đã đối soát; có thể phân phối để bán tại thị trường nơi thẻ đang lưu hoặc chuyển đến kho phù hợp theo các lựa chọn, điều kiện vận hành và chi phí đã công bố. Không tự động đăng bán hoặc chuyển kho khi chưa có sự đồng ý rõ ràng của chủ sở hữu.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem điểm grading và tra cứu chứng nhận chính thức**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem điểm grading và tra cứu chứng nhận chính thức”. Phạm vi giới hạn trong Post-Grading Choices; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xác nhận kết quả grading và chọn phương án xử lý thẻ**
  - Mô tả: Sau khi TCG Ecom đối soát thẻ đã grading từ tổ chức chấm điểm, người dùng xem ảnh thực tế sau grading, dữ liệu nhận dạng, điểm/kết quả chính thức và thông tin chứng nhận; xác nhận hồ sơ hoặc báo sai lệch để được xem xét. Người dùng chọn phương án cho từng thẻ hoặc nhóm thẻ: (1) yêu cầu hồi hương về quốc gia/địa chỉ nhận, hoặc (2) đồng ý đăng bán trên nền tảng tại thị trường nơi thẻ đang lưu hoặc qua kho phù hợp. Thẻ được giữ chờ xác nhận và lựa chọn trong thời hạn do chính sách lưu kho cấu hình; 7 ngày là mức đề xuất cần được phê duyệt, không phải chính sách mặc định đã ban hành. Nền tảng hiển thị thời hạn, phí lưu giữ nếu áp dụng và gửi nhắc trước hạn. Nếu hết hạn mà người dùng chưa phản hồi, không tự động đăng bán hoặc gửi trả; chuyển sang trạng thái chờ xử lý theo chính sách đã được phê duyệt, thông báo người dùng và lưu lịch sử.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Grading Service Transparency — Minh bạch dịch vụ grading

### Module: Grading Service Guide

- **So sánh gói dịch vụ và mức phí theo tổ chức grading**
  - Mô tả: Người dùng đối chiếu nhiều phương án trên cùng tiêu chí đối với “so sánh gói dịch vụ và mức phí theo tổ chức grading”. Phạm vi giới hạn trong Grading Service Guide; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem dự kiến tiến độ và các mốc chậm trễ.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Card Storage & Inventory Context — Lưu kho và quản lý thẻ

## Warehouse Operations — Vận hành kho

### Module: Storage Retention

- **Yêu cầu gia hạn lưu kho hoặc rút thẻ**
  - Mô tả: Người dùng gửi yêu cầu để được tiếp nhận xử lý đối với “yêu cầu gia hạn lưu kho hoặc rút thẻ”. Phạm vi giới hạn trong Storage Retention; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem phí lưu kho và ngày đến hạn.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Xem thẻ đang lưu kho và chi phí lưu giữ**
  - Mô tả: Chủ thẻ xem danh sách thẻ đang lưu, vị trí/tình trạng, phí lưu giữ, ngày đến hạn và thời gian còn lại của thời hạn chờ xác nhận sau grading nếu áp dụng. Thông tin giúp người dùng theo dõi thời hạn xác nhận kết quả và lựa chọn xử lý; không thay thế thao tác xác nhận kết quả, yêu cầu hồi hương hoặc đồng ý đăng bán.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Messaging & Customer Care Context — Trao đổi và chăm sóc khách hàng

## Customer–Seller Communication — Trao đổi giữa người mua và người bán

### Module: Customer Conversations

- **Bình luận sản phẩm**
  - Mô tả: Người dùng công bố nội dung nhận xét đối với “bình luận sản phẩm”. Phạm vi giới hạn trong Customer Conversations; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Chặn hoặc báo cáo cuộc trò chuyện không phù hợp**
  - Mô tả: Người dùng thực hiện công việc và ghi nhận kết quả đối với “chặn hoặc báo cáo cuộc trò chuyện không phù hợp”. Phạm vi giới hạn trong Customer Conversations; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Seller Conversations

- **Trả lời bình luận của người mua**
  - Mô tả: Người bán thực hiện công việc và ghi nhận kết quả đối với “trả lời bình luận của người mua”. Phạm vi giới hạn trong Seller Conversations; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Báo cáo tin nhắn đáng ngờ**
  - Mô tả: Người bán ghi nhận sự việc kèm thông tin cần thiết đối với “báo cáo tin nhắn đáng ngờ”. Phạm vi giới hạn trong Seller Conversations; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Trust, Safety & Moderation Context — Tin cậy, an toàn và kiểm duyệt

## Reporting & Enforcement — Báo cáo vi phạm và xử lý

### Module: User Reporting

- **Báo cáo người dùng vi phạm**
  - Mô tả: Người dùng ghi nhận sự việc kèm thông tin cần thiết đối với “báo cáo người dùng vi phạm”. Phạm vi giới hạn trong User Reporting; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Đính kèm lý do và chứng cứ khi báo cáo tài khoản.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

### Module: Violation Handling

- **Tiếp nhận và xử lý báo cáo vi phạm**
  - Mô tả: Nhân sự có quyền xem báo cáo người dùng/bài đăng, đánh giá chứng cứ và ra kết quả xử lý hoặc không xử lý; khác khiếu nại quyết định kiểm duyệt.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Content Moderation — Kiểm duyệt nội dung

### Module: Comment Moderation — Kiểm duyệt bình luận

- **Ẩn hoặc xóa bình luận vi phạm**
  - Mô tả: Nhân sự được phân quyền ngừng công khai đối tượng đối với “ẩn hoặc xóa bình luận vi phạm”. Phạm vi giới hạn trong Comment Moderation – Kiểm duyệt bình luận; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Transaction Safety — An toàn giao dịch

### Module: Fraud Reporting

- **Báo cáo sản phẩm nghi giả hoặc chứng chỉ nghi giả**
  - Mô tả: Người dùng ghi nhận sự việc kèm thông tin cần thiết đối với “báo cáo sản phẩm nghi giả hoặc chứng chỉ nghi giả”. Phạm vi giới hạn trong Fraud Reporting; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Theo dõi trạng thái báo cáo gian lận.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Platform Administration Context — Quản trị nền tảng

## User Administration — Quản trị người dùng

### Module: User Account Administration — Quản trị tài khoản người dùng

- **Tra cứu và xem hồ sơ người dùng**
  - Mô tả: Nhân sự được phân quyền tìm và đối chiếu dữ liệu đối với “tra cứu và xem hồ sơ người dùng”. Phạm vi giới hạn trong User Account Administration – Quản trị tài khoản người dùng; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Xem hồ sơ tài khoản người dùng; Cập nhật trạng thái quản lý của tài khoản; Admin khóa tài khoản; Admin mở khóa tài khoản; Tra cứu và lọc người dùng theo trạng thái xác minh; Ghi nhận lý do, phạm vi và thời hạn khóa tài khoản.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Admin kiểm duyệt hồ sơ xác thực định danh**
  - Mô tả: Nhân sự được phân quyền thực hiện công việc và ghi nhận kết quả đối với “admin kiểm duyệt hồ sơ xác thực định danh”. Phạm vi giới hạn trong User Account Administration – Quản trị tài khoản người dùng; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

- **Khóa và mở khóa tài khoản người dùng**
  - Mô tả: Quản trị viên có quyền chủ động khóa/mở khóa tài khoản, ghi nhận lý do, thời hạn và thông báo kết quả; khác cập nhật thông tin hồ sơ tài khoản.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

# Analytics & Reporting Context — Thống kê và báo cáo

## Sales Reporting — Báo cáo kinh doanh

### Module: Revenue Overview

- **Xem tổng quan doanh thu và đơn hàng**
  - Mô tả: Người dùng truy cập và xem thông tin đối với “xem tổng quan doanh thu và đơn hàng”. Phạm vi giới hạn trong Revenue Overview; thao tác tuân theo trạng thái và quyền áp dụng. Bao gồm các bước phụ thuộc: Chọn khoảng thời gian xem doanh thu và số đơn.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

## Seller Performance — Hiệu quả kinh doanh gian hàng

### Module: Seller Sales Dashboard

- **Xem doanh thu, số đơn, số lượng bán theo thời gian**
  - Mô tả: Người bán truy cập và xem thông tin đối với “xem doanh thu, số đơn, số lượng bán theo thời gian”. Phạm vi giới hạn trong Seller Sales Dashboard; thao tác tuân theo trạng thái và quyền áp dụng.
  - Thực hiện: Đã tích · FE: Chưa tích · BE: Chưa tích

---

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

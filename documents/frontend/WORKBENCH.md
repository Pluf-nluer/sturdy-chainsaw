[Điều hướng tài liệu](../../NAVIGATION.md)

# Marketplace screens

Các màn hình gọi GraphQL hoặc REST qua lớp API riêng. Bản frontend đánh số có shell mới, sticky header, sidebar thu gọn và tab không gian: Seller có Customer/Seller; Admin có thêm Admin; Guest/Customer không có tab chuyển không gian. Các trang nghiệp vụ hiện có được tái sử dụng; chưa phải mọi màn hình đã được thiết kế lại chi tiết theo v26. Không hiển thị trình chạy operation cho người dùng.

| Route | Màn hình và thao tác | Quyền |
|---|---|---|
| `/`, `/browse`, `/product/:id` | Khám phá, lọc, chi tiết, thêm giỏ, lưu yêu thích | Công khai; ghi giỏ/yêu thích cần đăng nhập |
| `/shops`, `/shop/:slug` | Gian hàng, sản phẩm, tin shop công khai và follow shop | Công khai |
| `/cart`, `/checkout` | Giỏ, địa chỉ, giao hàng, đặt đơn, reconcile kết quả chưa rõ | Thành viên |
| `/orders`, `/order/:id` | Theo dõi, xác nhận nhận hàng, yêu cầu hủy, mở khiếu nại | Chủ đơn |
| `/notifications` | Inbox theo danh mục, đọc/chưa đọc, filter/sort, following, preferences; seller đăng/rút tin shop | Tài khoản hiện tại; API tự kiểm ownership/permission |
| `/account`, `/favorites` | Hồ sơ, địa chỉ, sản phẩm yêu thích | Chủ tài khoản |
| `/grading` | So sánh gói công bố, đăng ký nhiều thẻ, danh sách hồ sơ | Xem gói công khai; hồ sơ riêng |
| `/grading/:id` | Thẻ, tiến trình, kết quả, xác nhận/khiếu nại biên bản và kết quả, yêu cầu trả thẻ/đăng bán, hủy khi còn cho phép | Chủ hồ sơ |
| `/warehouse` | Xem hợp đồng/diễn biến, chấp thuận offer, yêu cầu gia hạn, yêu cầu rút và xác nhận nhận lại | Chủ hồ sơ đủ điều kiện |
| `/auctions`, `/auction/:id` | Auction, đặt giá, thắng và thanh toán mô phỏng, SCO theo giá của người được mời | Xem công khai; bid/offer/payment theo session và ownership |
| `/auction-previews`, `/auction-preview/:id` | Preview cấu hình cũ, follow/unfollow | Công khai; follow cần đăng nhập |
| `/buying` | Cộng đồng công khai, tìm kiếm/phân trang, tạo/sửa/đóng bài, phản hồi và lịch sử chỉnh sửa | Guest đọc; active account ghi; tác giả sửa |
| `/wallet` | Số dư và khoản cấp ban đầu của ví fuzcake | Chủ ví, chỉ khi fuzcake bật; chưa thanh toán ví |
| `/support` | Mở inquiry grading, gửi message/rút yêu cầu và đọc lịch sử, điều hướng trợ giúp đơn/kho | Chủ tài khoản |
| `/seller`, `/seller/orders` | Mặc định mở order inbox có badge/counts, tìm/lọc/phân trang và cập nhật tự động; hồ sơ shop, listing, sync, chuẩn bị/bàn giao đơn; customer thấy onboarding | Seller hoặc admin; backend kiểm riêng |
| `/seller/auctions` | Công bố auction, theo dõi kết quả, review nonpayment và mời SCO | Seller sở hữu sản phẩm |
| `/seller/auction-plans` | Cấu hình cũ, gửi duyệt, đồng ý công bố preview | Seller sở hữu sản phẩm |
| `/admin` | Mặc định mở Orders: tìm/lọc/phân trang, xem contact/store/tracking và đối soát; tài khoản, shop moderation, seller review, cancellation queue | Admin có permission tương ứng |
| `/operations` | Đọc hồ sơ grading/kho/support/auction, review grading/auction/support, ghi custody kho | Admin có permission nghiệp vụ riêng |

## Trạng thái và giới hạn

Các phần cần session dùng chung SignInGate theo thiết kế màn hình tài khoản; thao tác từ trang công khai
mở cùng gate rồi đến form đăng nhập. Header Sign in mở form trực tiếp.

Loading, empty, thiếu quyền, gate tắt và lỗi API được biểu diễn riêng; không đổi lỗi thành dữ liệu rỗng hoặc
thành công giả. Refresh giữ nội dung cũ, cập nhật trong component; giỏ dùng response của mutation để đổi
số lượng/tổng tiền tại chỗ. Auction polling 5 giây khi tab hiển thị. Mỗi query paginated hiển thị điều hướng theo cursor; selector hồ sơ trong biểu mẫu chỉ hiển thị
trang hiện tại của dữ liệu. Có thể chọn hồ sơ khác qua danh sách chính và các API chuyên biệt.

Bộ UI chưa thay thế toàn bộ công cụ vận hành backend: chưa có form riêng cho mọi operation như intake upload,
gom lô quốc tế, ghi từng thẻ kết quả grading, moderation/report chuyên sâu,
VNPAY sandbox và simulator bidding. Các hợp đồng API đó vẫn ở [module contracts](../../DOCUMENTATION_INDEX.md).
[Marketplace auctions](../modules/MARKETPLACE_AUCTIONS.md) là luồng riêng với thanh toán mô phỏng. Không coi
preview là phiên đấu giá có bid hoặc record operator là chứng nhận ngân hàng/carrier/certificate.

[Điều hướng tài liệu](../../NAVIGATION.md)

## Điều hướng catalog và review

Search sản phẩm nằm trong catalog; pagination trên/dưới có số trang và jump, đi qua opaque cursor khi cần, tối đa 100 trang. Header không còn global search. Bag ở nav và bubble catalog/product; Start selling trong account menu. Auction guest chỉ hiển thị gate, CTA tạo cho SELLER/ADMIN, vẫn yêu cầu sở hữu sản phẩm. UI đánh số hiện Fuzcake data và bộ đếm ngày/giờ/phút/giây mỗi giây; form bid ẩn khi quá hạn trước lần tải dữ liệu kế tiếp. Checkout lưu từng phần, chỉ Review khi dữ liệu và seller arrangement hoàn tất; Back giữ dữ liệu. Delivery options được seller công bố từ studio. Xem [hợp đồng](../modules/SELLER_DELIVERY.md).


[Admin order management](../modules/ADMIN_ORDERS.md) mô tả permission riêng, nội dung contact, refresh read-only và phân trang queue theo cấu hình.

[Navigation](../../NAVIGATION.md)

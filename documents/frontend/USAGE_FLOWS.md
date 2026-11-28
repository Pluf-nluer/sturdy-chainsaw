[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Marketplace usage journeys

## Customer

1. Chạy builtin-setup, mở URL frontend-builtin và khám phá trang chủ, All collectibles, Independent shops.
2. Sign in bằng customer trong `.env.fuzcake`; không dùng Saleor staff.
3. Mở một sản phẩm, chọn variant/số lượng và Add to bag. Bag cho đổi số lượng hoặc xóa dòng.
4. My account → kiểm tra địa chỉ mẫu đã seed (cả customer/seller/admin). Thay địa chỉ minh họa bằng địa chỉ phù hợp
   trước khi thử giao hàng; seed lại chỉ thêm khi sổ trống, không ghi đè dữ liệu bạn đã sửa.
5. Checkout: save email, chọn address/nhập tên, Use this address; Find delivery options rồi chọn một option.
6. Chọn payment method đang bật, đọc điều khoản/tổng tiền và Place order. Chưa có cấu hình shipping/payment
   hợp lệ thì UI hiển thị lỗi hoặc thiếu điều kiện, không tự bỏ qua.
7. My orders → chi tiết: theo dõi seller, delivery; Request cancellation hoặc Get help khi có vấn đề.
   Xác nhận nhận hàng chỉ khi backend cho phép và hàng đã được nhận thật.

Nếu đơn trả trạng thái chưa rõ hoặc mất response, dùng Check order status với UUID đang giữ, không tạo đơn
mới để thử lại. Payment không tự được coi là đã thu. Held transfer phải có gate và cơ chế operator phù hợp.

## Seller

Dùng browser profile riêng, đăng nhập seller được seed. Seller studio → Inventory hiển thị sản phẩm của shop.
List an item tạo local draft; Save rồi Publish / sync để qua luật backend. Sửa mẫu đã có giữ revision hiện tại.

Seller studio mở mặc định Order inbox. Dùng thẻ Awaiting confirmation hoặc Show awaiting orders để xem đơn cần xử lý; tìm số order/SKU, lọc stage và chuyển trang riêng với inventory. Counts phủ toàn bộ inbox và tự cập nhật khi đang mở. Manage order tải snapshot mới. Xác nhận ACCEPTED → PACKING → READY_FOR_HANDOVER →
HANDED_OVER lần lượt bằng các nút nghiệp vụ. Mỗi bước cần xác nhận thực tế; bàn giao giữ hãng người mua đã xác nhận tại checkout, nhập mã vận đơn và số biên nhận/mã tham chiếu bàn giao thông thường. Đơn cũ chưa lưu hãng mới cần chọn carrier. Phí/currency chỉ nhập khi không phải phí hãng do người nhận trả ngoài checkout. Hold/cancellation hoặc mode conflict được backend chặn, không
đổi dữ liệu demo cũ sang MANUAL. Shop settings sửa policy/profile, Pause shop hoặc Reopen shop.

Customer mới muốn bán dùng Start selling → nhập hồ sơ → Submit application. Sau admin duyệt, đăng nhập lại
để role/session UI được tải mới trước khi vào seller studio.

## Admin

Dùng tài khoản Admin ứng dụng trong `.env.fuzcake`. Administration → Shop moderation cho suspend/restore với reason;
backend vẫn kiểm quyền, revision và self-review. Seller applications → Review lấy hồ sơ đúng revision,
chọn quyết định/reason rồi Confirm decision. Accounts và Cancellation queue là danh sách để theo dõi,
không phải thao tác tự động đổi quyền, hủy đơn hoặc giải phóng tiền.

## Grading và lưu kho

Grading → Packages: đọc phí, phần bao gồm/loại trừ và thời gian dự kiến; Register cards nhập từng thẻ,
đọc điều khoản và gửi. My submissions → View submission xem tiến trình, thẻ, biên bản nhận và kết quả.
Chủ thẻ đối chiếu ảnh/định danh/tình trạng rồi xác nhận hoặc dispute, không xác nhận chỉ vì status đã đổi.
Chọn HOLD/RETURN_DOMESTIC/LIST_FOR_SALE chỉ ghi ý định; tiếp tục gửi yêu cầu ở form tương ứng.
Storage cho review signed offer, chấp thuận điều khoản, xem custody, xin gia hạn và rút thẻ.
Operator Service operations kiểm hồ sơ, ghi nhận hành động thực với thời gian/evidence và quyết định.

## Auction, thanh toán mô phỏng và SCO

Seller studio → Auctions → Create auction: chọn sản phẩm, đặt giá khởi điểm/bước giá/phí/bảo đảm mô phỏng,
lịch và deadline; đọc điều khoản rồi Publish auction. Customer dùng profile riêng mở Auctions, đọc terms và
đặt giá. Khi hết giờ, người thắng có nút Simulate payment and confirm; chỉ ghi trạng thái mô phỏng sau hộp xác nhận.

Nếu người thắng hết deadline, seller ghi review nonpayment/tranh chấp đã xong rồi chủ động Invite next
eligible bidder (SCO). Người được mời đọc giá của chính mình + fee, accept với xác nhận lại bảo đảm mô phỏng
hoặc decline không bị phạt. Offer hết hạn/từ chối không tự tạo người thắng mới. Xem
[luồng và giới hạn auction](../modules/MARKETPLACE_AUCTIONS.md).

Các plan/preview trước đây vẫn ở `/seller/auction-plans`, `/auction-previews`; không chuyển chúng thành
auction mới hoặc đổi lịch sử local simulator. Settlement mô phỏng không tạo tiền, giữ tồn hoặc đơn Saleor.

## Tìm mua và hỗ trợ

Buying requests cho customer đăng bài công khai, đóng bài, xem proposal riêng; seller gửi đề xuất riêng,
không tạo order hoặc chuyển tiền. Support cho tạo inquiry DELAYED/MISSING, gửi message, đọc update và
withdraw; admin xử lý có permission riêng.

## Theo dõi và thông báo

Follow shop tại trang shop; seller vào Notifications → Publish shop news để đăng tin công khai. Customer vào
chuông header để xem bản tin khi worker đã giao; lọc Shop news/Orders/Auctions/Products/Account, chọn unread
hoặc thứ tự. Mark all/category chỉ ghi đọc tới snapshot hiện có, không nuốt bản tin vừa tới.

Sản phẩm favorite hoặc explicit follow nhận thay đổi sau baseline; bỏ cả hai hoặc tắt Products nếu muốn dừng
nhận nhóm này. Người đã bid vẫn nhận cập nhật tham gia sau unfollow; Following không phải thao tác rút bid.
Winner/SCO notifications dẫn về phiên để đọc offer/deadline và thanh toán mô phỏng theo luật backend.

Các luồng cập nhật native có lịch polling riêng; xem [notification contract](../modules/NOTIFICATIONS.md).
Dùng profile customer/seller/admin riêng để kiểm tra scope; admin không được đọc inbox của người khác.

## Kiểm tra toàn luồng

Mở customer/seller/admin bằng các browser profile khác nhau. Cùng profile chia sẻ cookie, kể cả cổng khác nhau.
Các màn hình giao tiếp API của deployment đã cấu hình. Chỉ coi thao tác hoàn tất khi backend trả kết quả đã được xác nhận; phân biệt local receipt, native order, credit, tiền ngân hàng và sự kiện carrier theo hợp đồng nguồn.


Admin: Administration mở Orders, dùng search/customer/shop và filter trạng thái để tìm request. Manage request xem giá/liên hệ/địa chỉ cùng từng shop; Refresh / reconcile chỉ đọc trạng thái đơn cũ. Reference chưa rõ vẫn được giữ nguyên. Cancellation queue có Review request, quyết định và message theo revision; duyệt không đồng nghĩa đã hủy hoặc hoàn tiền. Xem [ADMIN_ORDERS](../modules/ADMIN_ORDERS.md).

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

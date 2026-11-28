[Navigation](../../NAVIGATION.md)

# Giỏ hàng trên giao diện fuzcake

## Đường vào và người sử dụng

`/bag` là giỏ hàng của tài khoản đang đăng nhập. Header, footer và nút Bag nổi trên các trang sản phẩm/gian hàng dẫn tới đây. Trang `/products/<id>` có lựa chọn biến thể và Add to bag. Các trang dùng bố cục, CSS và thành phần của frontend-fuzcake-v1, không nhập màn hình hay dataset builtin cũ.

Guest có lời mời đăng nhập hoặc tạo tài khoản. Giao diện kiểm tra session trước, không tải giỏ riêng rồi hiện lỗi quyền hoặc thông báo giỏ rỗng cho Guest. Customer, Seller và Admin dùng cùng không gian mua hàng theo session của mình; không thể chọn giỏ của người khác. Danh tính công khai trong giỏ là display name.

Đây là đường quản lý giỏ, tách khỏi tạo đơn và thanh toán. Trang không gọi place order, tạo payment, nạp ví hoặc chuyển carrier. Lệnh chạy frontend và cấu hình proxy ở [BRAND_LIBRARY](../../frontend-fuzcake-v1/BRAND_LIBRARY.md); package giữ marketplaceReady=false và không tự đổi launcher.

## Thêm sản phẩm

Người mua chọn một biến thể bằng nút có trạng thái chọn rõ và nhập số lượng muốn thêm. Nếu đã có biến thể đó trong giỏ, giao diện nói rõ số đã lưu. Số lượng gửi lên là tổng tuyệt đối sau thay đổi, không phải lệnh cộng thêm không giới hạn. Ví dụ: đã có hai, thêm một thì gửi quantity=3 cùng timestamp của giỏ đã đọc.

Giới hạn lấy từ context của giỏ. Số lượng còn được thêm là phần còn lại của giới hạn mua trên một dòng, không phải số tồn kho. Không hiển thị quantityAvailable hoặc SKU của provider trong màn hình này. Với sản phẩm Out of stock hoặc không có biến thể, không có nút thêm đang hoạt động. Với availability chưa rõ, thông báo sẽ kiểm khi cập nhật; không tự coi là còn hàng hoặc hết hàng.

Saleor vẫn quyết định giá, khả năng mua và tồn kho khi nhận mutation. Kho không đủ có thông báo chọn lượng nhỏ hơn hoặc biến thể khác, không hiển thị lỗi nội bộ kho. Giá trong thẻ sản phẩm không được dùng để tự tính giá giỏ. Thêm vào giỏ không giữ chỗ hoặc cam kết còn hàng khi đặt đơn.

## Xem và thay đổi giỏ

Mỗi dòng có ảnh hoặc fallback rõ, tên sản phẩm liên kết về chi tiết, biến thể, đơn giá, tổng dòng và số đã lưu. Người mua sửa số trong input/stepper rồi nhấn Update quantity; thay số trong input chưa phải thay giỏ. Remove item gửi quantity=0. Có trạng thái lưu, phản hồi kết quả và chuyển động nhẹ; reduced motion bỏ chuyển động khi người dùng yêu cầu.

Khi localPurchaseAllowed=false, dòng nói chưa thể mua và vẫn cho giảm/xóa. Tăng lượng bị chặn ở cả client và backend. Null có nghĩa chưa xác nhận điều kiện gian hàng, không thành true hoặc false. Hết hàng ở Saleor và gian hàng bị chặn local là hai nguồn điều kiện khác nhau; native validation luôn giữ.

Số dòng/đơn vị trong tiêu đề được tính từ toàn giỏ được trả về, không giả là số sản phẩm của gian hàng. Giới hạn giảm sau khi có giỏ không làm ứng dụng xóa dòng cũ; người dùng vẫn có thể giảm hoặc xóa theo điều kiện hiện hành.

Bag estimate đọc subtotal, shipping và total từ Saleor. Tất cả amount/currency phải đủ và khớp; thiếu hoặc sai định dạng thì hiện lỗi đọc, không thay bằng số 0. Số tiền giữ dạng chuỗi Decimal đến bộ định dạng. Không tự cộng bằng số thực, áp giá catalog hoặc đổi tiền tệ. Phí native bằng 0 không được nói là carrier giao miễn phí; giao diện giải thích phí hãng có thể trả riêng khi nhận hàng.

Giỏ rỗng có đường Explore products. Lỗi đọc có Try again, khác với trạng thái rỗng. Giỏ đã hết hạn có cảnh báo nguồn và chỉ tạo giỏ khác khi người dùng chủ động thêm sản phẩm. Refresh bag chỉ đọc.

## Tài khoản và phiên bản dữ liệu

API [SHOPPING_CART](../modules/SHOPPING_CART.md) cung cấp ownerScope và updatedAt. Mọi thao tác của giao diện này gửi cả hai; cart=null gửi timestamp null tường minh. Server kiểm dưới khóa account trước khi ghi. Không nhận native checkout ID, channel, user ID hoặc tiền do browser quyết định.

Nếu session đổi tài khoản, thao tác từ form cũ bị từ chối trước native write. Giao diện bỏ nội dung giỏ cũ và yêu cầu Load current account; chỉ sau thao tác này mới hiển thị giỏ của người vừa đăng nhập. Thay mật khẩu cũng làm scope cũ mất hiệu lực. Scope là biện pháp phát hiện form cũ, không phải bearer token và không được dùng làm cách mở giỏ khác.

Khi cửa sổ được focus lại, ứng dụng chỉ kiểm danh tính. Nếu tài khoản vẫn giữ, không tải lại giỏ rồi ghi đè số lượng đang nhập. Nếu session đã mất/đổi, bỏ nội dung riêng đang hiển thị. Khi giỏ đã thay ở tab khác, server từ chối timestamp cũ; người mua dùng Check my bag để đọc lại rồi quyết định sửa. Bước đọc lại có thể khởi tạo lại form; không tự áp lượng đã nhập lên snapshot mới.

Không có cơ chế khóa nguyên tử dùng chung với app/staff Saleor khác. Thao tác qua backend này được tuần tự hóa theo account và đọc native trước ghi; các cập nhật từ hệ thống khác vẫn cần native validation và bước xác nhận đặt đơn riêng.

## Mất phản hồi và đường kiểm tra

Không tự retry POST. Khi nhận lỗi mạng/provider hoặc payload thành công không đọc được, ứng dụng nói thay đổi có thể đã lưu, khóa mọi thao tác ghi và giữ Check my bag. Nút đó chỉ gọi đọc; không gửi lại số lượng hoặc tạo yêu cầu mới để đoán kết quả.

Sau một phản hồi ghi thành công, client đọc lại giỏ bằng cookie hiện tại trước khi hiện kết quả. Nếu tài khoản đã đổi trong lúc ghi chạy, không đưa dữ liệu cũ vào giỏ của tài khoản mới. Nếu lần kiểm đọc này lỗi, tiếp tục khóa ghi và yêu cầu kiểm lại. Chỉ dữ liệu đọc được từ server mới cập nhật số lượng/tổng tiền; không lạc quan sửa giá hoặc báo thành công trước xác nhận.

Khi cart ban đầu chưa có, một lần native create mất phản hồi có thể để lại checkout không có liên kết local. Đọc lại chỉ chứng minh trạng thái của giỏ đang được backend liên kết, không chứng minh checkout không liên kết chưa từng được tạo. Các checkout này không phải order/payment; giao diện không tìm hoặc nối chúng bằng email/SKU. Vòng đời dọn checkout thuộc Saleor và cấu hình vận hành của người triển khai.

Order intent SUBMITTING/UNKNOWN chặn đổi giỏ, kể cả khi checkout đã bị consume hoặc không đọc được. Giao diện giải thích đang kiểm kết quả đơn; Refresh/Check my bag không tự gọi create, trả tiền hoặc mở khóa. Việc [đối soát đặt đơn](../modules/ORDER_PLACEMENT.md) là đường riêng, không suy kết quả từ giỏ rỗng.

## Dữ liệu riêng tư và cách phục vụ

Module không lưu cart, contact, credential, scope, giá hoặc nội dung nhập vào localStorage/sessionStorage. Tải trang không tạo activity/search events hoặc thay consent. Giỏ lưu theo liên kết backend và Saleor, nên tải lại đọc giỏ đã lưu thay vì khôi phục một bản giá trong browser.

Ảnh dùng cùng kiểm URL và proxy media của [bộ sưu tập công khai](PUBLIC_COLLECTION.md). Không gửi cookie/Authorization browser tới media upstream. Logo/icon dùng Lucide chính thức và font local đã có giấy phép. Input số và nút lựa chọn được thiết kế riêng, có label, focus ring, trạng thái chọn/disabled và điều hướng bàn phím thông thường; không dùng symbol làm icon.

Web server phục vụ build phải trả index.html cho `/bag` và giữ proxy `/graphql/`, `/auth/`, `/api/`, media theo hướng dẫn hiện hành. Không đưa `.env.fuzcake` hoặc Saleor app token vào browser. Mở route giỏ không tự bật COD, held transfer, Wallet spending hoặc đăng nhập dùng chung.

[Navigation](../../NAVIGATION.md)

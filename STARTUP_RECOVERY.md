[Điều hướng tài liệu](NAVIGATION.md)

# Khôi phục lỗi khởi tạo đã xác định

## Lỗi policy grading

Log cũ cho thấy migrate/activity-init đều lỗi khi đọc grading_submissions vì intake/responsibility instructions trống. Builtin profile hiện bổ sung hai hướng dẫn bắt buộc khi thiếu/trống và giữ hướng dẫn operator đã có. KeyError khi tìm command có thể là hậu quả settings chưa load, không phải command file bị thiếu.

## Lỗi shipping setup

Một log sau đó cho thấy core stack/migration/activity đã thành công nhưng shippingZoneCreate báo INVALID tại addWarehouses. Seeder hiện lưu warehouse–channel và zone–channel trước, rồi mới gắn warehouse bằng shippingZoneUpdate riêng. Dùng lại tài nguyên đã tạo dở; không xoay token hoặc tạo bản sao do retry. SDL tests kèm stateful relationship tests, nhưng không thay live Saleor integration.

## Lỗi tạo staff Saleor

Log builtin-saleor-setup dừng với `AttributeError: 'UserManager' object has no attribute 'create_superuser'`. Đây là lỗi gọi API manager không tồn tại trong Saleor 3.23.44, không phải migration hay DB hỏng. Script đã chuyển sang management command `createsuperuser` native, sau email/password validation, rồi xác minh account và quyền. Command native xử lý customer type và nhóm quyền; password tạm thời được khôi phục khi thành công hoặc lỗi. Account có sẵn không bị promote/reset; credential hoặc trạng thái sai sẽ dừng để operator đối soát.

Giữ `.env`, `.env.fuzcake` và volumes, thay source rồi chạy lại `scripts\devctl.cmd builtin-setup` trên Windows hoặc `./scripts/devctl.sh builtin-setup` trên Bash. Không cần `destroy`. Setup chạy lại các bước theo cơ chế kiểm tra hiện trạng. Cảnh báo Authlib/RSA trong log là thông tin riêng; lỗi kết thúc cụ thể ở đây là AttributeError trên.

## Place order bị khóa dù đã điền đủ thông tin

Builtin profile cũ chưa bật POLICY_ORDERS_COD_ENABLED, trong khi template mặc định false và held transfer cũng mặc định false. Giao diện trước đó vẫn hiển thị Cash on delivery dù không có payment method hợp lệ, nên có thể tới review nhưng không đặt được đơn sau khi đồng ý terms.

Bản sửa bật COD/history và điền hướng dẫn COD còn trống trong bước builtin-setup đã được xác nhận; không đổi nội dung hướng dẫn operator đã viết. Giao diện chọn phương thức đang bật và hiển thị lý do khóa nút: payment không khả dụng, thỏa thuận seller delivery còn thiếu, thông tin checkout chưa hoàn tất hoặc placement đang chờ đối soát. Không bỏ qua policy ở client/server và không tự retry placement chưa rõ kết quả.

Giữ nguyên env/volumes, cập nhật source và chạy `scripts\devctl.cmd builtin-setup`; không chỉ chạy frontend-builtin vì lệnh đó không áp dụng builtin policy. Không cần destroy. Nếu sau cập nhật còn bị khóa, thông báo cạnh nút chỉ ra điều kiện đang chặn; xử lý yêu cầu pending bằng đối soát trước khi tạo đơn khác.

## External service unavailable khi đặt đơn và reference bị kẹt

Adapter cũ hiểu totalBalance là số tiền phải thu dương. Saleor 3.23.44 thực tế trả tổng đã charge trừ tổng checkout, tức số âm khi chưa thanh toán. Bản sửa chấp nhận signed balance ở đúng field này và so sánh với âm tổng gross; vẫn chặn payment/gift-card state không phù hợp.

Sau khi cập nhật source và chạy builtin-setup, vào checkout và bấm Check order status cho reference cũ. Nếu server chưa ghi nhận intent nào, ORDER_REQUEST_NOT_SUBMITTED cho phép bỏ nonce cũ trong trình duyệt, rồi người mua review/đồng ý terms và đặt đơn lại. Nếu đã có order, read-only reconciliation liên kết order đó và chuyển tới chi tiết. Nếu outcome còn UNKNOWN/SUBMITTING thật, tiếp tục giữ reference; không clear cart, xóa DB record hoặc tạo request khác để bỏ qua.

Nút đối soát luôn có thể dùng khi checkout native đã bị consume. Resolver variant/product phụ trợ không còn nằm trong primary create/read order selection. Nếu provider còn lỗi, `scripts\devctl.cmd logs api` ghi operation, HTTP status hoặc GraphQL error code/field path đã lọc để xác định bước lỗi; ảnh thông báo generic không đủ thay thế log này. Không gửi token/env/password khi báo lỗi.

## Seller order báo historical store slice

Core order READ đã được rút gọn để không phụ thuộc resolver product/variant khi tạo/đối soát order, nhưng seller refresh cần variant/product ID để đối chiếu historical slice. Bản sửa dùng PROOF_READ riêng cho seller/cancellation/governance thay vì dùng core READ thiếu field. Không bỏ kiểm tra đúng store/product/variant/quantity, không suy quyền từ SKU. Provider fixture và tests đã được sửa để không trả thêm field ngoài selection.

Giữ env/volumes, cập nhật đầy đủ source và chạy builtin-setup. Mở Seller studio → Order inbox → Manage order rồi Refresh order details cho đơn bị lỗi; không cần xóa đơn, entitlement hoặc tạo lại. Nếu native variant/quantity thực sự thay đổi, mapping review vẫn là lỗi hợp lệ cần operator xử lý. Inbox giữ các đơn khác hiển thị và chỉ chặn thao tác trên đơn chưa xác minh.

## Seller không thấy giá hoặc bàn giao báo HTTP 400

Selection sinh tự động cũ chạm depth limit ở TaxedAmount và chỉ lấy __typename, nên UI không nhận amount/currency. Generator đã giữ đầy đủ net/gross Money cho cả seller queries và mutation trả order. Không cần sửa giá hoặc seed lại đơn.

Ô evidenceReference cũ là GraphQL UUID; mã thông thường như 3456 bị từ chối ngay khi parse variables. UI mới dùng handoverReference:String và giữ trackingNumber là chuỗi mã vận đơn. Migration commerce.0019 lưu reference text riêng, bảo toàn UUID/record cũ và provenance guard. Khi có lựa chọn vận chuyển đã được khách hàng xác nhận, seller thấy hãng read-only và backend không chấp nhận hãng khác. Đơn cũ thiếu snapshot hãng mới cho chọn tường minh.

Giữ env/volumes, cập nhật source đầy đủ và chạy builtin-setup để migrate/rebuild, đồng thời bật shared shipment ledger cần cho handover MANUAL. Mở lại đơn → Refresh order details rồi ghi tracking/reference đúng thực tế. Không nhập mã vận đơn vào UUID, không xóa đơn hoặc tạo lại shipment để bỏ qua lỗi.

## Admin Cancellation queue báo validation

Frontend trước đó gửi first=25 trong khi POLICY_ORDER_CANCELLATIONS_PAGE_SIZE mặc định là 20 và backend từ chối first vượt giới hạn. Queue mới bỏ giá trị hard-code, dùng default của server và phân trang riêng với các tab khác. Mở tab sẽ đọc lại dữ liệu; có Refresh cancellation queue và review request theo revision.

Cập nhật toàn bộ source, giữ env/volumes và chạy builtin-setup để áp dụng permission migration commerce.0020 cùng giao diện Orders cho admin. Nếu administrator thường gặp AUTH_FORBIDDEN ở Orders, cần cấp commerce.manage_platform_orders; role ADMIN đơn thuần không tự cấp quyền đọc contact của mọi đơn. Builtin full-privilege admin đã có quyền tương ứng. Không xóa order/cancellation record để khắc phục lỗi page-size.

## Cách nâng cấp

Giữ runtime env/media/volumes và password đang dùng, thay source đầy đủ rồi chạy builtin-setup. Init nhập cấu hình cũ vào .env.fuzcake và lưu backup riêng; migration đổi role customer cùng requester kind. Không cần destroy/reset để sửa các lỗi này. Nếu credential không khớp DB, đối soát cấu hình thay vì reset tự động.

Diagnostics in state/log của migration/init và DB/cache; job exit 0 là thành công kể cả tail còn các dòng migration từ lần chạy trước. Không đổi activity namespace để bỏ qua lỗi mismatch. [BUILTIN_SETUP](documents/BUILTIN_SETUP.md), [SELLER_DELIVERY](documents/modules/SELLER_DELIVERY.md), [DATABASE_GUIDE](documents/DATABASE_GUIDE.md) và [TESTING](TESTING.md) mô tả khôi phục và giới hạn.

[Điều hướng tài liệu](NAVIGATION.md)

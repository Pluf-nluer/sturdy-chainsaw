[Navigation](../../NAVIGATION.md)

# Đề nghị đổi đơn vị vận chuyển sau khi đặt hàng

## Hành vi và phạm vi

Người bán không được tự thay hãng mà người mua đã chọn. Khi cần đổi, người bán gửi một đề nghị có lý do và phương án thay thế; người mua đọc điều kiện rồi chấp nhận hoặc từ chối. Người bán có thể rút đề nghị đang chờ. Chỉ thao tác chấp nhận của chính người mua mới làm phương án mới có hiệu lực.

Điều kiện vận chuyển lúc đặt đơn giữ nguyên trong `OrderPlacement.terms_snapshot`. Phương án được chấp nhận sau đó nằm ở bản ghi riêng của phần đơn thuộc gian hàng. `deliveryRevision` bắt đầu từ 0 và tăng một khi một thay đổi được chấp nhận. Lịch sử ghi lại phương án trước, phương án đề nghị, lý do, display name và thời điểm từng thao tác. Sửa hoặc ẩn cấu hình giao hàng của shop không sửa lịch sử này.

Trong lúc chờ, người bán vẫn có thể xác nhận và chuẩn bị hàng. Khi đến bước sẵn sàng bàn giao, đề nghị đang chờ chặn bàn giao. Trả lời hoặc rút đề nghị không tự tạo vận đơn, bàn giao, đổi giá đơn hoặc thanh toán. Bàn giao thuộc [SELLER_ORDERS](SELLER_ORDERS.md); cấu hình phương án thuộc [SELLER_DELIVERY](SELLER_DELIVERY.md).

## Quyền và điều kiện sử dụng

Người bán hoặc Admin dùng không gian người bán chỉ đề nghị/rút đối với phần đơn mà tài khoản đó là người bán đã được xác minh lúc đặt hàng, và vẫn sở hữu gian hàng. Người mua đã đặt đơn được xem và trả lời đề nghị của đơn đó. Quyền Admin không thay quyền xác nhận của người mua qua API này. Không nhận seller ID hay buyer ID từ client để mở quyền.

Khách chưa đăng nhập, tài khoản bị khóa, thông tin đăng nhập đã đổi hoặc persona fuzcake trong profile bootstrap bị từ chối. Chuyển quyền sở hữu shop không tự cấp quyền với đơn cũ cho chủ mới. Shop tạm nghỉ vẫn xử lý được vận chuyển của đơn đã có; shop bị đình chỉ hoặc người bán không còn đủ điều kiện không được tạo/áp dụng đề nghị mới. Người mua vẫn có thể từ chối đề nghị không còn dùng được.

Đơn phải đã được xác minh tồn tại. Backend đọc lại Saleor trước khi tạo/chấp nhận, kiểm đúng sản phẩm, biến thể và số lượng của shop. Dữ liệu thiếu, đổi số lượng hoặc phản hồi cũ hơn bản đã lưu không đủ để áp dụng thay đổi. Quyền được kiểm lại sau cuộc gọi mạng trước khi ghi.

Người bán phải khởi tạo/làm mới phần chuẩn bị đơn bằng luồng MANUAL trước. Không đổi bản ghi DEMO thành MANUAL qua API đổi hãng. Chưa được bàn giao kiện nào của phần đơn này; kiện cũ chưa xác định phần shop cũng chặn thay đổi. Đơn native phải còn `UNCONFIRMED` hoặc `UNFULFILLED`. Những điều kiện chặn như hủy đơn đang xử lý, khiếu nại, đã xác nhận nhận hàng, held transfer chưa sẵn sàng hoặc đơn cần rà soát vẫn được giữ.

Phương án thay thế phải đang hoạt động, thuộc chính shop, có hãng được profile hỗ trợ và revision đúng. Phải chọn hãng khác hãng đang có hiệu lực. Đơn cũ chưa có hãng được người mua xác nhận không đủ căn cứ dùng API này; không tự tạo một lựa chọn cũ cho người mua.

## Truy vấn

Các operation dùng `/graphql/`, phiên đăng nhập và CSRF hiện hành.

| Operation | Người gọi và kết quả |
|---|---|
| `myCarrierChanges(first, beforeId, orderId, status)` | Người mua xem đề nghị thuộc đơn của mình. |
| `myCarrierChange(id)` | Người mua đọc một đề nghị cùng điều kiện và lịch sử. |
| `mySellerCarrierChanges(first, beforeId, orderId, status)` | Người bán xem đề nghị trong phần đơn được phép xử lý. |
| `mySellerCarrierChange(id)` | Người bán đọc một đề nghị trong phạm vi đó. |

Danh sách trả `items`, `totalCount`, `hasNextPage`, `endId`. Tổng số tính sau bộ lọc, trước `beforeId`; sắp theo ID giảm dần. `first` bỏ qua hoặc null dùng cấu hình trang, từ 1 đến `pageSize`. `beforeId` là ID local dương của trang trước, không phải mã Saleor. Trang rỗng trả `endId=null`. Thay bộ lọc nên bắt đầu lại trang đầu; danh sách không cố định giữa nhiều lần đọc.

`orderId` và `status` không bắt buộc; bỏ qua hoặc null là không lọc. Trạng thái hợp lệ là `PENDING`, `ACCEPTED`, `DECLINED`, `WITHDRAWN`; chuỗi rỗng hoặc giá trị khác bị từ chối. ID không thuộc tài khoản và ID không tồn tại cùng trả `NOT_FOUND` khi đọc chi tiết. Đọc lịch sử không gọi Saleor, ghi activity hoặc gửi thông báo.

## Tạo đề nghị

`requestMySellerCarrierChange` nhận:

| Input | Yêu cầu |
|---|---|
| `entitlementId: ID!` | ID phần đơn thuộc shop từ API seller order, không phải ID người dùng hoặc đơn Saleor. |
| `optionId: ID!` | ID phương án thay thế đang hoạt động của shop. |
| `expectedOptionRevision: Int!` | Revision hiện hành của phương án, ít nhất 1. |
| `expectedDeliveryRevision: Int!` | Revision vận chuyển của phần đơn, bắt đầu từ 0. |
| `reason: String!` | Một dòng, từ 10 ký tự đến giới hạn cấu hình; bỏ khoảng trắng đầu/cuối, chuẩn hóa Unicode NFC, không chứa ký tự điều khiển. |
| `clientReference: UUID!` | Mã mới cho thao tác mới; giữ nguyên khi gửi lại thao tác bị mất phản hồi. |

Mỗi phần đơn chỉ có một đề nghị đang chờ. Nội dung đề nghị không được sửa sau tạo; muốn đổi nội dung thì rút đề nghị cũ rồi tạo đề nghị mới. Giới hạn tổng số đề nghị tính cả các đề nghị đã đóng, không xóa lịch sử để tạo thêm lượt.

## Trả lời hoặc rút đề nghị

`respondMyCarrierChange` và `withdrawMySellerCarrierChange` nhận `id: ID!`, `expectedRevision: Int!`, `clientReference: UUID!`. Mutation trả lời còn yêu cầu `accept: Boolean!`; không dùng null hoặc giá trị mặc định thay đồng thuận. Revision đề nghị là 1 khi chờ, 2 khi đã có kết quả cuối.

| Trạng thái | Thao tác | Kết quả |
|---|---|---|
| PENDING | Chính người mua chấp nhận | ACCEPTED; phương án mới có hiệu lực, deliveryRevision tăng một. |
| PENDING | Người mua từ chối | DECLINED; hãng hiện hành giữ nguyên. |
| PENDING | Người bán tạo đề nghị rút lại | WITHDRAWN; hãng hiện hành giữ nguyên. |
| Một trong ba trạng thái đã đóng | Thao tác mới | CONFLICT; không mở lại hoặc ghi đè quyết định. |

Trước khi chấp nhận, backend kiểm phương án vẫn hoạt động, revision và nội dung đúng như đã đề nghị. Nếu người bán sửa/ẩn phương án hoặc profile không còn hỗ trợ hãng đó, người mua chưa thể chấp nhận. Vẫn có thể từ chối; người bán có thể rút rồi gửi đề nghị mới.

Đề nghị không tự hết hạn hoặc tự được chấp nhận theo thời gian. Người mua trả lời hoặc người bán rút để đóng việc đang chờ. Chấp nhận cũng tăng revision phần chuẩn bị đơn, khiến biểu mẫu bàn giao mở trước đó phải tải lại. Đã bàn giao thì không đổi hãng qua API này.

## Kết quả và gửi lại

Mutation trả `ok`, `recorded`, `change`, `errors`. `recorded=true` nghĩa là vừa ghi thao tác. Gửi lại đúng cùng mã và nội dung trả `recorded=false` cùng trạng thái hiện tại của đề nghị ấy, không tạo bản ghi hoặc thông báo thứ hai. Đổi nội dung mà giữ mã cũ trả `CONFLICT`. Không tạo mã mới chỉ vì mất phản hồi.

Phương án trong một đề nghị cũ có thể đã được thay bằng một đề nghị khác được chấp nhận sau đó. Để hiển thị hãng đang có hiệu lực, đọc `myOrderSellerDelivery` hoặc phần delivery của seller order; không tự áp lại phương án từ response của một retry cũ.

`change` trả ID local đề nghị/đơn/phần đơn/shop, tên shop, lý do, trạng thái, revision, `baseDeliveryRevision`, `appliedDeliveryRevision`, phương án trước/đề nghị, display name người đề nghị, ngày tạo/đóng và lịch sử. Phương án gồm tên, hãng, người trả phí, hướng dẫn và thông báo phí. Không trả account ID, địa chỉ, email, native order ID, checkout token hoặc ghi chú nội bộ của người bán.

| Mã lỗi | Cách xử lý |
|---|---|
| AUTH_REQUIRED / AUTH_FORBIDDEN | Đăng nhập lại bằng tài khoản đủ quyền trong đúng profile. |
| NOT_FOUND | Kiểm ID và phạm vi tài khoản. |
| FEATURE_DISABLED | Tạo/chấp nhận đang tắt; lịch sử, từ chối, rút và gửi lại thao tác đã ghi vẫn dùng được. |
| VALIDATION_INVALID | Kiểm hãng khác hãng hiện tại, lý do, kiểu dữ liệu, giới hạn trang và revision. |
| CONFLICT | Tải lại đơn/đề nghị/phương án; có thể đã có đề nghị chờ hoặc quyết định khác. |
| SELLER_ORDER_HOLD / SELLER_ORDER_STATE | Giải quyết điều kiện chặn hoặc kiểm việc bàn giao; không đổi hãng để bỏ qua điều kiện đó. |
| SELLER_ORDER_MAPPING_CHANGED / PROVIDER_UNAVAILABLE | Chưa đủ bằng chứng Saleor. Giữ tham chiếu, kiểm kết quả đã ghi rồi thử lại; không tự coi đã được chấp nhận. |
| RATE_LIMITED | Đã đủ số đề nghị; người vận hành kiểm lịch sử và giới hạn cấu hình. |

```graphql
mutation RequestCarrier($part: ID!, $option: ID!, $reference: UUID!) {
  requestMySellerCarrierChange(
    entitlementId: $part, optionId: $option,
    expectedOptionRevision: 1, expectedDeliveryRevision: 0,
    reason: "The current carrier cannot collect from our warehouse today.",
    clientReference: $reference
  ) {
    ok recorded
    change { id revision status proposed { carrierName feePayer feeNotice } }
    errors { code message field }
  }
}
```

```graphql
mutation ApproveCarrier($id: ID!, $reference: UUID!) {
  respondMyCarrierChange(id: $id, expectedRevision: 1, accept: true, clientReference: $reference) {
    ok recorded
    change { status appliedDeliveryRevision }
    errors { code message field }
  }
}
```

## Cấu hình bootstrap và fuzcake

Hai profile dùng cùng backend, model, migration và quy tắc đồng thuận. Trong `.env`:

```dotenv
# Allow buyer-approved delivery changes before handover.
POLICY_CARRIER_CHANGES_ENABLED=false
POLICY_CARRIER_CHANGES_PAGE_SIZE=20
POLICY_CARRIER_CHANGES_MAX_REQUESTS=20
POLICY_CARRIER_CHANGES_REASON_MAX_LENGTH=1000
```

Bootstrap mặc định tắt tạo/chấp nhận. Muốn bật, policy seller delivery, seller orders và manual operations cũng phải bật; thiếu điều kiện thì backend từ chối khởi động và nêu nguyên nhân. `page_size` từ 1–100, `max_requests` từ 1–100, `reason_max_length` từ 10–3000. `publicConfig.carrierChanges` công bố các giá trị để client theo đúng giới hạn server.

`.env.fuzcake.template` đặt `POLICY_CARRIER_CHANGES_ENABLED=true`. Setup chỉ áp sau xác nhận theo luồng hiện hành; có thể đặt false trong `.env.fuzcake` để giữ tạo/chấp nhận tắt. Giá trị sai bị từ chối trước khi thay tệp runtime. Áp cấu hình không tạo đề nghị hoặc đồng thuận giả.

Profile cũng hỗ trợ ba key giới hạn trang, tổng đề nghị và độ dài lý do với cùng default/bounds nêu trên. Key có mặt trong `.env.fuzcake` được áp vào runtime khi setup; key không có mặt giữ giá trị runtime hiện hành. Các giới hạn được kiểm trước khi thay file, nên một giá trị sai không bật nửa quy trình hoặc thay các key khác.

Tắt chức năng không xóa thỏa thuận, đổi hãng về bản cũ hoặc gỡ chặn bàn giao khi còn đề nghị chờ. Tài khoản còn đủ quyền vẫn xem, từ chối, rút và gửi lại thao tác đã ghi. Không xóa lịch sử để ép giới hạn hoặc điều kiện chặn biến mất.

## Thông báo

Khi thông báo bật, sự kiện được ghi cùng transaction với thao tác. Đề nghị mới thông báo cho người mua; quyết định của người mua thông báo cho người bán còn sở hữu shop; rút đề nghị thông báo cho người mua. Không phát cho follower, shop khác hoặc người đã chuyển quyền sở hữu. Người thực hiện không nhận lại thông báo của chính thao tác; tùy chọn tắt nhóm ORDERS được tôn trọng.

Thông báo chỉ nhắc mở đơn xem phương án, người trả phí và lý do; không sao chép lý do hoặc dữ liệu riêng vào thông báo. Dispatcher hiện hành giao vào inbox; gửi lại thao tác không tạo thêm thông báo. Worker chưa chạy thì sự kiện còn trong outbox, chưa được coi là đã tới inbox.

## Dữ liệu, nâng cấp và khôi phục

Migration `commerce.0024_order_carrier_changes` giữ đơn, shop, seller, số lượng, chứng cứ native và điều kiện checkout cũ. Phần đơn đang có bắt đầu ở revision 0, chưa có phương án ghi đè hoặc đồng thuận mới. Hai model mới lưu đề nghị và sự kiện; FK bảo vệ các đối tượng còn được lịch sử tham chiếu.

Sao lưu database/cấu hình trước nâng cấp. Chạy init hiện hành để bổ sung key mới mà không thay credential đã có, rồi migrate và khởi động backend mới. Dừng writer cũ: bản cũ không biết kiểm đề nghị chờ hoặc hãng đã được chấp nhận.

Không hạ schema khi đã có lịch sử đổi hãng hoặc revision vận chuyển lớn hơn 0. Migration ngược chủ động từ chối để không mất thỏa thuận/kiểm toán. Dùng mã tương thích hoặc khôi phục bộ backup đã đối chiếu cùng dữ liệu đơn/kiện đang vận hành. Không xóa quyết định để ép downgrade.

Lịch sử nằm trong database nghiệp vụ, không phụ thuộc activity. Thao tác khóa hai tài khoản theo ID tăng dần trước đơn, shop, phần đơn và dữ liệu chuẩn bị; chỉ một quyết định được ghi cho đề nghị. Native read chạy ngoài khóa và quyền được kiểm lại trước ghi. Không có booking, native fulfillment, đổi phí checkout, trừ/hoàn tiền hoặc ký thay người mua. Vận hành riêng của fuzcake Delivery là hợp đồng khác, không được suy ra từ một đề nghị đổi hãng đã được chấp nhận.

## Điều phối fuzcake Delivery

Khi ACCEPTED, lịch REQUESTED chưa lấy của [fuzcake Delivery](FUZCAKE_DELIVERY.md) được hủy cùng transaction đổi hãng và có lịch sử DELIVERY_CHANGED; lỗi ở bước hủy/audit hoàn tác cả quyết định. Pending chặn nhận kiện; DECLINED/WITHDRAWN không hủy lịch cũ. Đã nhận kiện không được đổi hãng qua luồng này.

[Navigation](../../NAVIGATION.md)

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

Luồng nghiệp vụ chính thức do admin/seller vận hành được mô tả ở [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md), có API canonical và nguồn MANUAL/isDemo=false riêng. Các API có tên/cờ demo trong tài liệu này là luồng thử tương thích, không nâng cấp dữ liệu cũ. Giới hạn, quyền sở hữu, state/revision và retention gốc tiếp tục áp dụng cho luồng chính thức.

# Seller order slices and demo preparation

`apps.commerce.seller_orders` cung cấp danh sách phần hàng của từng gian hàng, tiếp nhận/đóng gói và bàn giao vận chuyển **mức demo**. source=SELLER_DEMO_WORKFLOW, isDemo=true, nativeWritePerformed=false. Dữ liệu line lấy từ Saleor, nhưng workflow local không xác nhận order native, tạo fulfillment, đổi stock/giá/payment, thu COD, gọi hãng vận chuyển hoặc tạo activity.

## Scope và bằng chứng

Seller active cần role SELLER, OrderSellerEntitlement thuộc mình và đúng owner store hiện tại. Không dùng product SKU, metadata, email hoặc owner ID client để suy quyền. Entitlement đã được chứng minh từ snapshot checkout trước native create trong [SELLER_REVIEWS](SELLER_REVIEWS.md); đơn cũ không có mapping không được gán lại theo catalog hiện tại.

Refresh query đúng native order đã server-bound, kiểm tra order/checkout/channel, rồi so product/variant/quantity với phần seller_snapshot của riêng store/seller. Phải có đúng toàn bộ quantities trong entitlement. Deleted/missing variant, quantity thay đổi hoặc không còn snapshot gây SELLER_ORDER_MAPPING_CHANGED; không trả nội dung của store khác hoặc tự sửa manifest. SKU chỉ là dữ liệu hiển thị, không là khóa quyền. Các query/variables được validate với [SDL Saleor 3.23.44](../../backend/apps/catalog/tests/fixtures/saleor-3.23.44.graphql).

Seller chỉ nhận tên/variant/SKU/quantity/unitPrice/totalPrice của line mình. Không order grand total, shipping charge, customer email/địa chỉ, contacts, raw native order/checkout/variant ID hoặc line của store khác. API này phục vụ demo pick/pack; không đủ để tự gửi hàng thật. Admin/superuser role ADMIN không tự được dùng API seller để vượt scope.

Store tạm nghỉ vẫn đọc/xử lý nghĩa vụ đơn cũ; store suspended chỉ đọc và bị hold khi advance. Account inactive hoặc không còn role SELLER không đọc/advance/replay. Customer chỉ xem tiến độ các store trên order của mình và các message công khai được seller chọn, không internal note, actor ID hoặc private price snapshot.

## API đọc và refresh

| Operation | Input | Kết quả |
| --- | --- | --- |
| `mySellerOrders` | first/beforeId/status/search opt | Page entitlement của seller, gồm item chưa refresh |
| `mySellerOrderSummary` | Không | Tổng toàn bộ inbox thuộc seller, không phụ thuộc cursor/filter, không gọi native |
| `mySellerOrder` | id:ID! req | Một phần đơn theo entitlement local |
| `mySellerOrderHistory` | id:ID! req | Event workflow local, tối đa bốn bước, có private note/slice snapshot |
| `myOrderSellerProgress` | orderId:ID! req | Customer-owned order; tiến độ các store đã có work snapshot, message công khai |
| `refreshMySellerOrder` | id:ID! req | Explicit native query, tạo/cập nhật fact snapshot; trả ok/changed/order/errors |

id của SellerOrder là **entitlement ID**, khác orderId và shipmentId. ID phải dương signed-64-bit, không null/rỗng. first bỏ qua/null dùng page_size, 1..page_size; beforeId bỏ qua/null bắt đầu mới nhất. status bỏ qua/null không lọc, nếu có nhận các stage trong bảng dưới. Page items/hasNextPage/endId theo id giảm, endId nullable khi trống.

Read queries không tự gọi Saleor hoặc tạo Work. Chưa có Work snapshot trả hasSnapshot=false, revision=0, snapshotRevision=0, observedAt=null, status NEW và REFRESH_REQUIRED. lines có thể lấy từ line_snapshot đã được chứng minh của chính entitlement; nếu chưa có proof thì lines=[] và itemCount cho biết số lượng trong phần hàng đã được ràng buộc. Cached lines không mở quyền advance; vẫn phải refresh native thành công. Không có sự kiện/bàn giao được suy ra từ một query. Refresh tạo NEW local work với revision=1/snapshotRevision=1; đây chỉ là cache observation. Refresh result changed=false nghĩa không chuyển workflow stage, không có nghĩa cache không đổi.

SellerOrder trả createdAt (thời điểm intent local), itemCount, id/orderId/storeId/number, status/revision/snapshotRevision/hasSnapshot, lines, nativeStatus/observedAt, source/lineSource/isDemo/nativeWritePerformed, holdReasons/canAdvance và shipmentId nullable. lineSource=SALEOR_ORDER_LINES. Các field/list khác không null; sku nullable theo native. snapshotRevision tăng khi payload native-status/timestamp/own-lines thay đổi; observedAt đổi mỗi refresh thành công. Workflow revision chỉ đổi khi seller advance. Lỗi refresh giữ snapshot/observedAt cũ.

`canAdvance` là gợi ý theo cache và local holds, không đảm bảo native chưa đổi. Mọi transition mới đều đọc native lại. Native timestamp cũ hơn cache đã biết bị CONFLICT, không ghi lùi. Event snapshot lưu đúng slice đã được seller dùng lúc thao tác, không raw IDs hoặc shared order data.

## Workflow và input

| Stage | Bước tiếp theo |
| --- | --- |
| NEW | ACCEPTED |
| ACCEPTED | PACKING |
| PACKING | READY_FOR_HANDOVER |
| READY_FOR_HANDOVER | HANDED_OVER |
| HANDED_OVER | Terminal; không reset hoặc nhảy bước |

Tất cả stage đều là **demo local**, không đồng nghĩa native Saleor order có cùng status. HANDED_OVER không phải DELIVERED, không tự tạo customer receipt hoặc quyền đánh giá. Không hỗ trợ split quantity/partial handover trong một entitlement; seller xử lý trọn phần hàng đã chứng minh.

`advanceMySellerOrder` cần session/CSRF và các input sau:

| Input | Kiểu / req-opt-def | Ràng buộc và null/default |
| --- | --- | --- |
| id | ID! / req | Entitlement local thuộc seller |
| clientReference | UUID! / req | UUID mới cho operation; giữ khi retry |
| expectedRevision | Int! / req | Số nguyên dương, đúng workflow revision đang xem |
| expectedSnapshotRevision | Int! / req | Số nguyên dương, đúng fact snapshot seller đã xem |
| status | String! / req | Stage kế tiếp trong bảng |
| demoAccepted | Boolean! / req | Phải true để nhận biết demo |
| message | String / opt-def | Bỏ qua `""`; null sai; 0..message_max_length; customer thấy |
| internalNote | String / opt-def | Bỏ qua `""`; null sai; 0..message_max_length; chỉ seller history thấy |
| carrier | String / opt-def | Bỏ qua `""`; null sai; HANDED_OVER cần có, tối đa 100 và theo demo shipping policy; các bước khác phải rỗng |
| trackingNumber | String / opt-def | Bỏ qua `""`; null sai; tối đa 255 và theo demo shipping policy; các bước khác phải rỗng |

Text trim, không ASCII control/newline. Không nhập PII hoặc ghi chú nội bộ vào message gửi customer. Stage req không có mặc định; bỏ qua/null bị GraphQL từ chối. Client không chọn owner, store, native ID, line quantities hoặc price trong transition.

Server kiểm tra snapshot/revision hiện có, query native ngoài locks, lưu fact cache mới, rồi kiểm lại identity/ownership/revision/holds trong transaction chuyển bước. Nếu native payload đổi, snapshot mới vẫn được giữ để UI đọc lại nhưng transition trả CONFLICT, không âm thầm dùng dữ liệu seller chưa xem. Một regular order refresh hoặc inquiry mới chen giữa fresh read và commit cũng được kiểm tra dưới order lock. Đây không phải native compare-and-swap, price lock hoặc distributed transaction; native có thể đổi sau query.

## Holds và yêu cầu hủy

| Hold | Ý nghĩa |
| --- | --- |
| REFRESH_REQUIRED | Chưa có snapshot hoặc order cache đã mới hơn slice snapshot |
| STORE_SUSPENDED | Store bị đình chỉ |
| CANCELLATION_REVIEW_REQUIRED | Có active customer inquiry hoặc active seller inquiry cho đúng entitlement |
| ORDER_REQUIRES_REVIEW | Placement CREATED_REVIEW_REQUIRED chưa có quy trình resolve riêng |
| NATIVE_STATE_REQUIRES_REVIEW | Native status không còn UNCONFIRMED/UNFULFILLED |
| BUYER_RECEIPT_ALREADY_CONFIRMED | Order đã có receipt xác nhận |

Customer inquiry chặn mọi store slice của order; seller inquiry chỉ chặn slice của chính store đó. Không trả lý do/người gửi/request ID của inquiry khác; seller chỉ thấy mã hold chung. Khi inquiry được rút/từ chối, hold tương ứng được bỏ; nếu native canceled thì native-state hold vẫn còn. [ORDER_CANCELLATIONS](ORDER_CANCELLATIONS.md) có luồng admin thực thi hủy COD bật riêng: seller inquiry chỉ đủ điều kiện khi chứng minh toàn bộ đơn thuộc shop đó. Execution SUBMITTING/UNKNOWN giữ toàn order, kể cả legacy shipment không có entitlement, không tự bỏ hold khi tắt API hoặc khi chưa có native proof.

## Bàn giao và hành trình demo

HANDED_OVER cần POLICY_DEMO_SHIPPING_ENABLED=true. Cùng một transaction tạo DemoShipment bound đúng entitlement/order, event đầu PICKED_UP, link Work.shipment và event workflow. Quota demo_shipping.max_shipments/order và độ dài carrier/tracking vẫn áp dụng, dùng chung order lock với admin tạo shipment. Lỗi bất kỳ event rollback cả Work stage/parcel/link, không báo bàn giao thành công giả.

Shipment trả source=SELLER_DEMO, isDemo=true, storeId đúng slice; admin-created shipment cũ vẫn ADMIN_DEMO/storeId=null. Customer xem qua myDemoShipments hiện có. Admin có permission shipping hiện có cập nhật IN_TRANSIT/OUT_FOR_DELIVERY/DELIVERED hoặc sự cố theo [DEMO_SHIPPING](DEMO_SHIPPING.md); seller không tự có quyền admin carrier updates. Linked parcel cũng dừng update khi có customer inquiry hoặc inquiry đúng seller entitlement đang active. Các shipment generic/admin cũ không bị gán lại store.

Demo picked-up/delivered không tạo native fulfillment, đánh dấu paid, thu COD, trừ stock thêm hoặc tạo verified review. Tạo yêu cầu hủy sau demo handover vẫn theo native pre-fulfillment policy: demo không được giả làm trạng thái giao thật để cấm hủy native. Linked demo progress sẽ bị hold trong lúc inquiry còn active.

## Retry, audit và lưu trữ

Nonce scope actor/work/payload; cùng UUID/payload retry trả Work hiện tại với changed=false, không query native lại hoặc tạo parcel trùng. Payload/status/snapshot revision khác với nonce cũ trả CONFLICT. expectedRevision là guard cho thao tác mới, không yêu cầu khớp lại khi replay đã commit. Role/store/scope/feature luôn được kiểm tra trước replay; replay là đọc kết quả cũ, không vượt store suspension để ghi mới.

Lock theo actor → order → work; không lấy customer account lock sau order lock. Work/Event và handover parcel/event commit chung; unique work/nonce/revision/shipment constraints cùng terminal state chặn lặp. Không hứa exactly-once cho carrier ngoài hệ thống. Bốn stage events giữ private snapshot/message/internal note theo order; không có API sửa/xóa audit, không phát event activity hoặc gửi tin bên ngoài ngầm. SQLite tests không thay PostgreSQL locking/live Saleor/Docker.

## Ví dụ

```graphql
query {
  mySellerOrders(first: 10) {
    items { id orderId status revision snapshotRevision hasSnapshot holdReasons }
    hasNextPage endId
  }
}
```

```graphql
mutation {
  refreshMySellerOrder(id: "3") {
    ok
    order { id revision snapshotRevision nativeStatus observedAt lines { productName sku quantity } }
    errors { code field message }
  }
}
```

```graphql
mutation {
  advanceMySellerOrder(
    id: "3", clientReference: "e2bd6d95-7ead-491e-a21a-ff9334d78674"
    expectedRevision: 1, expectedSnapshotRevision: 1
    status: "ACCEPTED", demoAccepted: true
    message: "Demo order accepted for preparation."
  ) { ok changed order { status revision snapshotRevision } errors { code field message } }
}
```

Gửi PACKING và READY_FOR_HANDOVER với UUID mới, các revision vừa nhận. HANDED_OVER thêm carrier="Demo Carrier", trackingNumber="DEMO-TRACK-1". Customer đọc myOrderSellerProgress(orderId:...), chỉ có storeId/storeName/status/source/isDemo/shipmentId/events{status,message,createdAt}; không private snapshot/internalNote.

## Cấu hình và triển khai

Merge env template qua devctl init, giữ secrets/data, devctl up áp dụng commerce migration 0007. Migration chỉ thêm Work/Event/link store cho demo shipment, không tự tạo Work/backfill seller ownership hoặc gửi hàng. Chính sách ở backend/config/modules/seller_orders.toml, publicConfig.sellerOrders xuất các trường tương ứng.

| Biến POLICY_SELLER_ORDERS_* | Mặc định template | Giới hạn |
| --- | --- | --- |
| ENABLED | true | boolean |
| PAGE_SIZE | 20 | 1..100 |
| MAX_LINES | 100 | 1..100 / slice |
| MESSAGE_MAX_LENGTH | 1000 | 1..3000 |

Biến policy phải có và không rỗng/null. max_lines cần phù hợp với giới hạn order hiện hữu; client không được hạ/tăng bound server. Seller workbench không phụ thuộc cổng review/cancellation để đọc dữ liệu đã có; active cancellation records vẫn hold dù API inquiries đang tắt. Customer progress cần orders.history_enabled. Handover và admin demo tracking cần cổng demo shipping riêng.

SELLER_ORDER_STATE: nhảy stage/terminal. SELLER_ORDER_HOLD: cần xử lý hold trước ghi mới. SELLER_ORDER_MAPPING_CHANGED: dữ liệu native không chứng minh đúng historical slice. SELLER_ORDER_DEMO_ACK_REQUIRED: demoAccepted chưa true. CONFLICT: stale workflow/fact snapshot/nonce; FEATURE_DISABLED/DEMO_SHIPMENT_LIMIT theo cổng/quota handover. Provider error không đổi stage hoặc giả ship thành công.

## Aggregate store reports

[ORDER_REPORTING](ORDER_REPORTING.md) đọc same-version entitlement line facts hoặc own work snapshot đã prove để tính own-store aggregates. Seller refresh vẫn là thao tác tường minh; report không query native ngầm. Demo handover count đứng riêng, không được tính là native payment hoặc tiền đã về.

## Official handover and participant holds

API MANUAL `recordMySellerOrderPreparation` yêu cầu trackingNumber và handoverReference (mã biên nhận/tham chiếu thông thường, 1..255 ký tự) khi HANDED_OVER; evidenceReference:UUID cũ vẫn được chấp nhận thay thế. Carrier lấy từ snapshot checkout đã được người mua xác nhận khi có, không chọn lại từ cấu hình shop hiện tại. shippingFee/shippingCurrency chỉ bắt buộc khi không phải thỏa thuận người nhận trả hãng ngoài checkout; không mặc định phí bằng 0. Tracking là chuỗi mã vận đơn, không phải UUID.
Các bước khác bỏ qua/null shippingFee và shippingCurrency rỗng. SellerOrder và customer progress có displayStatus,
shippingFee nullable và shippingCurrency; dữ liệu bàn giao cũ không có phí giữ null. ACCEPTED/PACKING tự trả
CONFIRMED_PREPARING, HANDED_OVER trả HANDED_TO_CARRIER. Đây là trạng thái nội bộ, không native fulfillment.
ORDER_COMPLAINT_OPEN giữ đúng slice; PAYMENT_HOLD_REQUIRED giữ đơn HELD_TRANSFER chưa có tiền HELD.
Hold giữ hiệu lực dù governance write gate bị tắt. [ORDER_GOVERNANCE](ORDER_GOVERNANCE.md) có contract chi tiết;
[HELD_TRANSFERS](HELD_TRANSFERS.md) mô tả payment gate.


## Truy vấn proof và hộp đơn hàng trên builtin frontend

Luồng kiểm tra phần hàng seller/cancellation/governance dùng PROOF_READ có variant {id product {id}}. Core READ của buyer intentionally không chứa các field proof này. Thiếu variant do đọc sai selection không được nhầm với một native variant thực sự đã bị xóa. Provider fixture đã được sửa để bỏ field variant khỏi core CREATE/READ/FIND, thay vì trả field không được truy vấn; regression tests kiểm tra seller refresh dùng đúng proof document.

mySellerOrderSummary trả total, new, preparing, ready, handedOver, reviewRequired cho đúng scoped seller. new gồm Work NEW hoặc chưa có Work; preparing gồm ACCEPTED/PACKING. Counts dùng dữ liệu local đã liên kết và không phụ thuộc trang/từ khóa. mySellerOrders nhận thêm status PREPARING để lọc nhóm ACCEPTED/PACKING; các transition vẫn chỉ nhận stage thật. search tối đa 120 ký tự, trim khoảng trắng, tìm số order (có thể có #), nội dung line proof/cache của chính seller. Không tìm trong contact, toàn bộ shared order hoặc phần hàng store khác.

Seller studio mở mặc định Orders to fulfill; /seller/orders cũng vào inbox. Có số đơn chờ xác nhận ở overview/tab badge, bốn thẻ tổng, tìm kiếm, bộ lọc stage, thời điểm đặt, sản phẩm/SKU/số lượng/tổng từng dòng của shop, carrier/tracking và nút Manage theo số order. Cursor inbox độc lập với inventory và có Previous/Next. Đơn NEW được đánh dấu cần xác nhận cho tới khi seller chủ động accept.

Summary và danh sách tự đọc lại khoảng 30 giây khi trang đang hiện; danh sách dừng poll khi đang quản lý đơn để giữ form. Refresh thủ công và focus cửa sổ cũng tải trạng thái mới. Khi xem trang cũ, số chờ xác nhận vẫn tính trên toàn bộ inbox; Show awaiting orders xóa tìm kiếm và quay về trang đầu của nhóm NEW. Không tự thay đổi stage hoặc đánh dấu đã đọc/đã xử lý khi poll.

Manage mở các món đã lưu ngay, sau đó refresh proof trước khi cho advance. Lỗi một order ở modal có nút refresh lại và không che bảng inbox. Các bước Accept order → Start packing → Mark ready for carrier → Record handover dùng API MANUAL hiện có, operationsConfirmed và revision/snapshotRevision mới. Hold, evidence, carrier/tracking, policy và provenance vẫn được backend kiểm tra; không biến preparation thành thanh toán hoặc native fulfillment. Notification assignment hiện có dẫn tới seller studio và vì vậy mở inbox mặc định.


## Giá, hãng vận chuyển và mã bàn giao

Generator giữ đầy đủ net/gross {amount currency} cho TaxedAmount/TaxedMoney khi bị giới hạn độ sâu của các selection khác. Vì vậy mySellerOrders/mySellerOrder/refreshMySellerOrderRecord/recordMySellerOrderPreparation trả đơn giá và tổng dòng thật, không chỉ __typename. Không tính lại giá bằng catalog hiện tại hoặc hard-code tiền ở client.

SellerOrder bổ sung selectedCarrierCode/selectedCarrierName, deliveryOptionName/deliveryInstructions/deliveryFeeNotice/deliveryFeePayer và handoverReference (private trong seller scope). Các field delivery lấy điều kiện checkout của đúng shop, hoặc phương án mới đã được chính người mua chấp nhận qua [CARRIER_CHANGES](CARRIER_CHANGES.md); không đọc lại option shop đã sửa. deliveryRevision cho biết số lần thay đổi đã được chấp nhận. Đề nghị còn chờ cho phép tiếp tục chuẩn bị nhưng chặn bàn giao; chấp nhận làm tăng work revision để biểu mẫu cũ phải tải lại. Handover có carrier trống được server điền từ snapshot; carrier được gửi khác hãng đã được người mua xác nhận bị VALIDATION_INVALID tại carrier. Tên chính thức và code tương đương được chuẩn hóa. Đơn cũ không có carrier snapshot tiếp tục yêu cầu chọn hãng tường minh.

Trong UI, agreed shipping company là read-only khi có lựa chọn checkout. Seller chỉ nhập trackingNumber (mã vận đơn) và số biên nhận/mã tham chiếu bàn giao, rồi xác nhận thực tế. Không gửi chuỗi này vào scalar UUID. Migration commerce.0019 thêm DemoShipment.handover_reference và mở constraint MANUAL cho phép UUID evidence cũ hoặc mã tham chiếu mới không rỗng; DEMO không được mang handover_reference. Không tự tạo UUID hoặc giả chứng từ để vượt validation. Reference text không được thêm vào customer progress; carrier/tracking và link hãng chính thức vẫn dùng record đã lưu.

Reference, carrier và tracking tham gia binding cùng revision/snapshotRevision, nên retry cùng payload không tạo shipment thứ hai; thay reference của cùng nonce bị CONFLICT. Các record/UUID cũ giữ nguyên. Builtin setup bật shared shipment ledger để ghi MANUAL handover; không sinh shipment hoặc xác nhận giao hàng tự động.

## Điều phối fuzcake Delivery

Đối với phương án FUZCAKE_DELIVERY, API advance MANUAL không nhận bàn giao trực tiếp. Người bán tạo lịch lấy; Admin fuzcake dùng [FUZCAKE_DELIVERY](FUZCAKE_DELIVERY.md) để xác nhận lấy kiện và đồng bộ HANDED_OVER, tracking, phí trong cùng transaction. Hãng khác giữ luồng hiện tại. Không suy courier delivered thành buyer receipt hoặc thanh toán.

## Mua hàng bằng credit fuzcake

Đơn FUZCAKE_WALLET cần payment HELD hoặc RELEASED để đủ funding; RESERVED/VOIDED/REFUNDED không bỏ qua hold bằng cách tắt feature. Xem [WALLET_ORDER_PAYMENTS](WALLET_ORDER_PAYMENTS.md) về native proof, credit riêng và complaint latch. Wallet credit không làm native isPaid thành true.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

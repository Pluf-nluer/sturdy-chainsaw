[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Nghiệp vụ chính thức do người vận hành thực hiện

Các thao tác kiểm duyệt, tiếp nhận, chuẩn bị đơn và ghi nhận thực tế do admin/seller thực hiện là nghiệp vụ
chính thức của nền tảng. API chính thức lưu mode=MANUAL, trả isDemo=false và nguồn tương ứng. Admin
chịu trách nhiệm về nội dung đã kiểm tra; lịch sử ghi rõ thời gian, revision, actor và tham chiếu bằng chứng.
Tích hợp trực tiếp với ngân hàng, SMS, carrier hoặc xác minh chứng nhận là khả năng riêng, không được
suy ra từ việc admin nhập một bản ghi.

## Nguồn dữ liệu và phạm vi

| Nghiệp vụ | API chính thức / nguồn | Giới hạn có ý nghĩa |
|---|---|---|
| Đề xuất và admin duyệt điều lệ đấu giá | createMyAuctionPlan…reviewAuctionPlan / AUCTION_CONFIGURATION | Quyết định CONFIGURATION_ONLY có hiệu lực trong hồ sơ cấu hình; không mở live bid/giữ tiền/đặt tồn kho |
| Công bố, gỡ, kiểm duyệt, tìm và theo dõi cấu hình | publishMyAuctionPreview…hideAuctionPreview / AUCTION_CONFIGURATION_PUBLICATION | Công bố thông tin đã duyệt, biddingEnabled=false; không phải phiên đấu giá tài chính đang chạy |
| Seller nhận, đóng gói và bàn giao đơn | refreshMySellerOrderRecord, recordMySellerOrderPreparation / SELLER_ORDER_PREPARATION | Bản ghi chuẩn bị thực tế theo native-bound store slice; không thay native fulfillment/paid |
| Admin ghi nhận hành trình đơn | adminCreateShipmentRecord, adminRecordShipmentProgress / ADMIN_MANUAL hoặc SELLER_MANUAL | Sổ vận hành chính thức do người nhập; carrierVerified=false, nativeFulfillmentCreated=false |
| Admin tiếp nhận kết quả grading | adminRecordGradingResult / OPERATOR_MANUAL | Kiểm thẻ/báo cáo và mã bằng chứng; certificateVerified=false cho đến khi có xác minh riêng |
| Chủ hồ sơ xem, xác nhận/tranh chấp kết quả | decideMyGradingResult | Quyết định chính thức trên report MANUAL; xử lý tiếp theo vẫn cần thao tác tường minh |
| Yêu cầu, đóng gói, bàn giao và báo cáo hành trình trả thẻ | requestMyGradingReturn…adminProgressGradingReturn / GRADING_RETURN_MANUAL | Admin ghi sự kiện đã thực hiện/quan sát; không gọi carrier booking hoặc tạo vận đơn qua API bên ngoài |
| Chủ hồ sơ xác nhận nhận lại thẻ | confirmMyGradingReturn | physicalReceiptConfirmed=true là xác nhận của chính owner, không suy từ DELIVERED do admin báo |

Dữ liệu demo cũ giữ nguyên mode=DEMO, source và isDemo=true. Migration không nâng cấp một báo cáo
mô phỏng thành chứng cứ thật. API demo vẫn dành cho thử nghiệm/lịch sử; API chính thức từ chối sửa đối
tượng demo và ngược lại. Muốn vận hành thật phải khởi tạo hồ sơ thật qua API chính thức, không tái dùng
nonce hoặc đổi nhãn bản ghi thử. Mọi quota cũ vẫn tính dữ liệu retained, không xóa lịch sử để vượt cap.

Các luồng phụ thuộc dịch vụ bên ngoài giữ nguồn thử riêng:

| Luồng | Lý do giữ demo/sandbox |
|---|---|
| VNPAY sandbox và lịch sử IPN thử | Ngân hàng/PSP bên ngoài; admin không thay chữ ký, xác nhận tiền hoặc settlement |
| OTP trong inbox giả lập | Cần nhà cung cấp SMS để xác minh việc nhận SMS thật; không phải tác vụ kiểm duyệt admin |
| Local auction simulator: bảo đảm, bid, leader, close/release, rút giá | Toàn bộ dữ liệu đầu vào là giá và bảo đảm giả, không có PSP hold, native stock reservation hoặc real order; quyết định admin trên bid giả không biến nó thành nghĩa vụ tiền thật |
| Seed, fixture và API demo tương thích | Dữ liệu mô phỏng có nguồn riêng; nghiệp vụ admin thực tế dùng API MANUAL tương ứng |

Không có cách dùng permission admin để bỏ gate local/DEBUG của simulator, tạo real funds hoặc đặt
certificateVerified=true. Simulator từ chối lấy publication MANUAL làm nguồn; môi trường thử cần plan/
publication DEMO riêng. Định danh thủ công, duyệt hồ sơ grading, biên bản intake, outbound batch và
kiểm duyệt nội dung vốn là tác nghiệp chính thức, không phụ thuộc nhãn demo của kết nối bên ngoài.

## Cấu hình và quyền

`.env.template` → `backend/config/modules/manual_operations.toml` → core.policy là nguồn cấu hình.
POLICY_MANUAL_OPERATIONS_ENABLED=false mặc định; bật true để cho phép tạo/cập nhật nghiệp vụ MANUAL.
Cổng module gốc cũng phải bật. Grading results có cổng ghi riêng POLICY_GRADING_RESULTS_MANUAL_ENABLED
và POLICY_GRADING_RESULTS_ENABLED theo [GRADING_RESULTS](GRADING_RESULTS.md).

Tắt cổng tạo MANUAL không xóa/chuyển nguồn dữ liệu đã có. Query lịch sử tiếp tục theo cổng module/quyền;
owner có thể hủy plan/publication, unfollow hoặc kết thúc yêu cầu trả đã tồn tại. Admin progress, seller
refresh/advance và tạo mới vẫn cần gate MANUAL. publicConfig.manualOperations.enabled hướng dẫn client;
server kiểm lại mọi thao tác. Các cờ isDemo trong publicConfig.auctionPlans/auctionPreviews/gradingReturns
là tương thích với API demo cũ; nguồn của từng bản ghi mới quyết định isDemo thực tế.

| Vai trò | Quyền bắt buộc |
|---|---|
| Seller tạo/edit/submit/cancel plan hoặc công bố own approved plan | Active SELLER, ownership/store/product/native visibility; permission như module gốc |
| Admin duyệt plan MANUAL | auctions.review_auction_plans và auctions.review_manual_auction_plans; cấm tự duyệt |
| Admin ẩn publication MANUAL | auctions.moderate_auction_previews và auctions.moderate_manual_auction_previews; cấm tự kiểm duyệt nguồn của mình |
| Admin đọc riêng plan/publication | view_auction_plans / view_auction_previews như module gốc; projection trả đúng nguồn |
| Admin tạo/cập nhật shipment MANUAL | commerce.manage_manual_shipments; active ADMIN và không là customer của order đó |
| Admin xem shipment/order discovery MANUAL | commerce.view_manual_shipments |
| Seller chuẩn bị/bàn giao | Active SELLER, own historical entitlement, fresh native line proof, không có cancellation hold |
| Admin đọc/xử lý grading return MANUAL | grading.manage_manual_grading_returns; cấm xử lý hồ sơ chính mình |
| Owner xem/yêu cầu/hủy/xác nhận return | Own submission/address/latest confirmed MANUAL result, các điều kiện của GRADING_RETURNS |

Migration chỉ thêm permission, không tự cấp cho operator demo hoặc người dùng hiện có. Cần áp dụng
auctions 0005, commerce 0009, grading 0009; dùng devctl init để merge biến còn thiếu và devctl up để áp
migration, giữ env/secrets/data. Cột mode mặc định DEMO dành cho dữ liệu cũ; API MANUAL ghi tường minh.
Constraint kiểm mode và yêu cầu shipment MANUAL có bằng chứng ban đầu. Không đổi native Saleor tables.

## Input chung và bảo toàn dữ liệu

operationsConfirmed:Boolean! phải true, không null/default. Nó xác nhận thông tin/thao tác thực tế do
caller chịu trách nhiệm, thay demoAccepted của API cũ. Riêng refresh, query và unfollow không có cờ này
vì không khẳng định một thao tác vật lý; publish vẫn cần publicAccepted=true. Người dùng không được
truyền mode/source/actorId/ownerId hoặc cờ verification. Mọi field lạ bị GraphQL từ chối.

evidenceReference:UUID! bắt buộc cho admin tạo shipment và mỗi lần ghi tiến trình shipment/return.
Riêng seller HANDED_OVER nhận handoverReference:String là số biên nhận/mã tham chiếu bàn giao (trim, 1..255 ký tự), hoặc evidenceReference:UUID theo contract cũ. UI dùng mã tham chiếu thông thường; không yêu cầu người bán nhập UUID. Các bước chuẩn bị khác phải bỏ qua/null hai field này. Reference được lưu trong shipment MANUAL và tham gia idempotency digest; không tự fetch hay xác minh chứng từ. Các flow admin/return khác vẫn giữ evidenceReference:UUID như cũ. UUID evidence của timeline chỉ trả cho admin tương ứng, buyer nhìn field null. Handover reference text được trả cho seller đúng scope và admin vận hành; không trả nội dung này trong customer progress hoặc shipment view của buyer. Các input text là plain text
có trim/giới hạn của module gốc, không đưa thông tin khách khác hoặc credential vào message công khai.

UUID nonce phải giữ nguyên khi retry cùng payload. Mode/evidence tham gia binding của API chính thức;
nonce cũ dùng sai mode/khác payload trả CONFLICT hoặc WORKFLOW_MODE. Quyền/active/expiry vẫn được
kiểm trên retry. Revision/state/window, native visibility/line binding, chronology, quota và cancellation
holds của luồng gốc tiếp tục áp dụng; lỗi audit rollback cả business state và bản ghi liên quan.

Plan mode cố định sau tạo; publication/follow kế thừa mode plan. SellerWork mode cố định khi refresh lần
đầu; các refresh sau không đổi nguồn hoặc xóa event. Khi chưa có work, source=UNRECORDED/isDemo=false,
hasSnapshot=false: query không tạo hồ sơ chuẩn bị. Handover MANUAL atomically tạo đúng một shipment
ledger MANUAL của store slice, audit kèm bằng chứng, không native fulfill hoặc trừ tồn kho.

Grading return MANUAL chỉ nhận latest confirmed result MANUAL có lựa chọn RETURN_DOMESTIC, đủ thẻ
và không có issue. DEMO chỉ nhận DEMO. Các trạng thái, tracking lock sau dispatch, owner address snapshot,
terminal retention và cleanup giữ như module gốc; cleanup xóa cả evidence UUID của timeline khi hết hạn.
DELIVERED là báo cáo của admin, OWNER_CONFIRMED là lời xác nhận của owner. realShipmentCreated=false
vì hệ thống không tự booking carrier; không coi điều đó là đã hoàn tiền, tính phí hay sửa kết quả grading.

## Hợp đồng API chính thức

Dấu ! là req/không null/không default. Các argument còn lại là opt; mặc định chuỗi rỗng hoặc false chỉ
khi bảng ghi rõ. Bỏ qua beforeId/search/currency/status/first không thêm filter hoặc dùng page size của
module. UUID/ID/revision, cấu hình plan, text/decimal và limits giữ contract ở tài liệu module gốc.

| API | Arguments |
|---|---|
| createMyAuctionPlan | clientReference:UUID!, input:AuctionConfigurationInput!, operationsConfirmed:Boolean!, productId:UUID! |
| editMyAuctionPlan | clientReference:UUID!, expectedRevision:Int!, id:ID!, input:AuctionConfigurationInput!, operationsConfirmed:Boolean! |
| submitMyAuctionPlan | clientReference:UUID!, expectedRevision:Int!, id:ID!, operationsConfirmed:Boolean! |
| cancelMyAuctionPlan | clientReference:UUID!, expectedRevision:Int!, id:ID!, operationsConfirmed:Boolean! |
| reviewAuctionPlan | clientReference:UUID!, decision:String!, expectedRevision:Int!, id:ID!, message:String!, operationsConfirmed:Boolean! |
| publishMyAuctionPreview | clientReference:UUID!, expectedPlanRevision:Int!, operationsConfirmed:Boolean!, planId:ID!, publicAccepted:Boolean! |
| withdrawMyAuctionPreview | clientReference:UUID!, expectedRevision:Int!, id:UUID!, operationsConfirmed:Boolean! |
| hideAuctionPreview | clientReference:UUID!, expectedRevision:Int!, id:UUID!, operationsConfirmed:Boolean!, reason:String! |
| followAuctionPreview | clientReference:UUID!, id:UUID!, operationsConfirmed:Boolean! |
| unfollowMyAuctionPreview | id:ID! |
| adminCreateShipmentRecord | carrier:String!, clientReference:UUID!, evidenceReference:UUID!, operationsConfirmed:Boolean!, orderId:ID!, trackingNumber:String='' |
| adminRecordShipmentProgress | clientReference:UUID!, evidenceReference:UUID!, expectedRevision:Int!, id:ID!, location:String='', message:String='', occurredAt:DateTime!, operationsConfirmed:Boolean!, status:String! |
| refreshMySellerOrderRecord | id:ID! |
| recordMySellerOrderPreparation | carrier:String='', clientReference:UUID!, evidenceReference:UUID, handoverReference:String='', expectedRevision:Int!, expectedSnapshotRevision:Int!, id:ID!, internalNote:String='', message:String='', operationsConfirmed:Boolean!, status:String!, trackingNumber:String='' |
| requestMyGradingReturn | addressId:ID!, clientReference:UUID!, confirmAddress:Boolean!, expectedSubmissionRevision:Int!, operationsConfirmed:Boolean!, submissionId:ID! |
| adminProgressGradingReturn | carrier:String='', clientReference:UUID!, evidenceReference:UUID!, expectedRevision:Int!, id:ID!, location:String='', message:String!, observedAt:DateTime!, operationsConfirmed:Boolean!, status:String!, trackingNumber:String='' |
| cancelMyGradingReturn | clientReference:UUID!, expectedRevision:Int!, id:ID!, operationsConfirmed:Boolean! |
| confirmMyGradingReturn | clientReference:UUID!, expectedRevision:Int!, id:ID!, operationsConfirmed:Boolean! |
| auctionPreviews | beforeId:UUID, search:String, currency:String |
| auctionPreview | id:UUID! |
| myAuctionFollows | beforeId:ID, includeUnfollowed:Boolean=False |
| adminShipmentOrders | first:Int, beforeId:ID |
| adminShipmentRecords | orderId:ID! |
| myShipmentRecords | orderId:ID! |
| myGradingReturns | beforeId:ID, status:String |
| adminGradingReturns | beforeId:ID, status:String |
| myGradingReturn | id:ID! |
| adminGradingReturn | id:ID! |

## Ví dụ ghi nhận hành trình chính thức

```graphql
mutation RecordProgress($id: ID!, $nonce: UUID!, $proof: UUID!, $at: DateTime!) {
  adminRecordShipmentProgress(
    id: $id clientReference: $nonce expectedRevision: 1 status: "PICKED_UP"
    occurredAt: $at operationsConfirmed: true evidenceReference: $proof
    location: "Reported pickup location" message: "Pickup checked against the handover record."
  ) {
    ok changed shipment { id source isDemo revision carrierVerified nativeFulfillmentCreated }
    errors { code field message }
  }
}
```

Ghi nhận thao tác đã thực hiện; không dùng các API MANUAL để điền dữ liệu giả lên hồ sơ thật. Owner đọc
myShipmentRecords/myGradingReturns; admin dùng adminShipmentRecords/adminGradingReturns với quyền
riêng. API demo cũ tiếp tục có tên/cờ demo để client không vô tình đổi nguồn dữ liệu.

## Lỗi và tính toàn vẹn dữ liệu

WORKFLOW_MODE yêu cầu chọn API đúng nguồn đã lưu; OPERATION_ACK_REQUIRED yêu cầu
operationsConfirmed=true. CONFLICT áp dụng nonce/payload/evidence/revision. Lỗi domain về state, quota,
visibility, chronology, unresolved issues và auth giữ registry của module tương ứng; tên mã lỗi legacy có
chữ DEMO_SHIPMENT vẫn dùng cho state/quota chung để giữ tương thích, không quyết định isDemo dữ liệu.

Khóa, unique constraints và audit áp dụng trong transaction local, không là transaction xuyên Saleor. Chỉ ghi trạng thái MANUAL khi operator có căn cứ đúng hành động; dữ liệu demo không xác nhận giao hàng, chuyển tiền hoặc chứng nhận thật.

Tài liệu liên quan: [AUCTION_PLANS](AUCTION_PLANS.md), [AUCTION_PREVIEWS](AUCTION_PREVIEWS.md),
[SELLER_ORDERS](SELLER_ORDERS.md), [DEMO_SHIPPING](DEMO_SHIPPING.md),
[GRADING_RESULTS](GRADING_RESULTS.md), [GRADING_RETURNS](GRADING_RETURNS.md).

## Lưu kho và bàn giao thẻ

[WAREHOUSE](WAREHOUSE.md) là nghiệp vụ chính thức từ kết quả MANUAL/HOLD: owner đồng ý phí/thời hạn trước admin RECEIVE, review gia hạn và thực hiện bàn giao có bằng chứng; owner xác nhận nhận lại. Không mô phỏng custody hoặc tự thu phí, tính late fee, tạo stock/listing/carrier shipment.

## Yêu cầu đăng bán sau grading

[GRADING_LISTINGS](GRADING_LISTINGS.md) cung cấp owner intent và admin review chính thức tạo draft thuộc Store nguồn; cần quyền review grading và catalog.manage_all_products khi APPROVED. Grade/certificate chỉ là report chưa xác minh, không tự stock/publication/payment.

## International grading return parcels

[GRADING_RETURN_BATCHES](GRADING_RETURN_BATCHES.md) bổ sung actual dispatch/progress với dedicated permission, operationsConfirmed và private evidence UUID. Không tạo shipment với carrier hoặc xác minh cert; package receipt riêng content/result review.

## COD cash collection records

[COD_COLLECTIONS](COD_COLLECTIONS.md) bổ sung sổ thu đủ tiền mặt COD thực tế sau customer receipt/native fulfillment, có quyền riêng, bằng chứng, revision và correction bởi admin khác. Không tự đánh dấu Saleor paid, hoàn tiền hoặc quyết toán seller.

[COD_NATIVE_POSTING](COD_NATIVE_POSTING.md) là bước native accounting của COD thực tế: quyền và gate riêng, reviewer khác recorder, amount server-bound, correlation proof, unknown outcome chỉ đối chiếu đọc. Không gọi PSP để thu thêm tiền.

## Handover, complaints and held funds

Canonical seller handover cần shippingFee/shippingCurrency, trackingNumber không rỗng và bằng chứng.
[ORDER_GOVERNANCE](ORDER_GOVERNANCE.md) bổ sung counterparty cancellation consent, complaint/thread
và displayStatus tự suy. [HELD_TRANSFERS](HELD_TRANSFERS.md) ghi custody đã được operator xác minh,
confirmation hai bên và điều kiện authorize disposition, không PSP authorization hoặc bank transfer tự động.

## Điều phối fuzcake Delivery

[FUZCAKE_DELIVERY](FUZCAKE_DELIVERY.md) có quyền điều phối riêng, profile fuzcake và nguồn ghi nhận riêng. Admin quản lý hãng có thể ghi nhận kiện của đơn mình mua; đây không phải xác nhận nhận hàng, đồng thuận tài chính hoặc quyền ký thay buyer. API MANUAL chung từ chối sửa kiện courier đã liên kết.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

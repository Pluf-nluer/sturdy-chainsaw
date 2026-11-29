[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Yêu cầu đăng bán thẻ sau grading

Luồng chính thức nối kết quả grading đã xác nhận LIST_FOR_SALE với yêu cầu đăng bán một thẻ và bản
nháp catalog thuộc gian hàng của chủ thẻ. source=MANUAL_GRADING_LISTING_REQUEST, isDemo=false.
APPROVED tạo ManagedProduct local có desiredPublished=false/syncStatus=PENDING, chưa có native ID.
Owner dùng luồng [PRODUCT_MANAGEMENT](PRODUCT_MANAGEMENT.md) hiện có để đồng bộ, cấu hình stock,
kiểm tra và công bố riêng. Không tự thu phí, chuyển custody, giữ stock hoặc xác thực chứng nhận.

## Điều kiện và nguồn dữ liệu

Caller tạo request phải active SELLER và có Store active, không suspended của chính mình; Admin Persona có grant fuzcake ở mục GradeSubmit cũng được dùng shop của chính mình. Customer chưa
có gian hàng cần hoàn tất onboarding seller hiện có; chọn LIST_FOR_SALE không tự nâng role hoặc tạo
Store. Owner vẫn được xem/rút yêu cầu cũ khi role thay đổi, miễn account active và còn private retention.

Nguồn là latest confirmed result OPERATOR_MANUAL của chính caller, owner decision CONFIRM với
requestedAction=LIST_FOR_SALE. Report phải không có unresolved issue, đủ thẻ thực nhận và identityMatches,
BatchMember còn active. Chặn source DEMO, HOLD, RETURN_DOMESTIC, source của người khác hoặc report
chưa xác nhận. Không nhận tên thẻ/grade/certificate từ client; cardReference phải khớp physical manifest.
Mỗi request chọn đúng một thẻ; các thẻ khác trong cùng report có thể tạo request riêng.

Request không lấy thẻ đã có storage holding hoặc return request không CANCELLED. Không âm thầm
chuyển custody từ kho/trả thẻ sang bán. Grading submission/result/owner decision giữ nguyên khi tạo
request hoặc draft; RESULT_CONFIRMED không bị gọi thành đã bán hay đã công bố.

myGradingListingOffer kiểm Store/source và đọc channel bằng fixed query catalog đã pin. Output chỉ có
currency đang active, không đưa native channel ID/token cho client. HMAC offerDigest ràng buộc user,
submission/result/revision, Store, channel ID/currency và điều khoản hiện hành. Owner echo digest và
submissionRevision trước khi gửi giá/metadata. Server đọc lại channel và kiểm nguồn trong transaction;
đổi channel/terms hoặc stale revision bị từ chối, không tự đổi giá hay gian hàng.

## Giá và bản nháp

Giá là **desired listing price** bằng currency của channel, độc lập currency/phí dịch vụ grading. Không
FX: nếu grading dùng USD nhưng channel bán là VND, owner nhập giá VND tường minh. price là decimal
string dương, tối đa 32 ký tự và 1000000000000, VND scale 0, USD/EUR scale 2. Không float, NaN/Infinity,
phần lẻ vượt scale hoặc giá 0/âm. Giá được canonicalize trước nonce binding.

Owner chọn condition/language từ presets của catalog, không tự suy từ grade. title optional bỏ qua/""
thì dùng tên thẻ đã nhận; effective title phải vừa name limit catalog. sellerNote riêng giữa owner/admin,
không đưa vào product description. Giá/title/currency/condition/language và Store không sửa tại chỗ;
muốn đổi pending intent, owner withdraw rồi tạo request mới bằng nonce/offer mới.

Admin APPROVED cần quyền grading và catalog, kiểm thẻ/thông tin owner với evidence UUID, chọn
productTypeId phù hợp. Server gọi catalog.save_intent trong cùng transaction với request/event. Draft
có kind=SINGLE, SKU server-generated ổn định theo request UUID, owner Store đúng nguồn, price và
metadata đã được owner chọn. Description chỉ chép organization, reported grade và certificate reference,
đồng thời ghi authenticity chưa xác minh; không lấy ảnh intake cũ làm ảnh thẻ sau grading. Có thể ghi
thẻ UNGRADED đã nhận đúng danh tính, không bịa điểm/chứng nhận cho nó.

ManagedProduct thêm expectedCurrency đọc được, cố định theo request currency và không có trong
ProductInput. synchronize kiểm currency channel lại **trước mutation đầu tiên**; khác currency trả
CATALOG_CURRENCY_MISMATCH, không diễn giải lại số tiền. Product cũ có expectedCurrency=null ở API
(blank trong database), không bị migration đoán currency hoặc đổi giá. Stock/publication/tình trạng
native của product vẫn do catalog/Saleor quyết định theo quyền hiện có.

Request trả draftCreated=true sau APPROVED; nativeWritePerformed=false/publicationPerformed=false/
inventoryReserved=false/certificateVerified=false mô tả tác vụ của workflow này. Flags không tự đổi khi
product sau đó được đồng bộ/công bố; muốn đọc trạng thái mong muốn hiện tại dùng managedProducts
và kiểm native theo catalog. APPROVED không có nghĩa đang công khai hay mua được.

## Quyền và vòng đời

| Actor | Quyền |
|---|---|
| Active SELLER + own active Store | Đọc offer và tạo request trên own confirmed LIST_FOR_SALE report |
| Active owner | Đọc own request/history/list và withdraw PENDING |
| ADMIN + grading.view_grading_listing_requests | Đọc danh sách/chi tiết staff, trừ request của chính mình |
| ADMIN + grading.review_grading_listing_requests | Review APPROVED/REJECTED của người khác |
| Admin APPROVED | Cần thêm catalog.manage_all_products để tạo product trong Store owner |

Không dùng is_staff hoặc role string để thay permission; migration không tự cấp quyền. Reviewer không
được tự duyệt request, kể cả có mọi permission/superuser. REJECTED không cần quyền tạo catalog vì
không tạo draft. Auth/active/permissions được đọc lại trên retry và trong transaction commit.

| Hiện tại | Thao tác | Kết quả |
|---|---|---|
| Chưa có | Owner tạo, nguồn/offer/giá hợp lệ | PENDING, revision 1, chưa có draft |
| PENDING | Owner withdraw | WITHDRAWN, revision 2 |
| PENDING | Admin REJECTED | REJECTED, revision 2, không draft |
| PENDING | Admin APPROVED, source/Store/channel còn hợp lệ | APPROVED, revision 2, liên kết đúng một local draft |
| Terminal | Thao tác mới | Từ chối; exact nonce retry chỉ trả lịch sử hiện tại |

Một submission/card key chỉ có một PENDING hoặc APPROVED request, kể cả product đã được sửa/xóa
ở catalog. WITHDRAWN/REJECTED có thể gửi mới nếu còn quota và nguồn còn hợp lệ. Đây là guard chống
trùng trong luồng yêu cầu, không là native stock reservation. Không tự unlock approved card hoặc tạo
product thứ hai khi retry, cleanup, provider timeout hoặc thay currency.

## API và input

Mutation cần session/CSRF, operationsConfirmed:Boolean! phải true. Dấu ! là req/không null/default.
Field lạ bị GraphQL từ chối; không nhận ownerId/storeId/grade/certificate/mode/source hoặc desiredPublished.

| API | Input |
|---|---|
| myGradingListingOffer | submissionId:ID! |
| myGradingListingRequest / adminGradingListingRequest | id:UUID! |
| myGradingListingRequests / adminGradingListingRequests | beforeId:UUID opt, status:String opt; bỏ qua không filter, page size policy |
| requestMyGradingListing | submissionId:ID!, cardReference:String!, clientReference:UUID!, expectedSubmissionRevision:Int!, offerDigest:String!, price:String!, currency:String!, condition:String!, language:String!, operationsConfirmed:Boolean!, title:String opt-def "", sellerNote:String opt-def "" |
| withdrawMyGradingListingRequest | id:UUID!, clientReference:UUID!, expectedRevision:Int!, operationsConfirmed:Boolean!, message:String opt-def "" |
| adminReviewGradingListingRequest | id:UUID!, clientReference:UUID!, expectedRevision:Int!, decision:String!, message:String!, evidenceReference:UUID!, operationsConfirmed:Boolean!, productTypeId:ID opt-def "", internalNote:String opt-def "" |

submissionId dương signed-64-bit, cardReference 1–64 ký tự, title <= min(250, catalog nameMaxLength).
Text trim/NFC, không null/control/surrogate. sellerNote/message/internalNote tối đa messageMaxLength;
message admin không rỗng. condition/language echo preset offer, không phải grade. decision chỉ APPROVED/
REJECTED. productTypeId phải không rỗng/<=255 khi APPROVED và phải bỏ qua/"" khi REJECTED; native
product type thực tế vẫn được xác minh ở catalog sync. Evidence UUID là mã biên bản do admin quản lý,
không URL/path/file fetch, không tự xác minh tài liệu hoặc official certificate.

Offer trả submissionId/resultId/submissionRevision/storeId/currency/termsVersion/terms/offerDigest,
conditions/languages và cards(reference/name/outcome/grade/certificateNumber/certificateVerified=false).
Request summary gồm UUID, submissionId/resultId/sourceRevision/storeId/status/revision/title/price/
currency/condition/language/productId nullable/draftCreated/source flags/createdAt/closedAt/privateExpiresAt.
Detail thêm card snapshot (có organization), terms(version/notice), sellerNote và events; summary để null
các detail field này. Event owner chỉ có status/revision/message/createdAt; staff type thêm actorId,
internalNote/evidenceReference. Owner GraphQL không chọn được staff fields; không public request API.

```graphql
query Offer($submission: ID!) {
  myGradingListingOffer(submissionId: $submission) {
    submissionRevision currency termsVersion terms offerDigest
    cards { reference name grade certificateNumber certificateVerified }
    conditions languages
  }
}
```

```graphql
mutation RequestListing($submission: ID!, $nonce: UUID!, $revision: Int!, $digest: String!) {
  requestMyGradingListing(
    submissionId: $submission cardReference: "actual-1" clientReference: $nonce
    expectedSubmissionRevision: $revision offerDigest: $digest price: "125.50" currency: "USD"
    condition: "NEAR_MINT" language: "ENGLISH" operationsConfirmed: true
  ) {
    ok changed request { id status revision price currency draftCreated }
    errors { code field message }
  }
}
```

Giá/currency ví dụ cần thay bằng currency offer và giá owner chủ động chọn. Sau APPROVED, owner dùng
productId để đọc/đồng bộ bản nháp và tuân theo publication policy của catalog, không gửi lại yêu cầu
để thử tạo product thứ hai. Platform app token không trả cho owner hoặc được dùng như quyền của seller.

## Cấu hình, đồng thời và retention

`.env.template` → `backend/config/modules/grading_listings.toml` → strict core.policy. Bật module và
POLICY_MANUAL_OPERATIONS_ENABLED=true cho create/approve; owner withdraw/admin reject vẫn được
hoàn tất khi creation gate MANUAL tắt. Query lịch sử theo module gate độc lập với các cổng intake/results.
Áp catalog 0005 và grading 0010; devctl init merge biến còn thiếu, giữ env/secrets/data; devctl up áp
migration. publicConfig.gradingListings có enabled/termsVersion/pageSize/maxRequestsPerCard.

| Biến POLICY_GRADING_LISTINGS_* | Mặc định | Giới hạn |
|---|---|---|
| ENABLED | false | true/false |
| TERMS_VERSION | grading-listing-v1 | ASCII chữ/số/._-, 1–64 |
| TERMS | Notice tiếng Anh trong template | Không rỗng, <=2000; draft/publication/verification scope |
| MAX_REQUESTS_PER_OWNER | 200 | 1–1000 retained requests, mọi status chưa redacted |
| MAX_REQUESTS_PER_CARD | 10 | 1–50 retained requests, <= owner cap |
| PAGE_SIZE | 20 | 1–100 |
| MESSAGE_MAX_LENGTH | 1000 | 1–1000 |
| CLOSED_RETENTION_DAYS | 365 | 1–3650 ngày từ terminal decision |
| CLEANUP_BATCH_SIZE | 50 | 1–1000 requests/lệnh |

Native channel reads chạy ngoài transaction dài; commit khóa actor/owner User theo PK, Submission và
request/Store, kiểm lại quyền, source revision và Store. Kết quả channel là quan sát tại lần đọc, không
native CAS; downstream synchronize lại kiểm currency. Case/product/expectedCurrency/audit commit
atomic. Lỗi save_intent/unique/validation/audit rollback draft và quyết định, không báo approved giả.

Nonce theo actor trong listing event namespace, HMAC ràng buộc action, request/source, specs, revision,
message/proof/productType. Exact retry trả changed=false, không tạo draft lại hoặc provider read mới
trên approval retry; đổi payload/entity trả CONFLICT. Auth/gates/expiry vẫn áp dụng. Xoay SECRET_KEY
có thể làm HMAC replay CONFLICT; card key SHA-256 không đổi theo secret để giữ duplicate guard.

PENDING không tự expire/đóng; owner withdraw hoặc admin quyết định. Terminal có privateExpiresAt;
đến hạn detail/retry trả GRADING_LISTING_EXPIRED trước khi dọn. Lệnh
`python manage.py prune_grading_listing_requests` redacts card/terms snapshot, title/sellerNote, private
proof/notes/messages/digests; giữ IDs/card hash/status/price/currency/product link và lifecycle facts.
Approved tombstone tiếp tục chặn trùng card; quota retained không tính row đã redacted. Catalog product
và report grading có vòng đời/quyền riêng, không bị cleanup request xóa hoặc tự unpublish.

GRADING_LISTING_STATE cho source/Store/stage/duplicate card; GRADING_LISTING_LIMIT cho retained cap;
GRADING_LISTING_EXPIRED cho private history hết hạn. CATALOG_CURRENCY_MISMATCH chặn sai/unsupported
channel currency hoặc downstream sync khác expectedCurrency. Các lỗi AUTH/NOT_FOUND/CONFLICT/
VALIDATION_INVALID/FEATURE_DISABLED/OPERATION_ACK_REQUIRED và provider giữ registry chung.
Quyết định listing không tự xác nhận custody, chứng nhận hoặc publication; đọc trạng thái native theo binding và hợp đồng đồng bộ sản phẩm.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

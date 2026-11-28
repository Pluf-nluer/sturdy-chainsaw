[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

Luồng nghiệp vụ chính thức do admin/seller vận hành được mô tả ở [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md), có API canonical và nguồn MANUAL/isDemo=false riêng. Các API có tên/cờ demo trong tài liệu này là luồng thử tương thích, không nâng cấp dữ liệu cũ. Giới hạn, quyền sở hữu, state/revision và retention gốc tiếp tục áp dụng cho luồng chính thức.

# Private demo auction configuration

Luồng đặt giá/thanh toán mô phỏng/SCO mới nằm ở [Marketplace auctions](MARKETPLACE_AUCTIONS.md).
Tài liệu này chỉ mô tả module cũ theo tên, không áp giới hạn preview/local simulator lên module mới.


Module `apps.auctions` cung cấp **cấu hình đề xuất riêng tư** để seller soạn, sửa, gửi duyệt và admin
xét duyệt. Đây là bước chuẩn bị trước một phiên đấu giá; không phải phiên đang mở. Mọi response giữ
`source=AUCTION_CONFIGURATION_DEMO`, `isDemo=true`, `approvalScope=CONFIGURATION_ONLY`,
`biddingEnabled=false`, `publiclyListed=false`, `inventoryReserved=false`, kể cả sau APPROVED.

Không có API đặt giá, đăng ký tham gia/PSP hold, current bid, winner, SCO offer, order/payment hoặc
live auction discovery. Công bố/tìm kiếm/follow **preview demo** là thao tác riêng ở [AUCTION_PREVIEWS](AUCTION_PREVIEWS.md). Không chuyển flag `POLICY_FEATURES_AUCTIONS`, không
suy ra đã giữ tồn kho hay ràng buộc tài chính. Thời điểm cấu hình đi qua start/end không tự mở/kết thúc
phiên hoặc chọn người thắng; status APPROVED chỉ là đã duyệt cấu hình demo. Không gửi email/push,
không tạo activity event, không gọi mutation Saleor/PSP/carrier và không ghi stock/price native.

## Quyền và sản phẩm

| Actor | Thao tác |
|---|---|
| SELLER active, own Store active/không suspended | Tạo/sửa/gửi duyệt cấu hình cho own ManagedProduct |
| Owner active, kể cả đã mất role seller/store paused | Đọc lịch sử riêng khi gate bật; hủy own cấu hình còn mở kể cả gate tắt |
| ADMIN active + `auctions.view_auction_plans` | Xem registry/chi tiết cấu hình riêng toàn nền tảng |
| ADMIN active + `auctions.review_auction_plans` | Ghi quyết định trên cấu hình đã gửi, nhận kết quả thao tác; không cấp quyền đọc registry chung |

Staff/role string/quyền quản lý sản phẩm không thay thế permission riêng. Admin không tạo thay seller
hoặc xem qua owner endpoint của người khác; không tự review kể cả superuser/owner đã đổi role.
Không nhận ownerId/storeId hoặc Saleor IDs tùy ý để chọn sản phẩm. `productId` là UUID ManagedProduct
thuộc chính seller, có syncStatus READY, desiredPublished=true và saleorId/variantId đã liên kết.

Tạo/sửa giữ snapshot productId/storeId/revision/saleorId/variantId/name từ registry local. Không đổi
product của một plan đã tạo; muốn đổi sản phẩm thì hủy và tạo plan mới. Tạo nháp không gọi Saleor.
Gửi duyệt và APPROVED kiểm lại seller active, Store, snapshot/revision và anonymous Saleor visibility
cùng đúng native variant. Product thay đổi yêu cầu seller sửa/refresh nháp trước khi gửi lại; không âm
thầm thay snapshot sau khi khóa. Đây là kiểm tra tại thời điểm đọc, không native CAS, reservation hoặc
bảo đảm sản phẩm vẫn còn kho sau đó. Giá khởi điểm là đề xuất auction, không sửa giá mua thường.

## State machine

| Hiện tại | Thao tác | Kết quả |
|---|---|---|
| Chưa có open plan cho product | Seller create | DRAFT, revision 1 |
| DRAFT/NEEDS_INFO | Seller edit toàn bộ cấu hình | DRAFT, revision tăng |
| DRAFT/NEEDS_INFO | Seller submit, native proof hợp lệ | SUBMITTED |
| SUBMITTED | Admin APPROVED/NEEDS_INFO/REJECTED | Trạng thái quyết định tương ứng |
| SUBMITTED/APPROVED | Admin CANCELLED | CANCELLED |
| DRAFT/NEEDS_INFO/SUBMITTED/APPROVED | Owner cancel | CANCELLED |
| REJECTED/CANCELLED | Thao tác mới | Từ chối; terminal |

SUBMITTED/APPROVED khóa chỉnh sửa. NEEDS_INFO cho sửa và gửi lại, không rewrite quyết định cũ.
Một lần edit với payload giống vẫn là revision/event mới để giữ nonce; retry dùng lại nonce mới nhận
changed=false. Không sửa hồi tố giá hoặc quyền người dự đấu, vì module chưa nhận bất kỳ giá đấu nào.
Owner cancel hủy **cấu hình demo**, không kết thúc một phiên thật hoặc áp dụng bồi thường. APPROVED
còn có thể cancel sau lịch dự kiến vì không có live auction/bids/reservation nào được tạo từ plan.
Nếu thời gian bắt đầu đã qua khi xét duyệt, admin yêu cầu bổ sung để owner sửa lịch hoặc từ chối.

Unique constraint cho tối đa một open plan/product. Đây là giới hạn workflow nội bộ, không chặn sản
phẩm tiếp tục bán bằng native checkout. Approve/submit không tạo ManagedProduct hoặc sửa native variant.

## API

| Operation | Input |
|---|---|
| createMyDemoAuctionPlan | productId, clientReference, input, demoAccepted |
| editMyDemoAuctionPlan | id, clientReference, expectedRevision, input, demoAccepted |
| submitMyDemoAuctionPlan | id, clientReference, expectedRevision, demoAccepted |
| cancelMyDemoAuctionPlan | id, clientReference, expectedRevision, demoAccepted |
| reviewDemoAuctionPlan | id, clientReference, expectedRevision, decision, message, demoAccepted |
| myAuctionPlans / adminAuctionPlans | beforeId?, status? |
| myAuctionPlan / adminAuctionPlan | id |

Mọi input không có `?` là req, không null, không có mặc định. Mutation cần session/CSRF.
Trường lạ bị GraphQL từ chối. Quyền owner/admin được server chọn theo endpoint, không có role/owner selector.

| Field chung | Kiểu | Quy tắc |
|---|---|---|
| productId | UUID! | Local ManagedProduct thuộc seller, chỉ khi create |
| id | ID! | Plan ID dương signed-64-bit |
| clientReference | UUID! | Một UUID mới cho command mới, giữ nguyên khi retry |
| expectedRevision | Int! | >=1 và khớp phiên bản đang xem |
| demoAccepted | Boolean! | Phải true kể cả retry, biết rõ cấu hình chưa mở bidding |
| decision | String! | APPROVED/NEEDS_INFO/REJECTED/CANCELLED cho reviewer |
| message | String! | Plain text 1..textMaxLength khi reviewer, owner đọc được; không nhập dữ liệu mật |
| beforeId | ID | Bỏ qua/null: trang đầu; ID dương, lấy ID nhỏ hơn |
| status | String | Bỏ qua/null: không lọc; chỉ trạng thái trong bảng state machine |

`AuctionConfigurationInput` là cấu hình đầy đủ, không patch từng field. Mọi field dưới đây là req,
không null và không có giá trị tài chính tự điền:

| Field | Kiểu | Validation / ý nghĩa |
|---|---|---|
| title | String! | Plain text trim/NFC, 1–250 ký tự |
| participationTerms | String! | Điều kiện tham gia đề xuất, 1..textMaxLength |
| feeNotice | String! | Phí/chi phí bao gồm và ngoài buyerFee, 1..textMaxLength |
| cancellationRules | String! | Điều kiện hủy, 1..textMaxLength |
| withdrawalRules | String! | Quy tắc xin rút giá cho phiên dự kiến, 1..textMaxLength |
| compensationRules | String! | Quy tắc bồi thường đề xuất, 1..textMaxLength; không tự thực thi |
| scoRules | String! | Chính sách đề nghị mua cơ hội hai, 1..textMaxLength; không tạo offer |
| currency | String! | VND (0 decimal), USD/EUR (2 decimal), không FX |
| startingPrice | String! | >0, đúng scale currency, tối đa 1000000000000 |
| bidIncrement | String! | >0, đúng scale currency, cùng trần |
| buyerFee | String! | >=0, fixed fee đề xuất, đúng scale currency/cùng trần |
| settlementMode | String! | POSTPAID_DEPOSIT hoặc FULL_COVERAGE |
| depositPercent | String! | 0–100, tối đa 2 decimal |
| depositMinimum | String! | >=0, đúng scale currency/cùng trần |
| maxBids | Int! | 0 = không giới hạn trong điều lệ đề xuất; 1–1000000 là giới hạn đề xuất |
| paymentHours | Int! | 1–168 giờ sau khi có nghĩa vụ tương lai, chưa tạo deadline thanh toán thật |
| startsAt | DateTime! | Có timezone; thao tác mới phải trong tương lai và <= now + maxScheduleDays |
| endsAt | DateTime! | Sau startsAt; duration <= maxDurationHours |

Tiền dùng decimal string tối đa 32 ký tự, không float, NaN/Infinity, giá âm hoặc phần lẻ vượt scale;
server chuẩn hóa số chữ số thập phân, không làm tròn ngầm. POSTPAID_DEPOSIT phải có depositPercent hoặc
depositMinimum dương. FULL_COVERAGE buộc cả hai bằng 0 vì cơ chế tương lai dự kiến bảo đảm toàn nghĩa vụ.
Không có PSP xác nhận/hold/hạn mức hoặc tính charge thực tế từ các field này. Fee/compensation/SCO
chưa là hợp đồng hoặc giao dịch đã được thực hiện; admin phải xem lại chính sách trước bất kỳ live launch.

Ví dụ input trong variables JSON (thay thời gian bằng lịch tương lai hợp lệ):

```json
{
  "title": "Example card auction proposal",
  "participationTerms": "Participants must accept the published rules.",
  "feeNotice": "Only the stated fixed buyer fee is proposed.",
  "cancellationRules": "Cancellation is subject to review.",
  "withdrawalRules": "Bid withdrawal requires explicit review.",
  "compensationRules": "No compensation is executed in this demonstration.",
  "scoRules": "A second chance requires explicit consent.",
  "currency": "VND",
  "startingPrice": "100000",
  "bidIncrement": "1000",
  "buyerFee": "0",
  "settlementMode": "POSTPAID_DEPOSIT",
  "depositPercent": "10",
  "depositMinimum": "10000",
  "maxBids": 0,
  "paymentHours": 24,
  "startsAt": "2030-01-01T10:00:00Z",
  "endsAt": "2030-01-01T11:00:00Z"
}
```

Thời gian ví dụ chỉ mô tả format, không phải lịch được server chấp nhận tại mọi thời điểm.
Không nhận offset/timezone selector riêng; ISO có timezone được chuẩn hóa UTC.

## Output và retry

Mutation trả `ok`, `changed`, `plan` nullable khi lỗi, `errors[{code,severity,field,message,params}]`.
List trả `items`, `hasNextPage`, `endId` nullable khi rỗng, ID giảm dần và page size do server chọn.
Summary có id/status/revision/title/currency/startsAt/endsAt/productId/productName/createdAt,
closedAt/expiresAt nullable và các cờ demo/approval ở đầu tài liệu. Owner không nhận ownerId;
admin projection có ownerId. Summary không có configuration/productSnapshot/events (chọn trả null). Chi tiết có previewReference nullable để owner tìm lại publication; list không trả trường này.

Chi tiết có configuration đầy đủ, productSnapshot JSON dùng snake_case, events theo revision tăng dần
đến revision đang chiếu. Event có action/status/revision/message/configuration/productSnapshot/createdAt;
actorId chỉ admin, owner nhận null. Không có bank/card data, bidder, người thắng, current price giả hoặc
app token. Snapshot cấu hình/event bất biến; chỉ record current có trạng thái/revision tăng.

Nonce duy nhất theo actor qua mọi plan và operation. HMAC ràng buộc action/plan hoặc product/input,
expectedRevision và message chuẩn hóa. Retry đúng trả **trạng thái hiện tại**, changed=false trước
stale-revision/state/native check; không phục hồi config cũ sau cancel. Nonce trùng payload/action/plan khác
trả CONFLICT. Gate/auth/demo acknowledgment và normalization policy vẫn áp dụng khi retry; xoay
SECRET_KEY có thể làm nonce cũ CONFLICT. Không hứa idempotency sau cleanup terminal record.

Tạo khóa actor User rồi product; thay đổi khóa actor/owner User theo PK tăng dần, rồi plan và product.
Đọc registry không gọi native refresh hoặc tạo event. State/config/snapshot/event commit chung, lỗi
provider/audit không ghi approval giả. Native visibility chỉ là read; không có distributed transaction,
reservation hoặc exactly-once tài chính. SQLite tests không xác minh concurrency PostgreSQL thật.

## Policy và retention

Các biến đi qua `.env.template` → `config/modules/auction_plans.toml` → validated policy.
Cập nhật source rồi chạy init/up để thêm module/migration/config mà giữ env/data hiện có.
`publicConfig.auctionPlans` có enabled, giới hạn, isDemo=true và biddingEnabled=false.
Bật module này không bật policy features.auctions hiện có.

| Biến | Mặc định | Giới hạn |
|---|---|---|
| POLICY_AUCTION_PLANS_ENABLED | false | true/false |
| POLICY_AUCTION_PLANS_PAGE_SIZE | 20 | 1–100 |
| POLICY_AUCTION_PLANS_MAX_OPEN | 5 | 1–100, <= maxRetained |
| POLICY_AUCTION_PLANS_MAX_RETAINED | 20 | 1–500, gồm mọi plan chưa xóa vật lý |
| POLICY_AUCTION_PLANS_MAX_EVENTS | 40 | 4–100, gồm CREATED |
| POLICY_AUCTION_PLANS_TEXT_MAX_LENGTH | 2000 | 1–2000 |
| POLICY_AUCTION_PLANS_MAX_SCHEDULE_DAYS | 90 | 1–365 ngày |
| POLICY_AUCTION_PLANS_MAX_DURATION_HOURS | 168 | 1–720 giờ |
| POLICY_AUCTION_PLANS_CLOSED_RETENTION_DAYS | 90 | 1–365 ngày |
| POLICY_AUCTION_PLANS_CLEANUP_BATCH_SIZE | 100 | 1–1000 |

Đến event cap vẫn cho APPROVED, REJECTED hoặc cancel để giải quyết hồ sơ, tối đa maxEvents+2 vì
APPROVED chỉ còn có thể cancel. Owner cancel vẫn dùng được khi gate tắt, đổi role hoặc store paused;
không bỏ qua session active/revision/demo acknowledgment. Không tự mở lại terminal để giải phóng quota.

DRAFT/NEEDS_INFO/SUBMITTED/APPROVED không tự expire theo thời gian lịch; quota open giữ chúng bounded.
Terminal snapshot expiresAt = closedAt + retention tại thời điểm đóng; đổi policy không sửa deadline cũ.
Hết hạn bị loại khỏi list, detail/replay trả AUCTION_PLAN_EXPIRED ngay cả trước dọn vật lý. Operator chạy:

```bash
python manage.py prune_closed_auction_plans
```

Một lần dọn một batch, chạy cả khi module tắt, không tự cài scheduler. Xóa terminal plan và toàn bộ
configuration history/nonce, không xóa product, User hoặc dữ liệu native. Không thu hồi bản đã tải/backup.
Owner có thể tạo plan mới sau REJECTED/CANCELLED nếu còn quota; cleanup giải phóng retained quota.

## Ví dụ command

```graphql
mutation CreatePlan($product: UUID!, $nonce: UUID!, $config: AuctionConfigurationInput!) {
  createMyDemoAuctionPlan(productId: $product, clientReference: $nonce, input: $config, demoAccepted: true) {
    ok changed
    plan { id status revision biddingEnabled inventoryReserved }
    errors { code field message }
  }
}
```

Gửi nháp bằng `submitMyDemoAuctionPlan(id, clientReference, expectedRevision, demoAccepted: true)`.
Admin đọc chi tiết đúng permission rồi gọi:

```graphql
mutation ReviewPlan($id: ID!, $nonce: UUID!, $revision: Int!) {
  reviewDemoAuctionPlan(
    id: $id clientReference: $nonce expectedRevision: $revision
    decision: "APPROVED" message: "Configuration reviewed only." demoAccepted: true
  ) {
    ok changed
    plan { id status approvalScope biddingEnabled publiclyListed }
    errors { code field message }
  }
}
```

## Lỗi và phạm vi chức năng

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED/AUTH_FORBIDDEN | Session/active/seller role/permission sai hoặc self-review |
| FEATURE_DISABLED | Cổng riêng tắt; owner cancel vẫn hoạt động |
| NOT_FOUND | Không thuộc owner hoặc product không đủ điều kiện local |
| AUCTION_PLAN_ACK_REQUIRED | Chưa chấp nhận configuration-only demo |
| AUCTION_PLAN_PRODUCT | Thiếu native variant, owner inactive hoặc không chứng minh public variant |
| AUCTION_PLAN_STATE | Open plan trùng product, locked config hoặc transition sai |
| AUCTION_PLAN_LIMIT | Open/retained/event cap |
| AUCTION_PLAN_EXPIRED | Terminal record đã hết hạn truy cập |
| CONFLICT | Stale revision/product snapshot hoặc nonce khác command/payload |
| VALIDATION_INVALID | Input/decimal/currency/time/terms/UUID/ID không hợp lệ |
| UPSTREAM_NETWORK/PROVIDER_UNAVAILABLE | Native read thất bại hoặc không đúng contract |

Các chức năng khởi tạo/vận hành auction vẫn chưa xuyên suốt: F055 có configuration proposal, F056 có
sửa trước khóa, F057 mới hủy proposal, F063 mới admin registry proposal, F065 mới duyệt cấu hình.
Plan.publiclyListed vẫn false vì không có live auction; preview công khai riêng không mở bidding. Không dùng các API này thay cho live discovery/bidding/guarantees/closure/disputes. Bằng chứng kiểm thử
ở [TESTING](../../TESTING.md); không xác nhận live Saleor, PSP sandbox hoặc Docker/PostgreSQL races.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

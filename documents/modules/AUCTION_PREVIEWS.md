[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

Luồng nghiệp vụ chính thức do admin/seller vận hành được mô tả ở [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md), có API canonical và nguồn MANUAL/isDemo=false riêng. Các API có tên/cờ demo trong tài liệu này là luồng thử tương thích, không nâng cấp dữ liệu cũ. Giới hạn, quyền sở hữu, state/revision và retention gốc tiếp tục áp dụng cho luồng chính thức.

# Public demo auction previews and private follows

Luồng đặt giá/thanh toán mô phỏng/SCO mới nằm ở [Marketplace auctions](MARKETPLACE_AUCTIONS.md).
Tài liệu này chỉ mô tả module cũ theo tên, không áp giới hạn preview/local simulator lên module mới.


Seller có thể chủ động công bố **bản xem trước** từ cấu hình APPROVED của
[AUCTION_PLANS](AUCTION_PLANS.md). Người dùng tìm kiếm/xem điều lệ và lưu theo dõi riêng tư.
Đây là dữ liệu demo chuẩn bị đấu giá, không phải phiên đang nhận giá: mọi projection công khai giữ
`source=AUCTION_PREVIEW_DEMO`, `isDemo=true`, `biddingEnabled=false`, `inventoryReserved=false`,
`guaranteeVerified=false`, `approvalScope=CONFIGURATION_ONLY`.

Không tạo giá đấu/current bid, bidder/winner, đăng ký bảo đảm, nghĩa vụ thanh toán, native order hoặc
PSP hold. Không gửi email/push, mở WebSocket, tạo activity event hay thông báo tự động từ thao tác theo dõi.
Bật previews không bật features.auctions. Thời gian startsAt/endsAt là lịch **dự kiến trong điều lệ**,
không tự chuyển sang bidding. Sau startsAt, preview còn đọc được đến endsAt nếu các guard khác hợp lệ.

## Công bố và quyền riêng tư

Chỉ owner SELLER active được công bố một plan APPROVED đúng expectedPlanRevision. Cần cả
`demoAccepted=true` và `publicAccepted=true` để xác nhận sẽ hiển thị title, lịch và toàn bộ điều lệ/phí
đề xuất cho công chúng. Không công bố tự động khi admin duyệt. Mỗi plan có tối đa một preview,
không tạo lại sau khi rút/gỡ; muốn sửa điều lệ phải hủy plan rồi tạo/gửi duyệt plan mới.

Công bố khóa owner → plan → product, kiểm lại lịch bắt đầu còn tương lai, snapshot product/revision,
owner/store và native variant bằng anonymous Saleor read giống submit/approve. Không native write,
không giữ kho, không xem metadata client/upstream là bằng chứng sở hữu.

Preview chụp configuration và product snapshot tại revision được công bố. ID công khai là UUID khác
với plan ID. Public type không có planId/managed-product UUID, owner/account IDs, actor IDs, moderation
reason hoặc private history. Chỉ trả Store public id/name/slug và Product public id/name/slug/thumbnailUrl.
`startingPrice` trong điều lệ là đề xuất, không phải current bid hoặc giá native đã bị thay đổi.

Owner lấy lại preview UUID qua `myAuctionPlan(id).previewReference` nếu đã công bố. Trường này null
trước công bố hoặc trên summary list. `myAuctionPreviewPublication` chỉ owner; admin muốn xem history
cần role ADMIN + `auctions.view_auction_previews`. Không có owner selector hoặc admin bypass ở owner API.

## Kiểm tra visibility khi đọc

Mỗi resolve công khai kiểm lại source plan vẫn APPROVED tại đúng revision, owner vẫn seller active,
Store active/không suspended, ManagedProduct READY/desiredPublished, ownership/snapshot còn khớp,
preview còn PUBLISHED và endsAt chưa qua. Sau đó gọi public Saleor query để kiểm đúng product/variant.
Product không còn public hoặc variant bị gỡ làm preview không khả dụng; snapshot cũ không vượt qua guard.

Direct public detail không khả dụng trả NOT_FOUND, không phân biệt bị gỡ/hết lịch/source private.
List bỏ các bản không khả dụng. Network/provider error không được giả thành trang rỗng hoặc kết luận
preview không tồn tại; query trả UPSTREAM_NETWORK/PROVIDER_UNAVAILABLE tương ứng.

Đọc không sửa status hoặc tự tạo audit event. Source plan bị hủy hoặc hết lịch làm public view biến mất,
nhưng publication row có thể vẫn ghi PUBLISHED trong lịch sử riêng. Bản sao đã tải và request đang xử lý
không được coi là đã thu hồi; API kiểm tại thời điểm đọc, không native CAS hoặc revocation xuyên hệ thống.

## API công khai

| API | Input | Output |
|---|---|---|
| demoAuctionPreviews | beforeId?, search?, currency? | items, hasNextPage, endId |
| demoAuctionPreview | id | Chi tiết preview và configuration đầy đủ |

Không cần đăng nhập cho hai query trên. `id`/`beforeId` là UUID công khai, không phải ID plan.
Bỏ qua/null beforeId lấy trang đầu; search bỏ qua/null không lọc, chuỗi tối đa 100 ký tự (trim, tìm chứa
trong title), currency bỏ qua/null không lọc hoặc VND/USD/EUR. Field lạ bị GraphQL từ chối.

List có page size server và keyset UUID giảm dần, không phải thứ tự thời gian. Server tìm pageSize+1
preview thực sự visible trong tối đa scanLimit candidates. Nếu hết scanLimit mà vẫn chưa xác định được
trang sau, trả AUCTION_PREVIEW_SCAN_LIMIT để client thu hẹp tìm kiếm; không truncate hoặc trả hasNextPage
sai. Không hứa snapshot isolation giữa các trang; visibility có thể thay đổi. Source/native check có chi phí
read, không search index, reservation hay cache bền đảm bảo mọi snapshot luôn đúng.

Summary gồm id/title/currency/startsAt/endsAt/store/product/createdAt và các cờ demo/approval ở đầu tài liệu.
Detail thêm `configuration` kiểu AuctionConfiguration (các field và decimal string theo AUCTION_PLANS).
Không có public count hoặc danh sách người theo dõi, current price, lịch sử đặt giá hay hành động thanh toán.

## Công bố, rút và gỡ

| Mutation | Actor | Input bắt buộc (không null/mặc định) |
|---|---|---|
| publishMyDemoAuctionPreview | Plan owner active, SELLER đủ điều kiện | planId:ID!, expectedPlanRevision:Int!, clientReference:UUID!, demoAccepted:Boolean!, publicAccepted:Boolean! |
| withdrawMyDemoAuctionPreview | Publication owner active | id:UUID!, expectedRevision:Int!, clientReference:UUID!, demoAccepted:Boolean! |
| hideDemoAuctionPreview | ADMIN active + moderate_auction_previews | id:UUID!, expectedRevision:Int!, clientReference:UUID!, demoAccepted:Boolean!, reason:String! |

ID số là dương signed-64-bit, revision >=1. Các acknowledgment phải true. reason chỉ SPAM/MISLEADING/
PROHIBITED/OTHER. Reviewer plan hoặc staff flag không cấp quyền gỡ preview. Admin không tự gỡ
preview của mình, kể cả superuser. Owner được rút khi preview gate tắt hoặc store/role không còn đủ
điều kiện công bố. Rút/gỡ chỉ thay publication, không hủy plan hoặc tác động native product/order/stock.

Status: PUBLISHED revision 1 → WITHDRAWN (owner) hoặc HIDDEN (admin), revision 2. Hai trạng thái sau
là terminal, không restore/publication replay. Event ghi status/reason/revision/actor/time, không copy toàn
bộ điều lệ hoặc danh sách follows. State/event commit chung; lỗi audit rollback và không báo thành công giả.
Admin reason trong history chỉ owner/admin được phép đọc, không có trong public type.

Mutation trả `ok`, `changed`, `publication` nullable khi lỗi, `errors[{code,severity,field,message,params}]`.
Private publication gồm id/planId/planRevision/status/revision/configuration/productSnapshot/events/
isDemo/biddingEnabled/createdAt; admin có ownerId, owner nhận null. ActorId chỉ projection admin.
`myAuctionPreviewPublication` vẫn đọc được lịch sử khi public gate tắt, theo quyền và retention source plan.

Nonce publication duy nhất theo actor qua các preview actions (namespace tách với plan commands).
HMAC ràng buộc action/plan hoặc preview/revision/reason; retry đúng trả trạng thái hiện tại, changed=false
trước stale-revision/state check. Khác payload/action trả CONFLICT. Publish mới cho plan đã có preview
trả AUCTION_PREVIEW_STATE; UUID retry cũ sau withdraw không xuất bản lại. Auth/ack/gate vẫn áp dụng
trước retry; xoay SECRET_KEY có thể khiến retry cũ CONFLICT. Không hứa nonce vô hạn sau cleanup.

## Theo dõi riêng tư

| API | Input | Quy tắc |
|---|---|---|
| followDemoAuctionPreview | id:UUID!, clientReference:UUID!, demoAccepted:Boolean! | User active, preview còn public/visible; demoAccepted=true |
| unfollowMyDemoAuctionPreview | id:ID! | Chỉ record follow của session owner, ID dương |
| myDemoAuctionFollows | beforeId:ID?, includeUnfollowed:Boolean? | Mặc định includeUnfollowed=false; null sai; owner-only |

Follow không đăng ký quyền đặt giá, chấp nhận hợp đồng hay bảo đảm thanh toán. Không gửi userId,
không có admin/seller API xem người theo dõi. Có thể theo dõi preview của chính mình để đọc demo;
không có count công khai để diễn giải thành người tham gia. Tạo follow khóa actor → source plan → preview
và kiểm lại public guard, sau đó mới quota/rate/record; rollback không giữ budget nếu save thất bại.

Mỗi record ACTIVE được tạo bởi clientReference riêng, một active follow/owner/preview. Unfollow chuyển
active=false là terminal; retry nonce follow cũ trả inactive, không hồi sinh. Muốn theo dõi lại dùng nonce
mới và record mới, trong quota. Nonce mới khi đã có active record trả CONFLICT, không tạo alias retry.
Unfollow lặp cùng id trả changed=false, không sửa thời hạn và không gọi Saleor; record khác owner trả
NOT_FOUND kể cả admin. Tắt preview gate vẫn list/unfollow được preference của mình.

Follow projection có id/previewId/active/createdAt, withdrawnAt/expiresAt nullable, available nullable,
preview nullable. Khi create/list, available=true và preview là **public summary đã kiểm lại**, hoặc false/
preview=null nếu source không public, gate tắt, hết lịch hoặc bị gỡ. Không copy tên/điều lệ vào preference;
follow không cấp quyền đọc lại nội dung đã bị gỡ. Provider error là error riêng, không false unavailable.
Unfollow mutation không thực hiện native read nên available=null, preview=null; đây là chưa kiểm tra
availability, khác với kết luận đã xác minh không khả dụng. Metadata của record vẫn chỉ thuộc owner.

List follows trả items/hasNextPage/endId, ID số giảm dần, page size server. includeUnfollowed=true thêm
record đã rút nhưng chưa hết retention. Active preference không tự expire vì source hết lịch/bị gỡ; owner
có thể bỏ theo dõi để giải phóng quota active. Không ghi activity khi đọc hoặc tự tạo event theo dõi.

## Policy và dọn dữ liệu

Biến đi qua `.env.template` → `config/modules/auction_previews.toml` → validated policy.
Cập nhật source rồi init/up để thêm biến và migration mà giữ env/data hiện có.
`publicConfig.auctionPreviews` mô tả enabled, giới hạn, isDemo=true và biddingEnabled=false.
Gate previews độc lập auction_plans; có thể đọc/công bố một approved plan đã có mà không bật lại
cổng tạo plan, nhưng visibility/role/source revision/native proof vẫn áp dụng.

| Biến | Mặc định | Giới hạn |
|---|---|---|
| POLICY_AUCTION_PREVIEWS_ENABLED | false | true/false, public query/publish/new follow/moderation |
| POLICY_AUCTION_PREVIEWS_PAGE_SIZE | 20 | 1–50 |
| POLICY_AUCTION_PREVIEWS_SCAN_LIMIT | 100 | 1–200 và > pageSize |
| POLICY_AUCTION_PREVIEWS_MAX_FOLLOWS | 100 | 1–1000 và <= maxRetainedFollows |
| POLICY_AUCTION_PREVIEWS_MAX_RETAINED_FOLLOWS | 200 | 1–2000, mọi follow chưa xóa |
| POLICY_AUCTION_PREVIEWS_FOLLOWS_PER_WINDOW | 10 | 1–100 record mới đã commit/owner/window |
| POLICY_AUCTION_PREVIEWS_WINDOW_SECONDS | 60 | 1–86400 giây, fixed window |
| POLICY_AUCTION_PREVIEWS_UNFOLLOWED_RETENTION_DAYS | 30 | 1–365, snapshot khi unfollow |
| POLICY_AUCTION_PREVIEWS_CLEANUP_BATCH_SIZE | 200 | 1–1000 inactive records/lệnh |

RateBucket namespaced, không lưu body/search hoặc lịch sử người xem. Quota retained gồm inactive chưa
cleanup; retry/failure không tăng budget. Unfollow không bị chặn bởi quota/gate/native outage.

Unfollowed expiresAt cố định; đến hạn bị loại khỏi list/replay, trả AUCTION_FOLLOW_EXPIRED. Operator chạy:

```bash
python manage.py prune_inactive_auction_follows
```

Lệnh dọn một bounded batch, chạy cả khi gate tắt, không xóa active preferences, preview hoặc product;
không tự cài scheduler. Sau cleanup, nonce bị xóa nên không hứa retry vô hạn. Source plan cleanup qua
`prune_closed_auction_plans` xóa cascade preview/events/**mọi** follows của source đó, kể cả active;
không còn công khai nội dung hoặc nghĩa vụ tài chính để preference duy trì. Không xóa User/product/native
records hay thu hồi bản client/backup từng lưu. Private publication history theo expiresAt source plan;
plan còn open không tự xóa theo lịch demo.

## Ví dụ

```graphql
mutation PublishPreview($plan: ID!, $revision: Int!, $nonce: UUID!) {
  publishMyDemoAuctionPreview(
    planId: $plan expectedPlanRevision: $revision clientReference: $nonce
    demoAccepted: true publicAccepted: true
  ) {
    ok changed publication { id status revision }
    errors { code field message }
  }
}
```

```graphql
query BrowsePreviews($cursor: UUID) {
  demoAuctionPreviews(beforeId: $cursor, search: "card", currency: "VND") {
    items { id title startsAt endsAt isDemo biddingEnabled product { id name } store { name } }
    hasNextPage endId
  }
}
```

```graphql
mutation FollowPreview($preview: UUID!, $nonce: UUID!) {
  followDemoAuctionPreview(id: $preview, clientReference: $nonce, demoAccepted: true) {
    ok changed follow { id previewId active available }
    errors { code field message }
  }
}
```

## Lỗi và phạm vi

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED/AUTH_FORBIDDEN | Session/active/permission sai, self-moderation hoặc không đủ role publish |
| FEATURE_DISABLED | Cổng preview tắt; owner private read/withdraw/list/unfollow vẫn hoạt động |
| NOT_FOUND | Public preview/source không khả dụng, foreign publication/follow hoặc không tồn tại |
| AUCTION_PREVIEW_ACK_REQUIRED | Chưa xác nhận demo hoặc công bố điều lệ |
| AUCTION_PREVIEW_STATE | Source chưa APPROVED, preview đã có hoặc terminal |
| AUCTION_PREVIEW_SCAN_LIMIT | Không đủ visibility scan để xác định trang, cần thu hẹp tìm kiếm |
| AUCTION_FOLLOW_LIMIT | Active/retained follow cap |
| AUCTION_FOLLOW_EXPIRED | Inactive preference hết retention |
| AUCTION_PLAN_EXPIRED/PRODUCT | Source history hết hạn hoặc không đủ native source proof |
| CONFLICT | Nonce/revision/product snapshot mismatch hoặc follow đang active |
| RATE_LIMITED/VALIDATION_INVALID | New-follow window hoặc input không hợp lệ |
| UPSTREAM_NETWORK/PROVIDER_UNAVAILABLE | Không xác minh được anonymous native visibility |

F048/F050 mới có discovery/detail bản xem trước; F049 có follow/unfollow riêng tư cho preview; F064 mới
gỡ preview, không tạm dừng/gỡ live auction đang có bid. Live bidding/guarantees/closure/SCO vẫn là
nghiệp vụ chưa được thực thi ở module này. Kiểm thử ở [TESTING](../../TESTING.md) dùng native mocks;
không xác minh live Saleor, PSP, Docker hoặc concurrency PostgreSQL.

## Local simulation linked by preview

Owner có thể tạo [AUCTION_SIMULATION](AUCTION_SIMULATION.md) từ preview còn public trong local+DEBUG mode. Simulator có API/terms/guarantee demo và retention riêng; preview/follow vẫn không mở real bidding, giữ tiền hoặc cấp quyền xem hidden source. Participant đã register có own accepted-rule history riêng, không suy ra từ follow.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

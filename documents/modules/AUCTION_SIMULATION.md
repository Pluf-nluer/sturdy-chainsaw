[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Local auction bidding simulator

Luồng đặt giá/thanh toán mô phỏng/SCO mới nằm ở [Marketplace auctions](MARKETPLACE_AUCTIONS.md).
Tài liệu này chỉ mô tả module cũ theo tên, không áp giới hạn preview/local simulator lên module mới.


Luồng mô phỏng gồm tạo phiên từ preview đã công bố, đăng ký/chấp nhận điều lệ, admin ghi nhận bảo đảm
**ADMIN_DEMO**, mở cửa sổ đặt giá, nhận giá hợp lệ và đóng phiên ghi người dẫn đầu demo. Chỉ hoạt động
khi cả policy enabled, `FUZZY_PANCAKE_ENVIRONMENT=local` và DEBUG=true. Production, DEBUG=false hoặc tunnel
làm DEBUG hiệu lực tắt không được vượt gate bằng input/API; mọi read/write của simulator đều kiểm gate.

`source=LOCAL_AUCTION_SIMULATOR`, `isDemo=true`, `realBiddingEnabled=false`, `pspVerified=false`,
`realFundsHeld=false`, `inventoryReserved=false`, `realWinnerSelected=false`, `orderCreated=false` ở mọi
stage. Đây không phải giá đấu hoặc bảo đảm tài chính thật. Không gọi PSP/VNPAY/carrier/native mutation,
không thu/giữ/hoàn tiền, đặt tồn kho, tạo order, gửi thông báo hoặc activity event. Bản xem trước và policy
features.auctions vẫn không mở live bidding. VNPAY sandbox hiện có không được dùng để giả lập một PSP
hold đã xác minh, và IPN sandbox không tự cấp hạn mức cho simulator này.

## Khởi tạo và nguồn

Owner SELLER của [AUCTION_PREVIEWS](AUCTION_PREVIEWS.md) công khai tạo một simulator/preview bằng
preview UUID và demoAccepted=true. Server kiểm fresh anonymous product/variant visibility cùng plan/
preview revision, ownership và thời gian còn trước endsAt. Không nhận cấu hình, source owner, lịch hoặc
hạn mức từ client. Session chụp cấu hình, product snapshot, plan/preview revision và giới hạn vận hành.
Tạo thành công là SCHEDULED, revision 1; không tự mở chỉ vì đến startsAt.

Một preview có tối đa một session, kể cả khi session CANCELLED/CLOSED; muốn demo lại với điều lệ khác
cần plan/preview mới. Quota owner tính mọi session đang giữ. termsDigest ràng buộc cấu hình và operational
limits; người tham gia phải echo chính digest và termsAccepted=true. Digest là dấu phiên bản điều lệ,
không phải credential hoặc xác minh ngân hàng. Snapshot/limits không đổi khi policy sau đó thay đổi.

`demoAuctionSimulationForPreview(id: previewUUID)` cho user active tìm phiên của preview. Khi chưa có
session, trả null chỉ sau khi xác nhận preview còn public. `demoAuctionSimulation(id: sessionUUID)` trả
summary/configuration cho owner, participant đã đăng ký hoặc ADMIN có view_auction_simulations; người
khác chỉ đọc khi source preview hiện còn public. Sau khi source bị gỡ, participant vẫn được đọc bản điều
lệ demo đã chấp nhận và lịch sử riêng trong retention của session. Đây là quyền audit đã chấp nhận khi
register, khác follow preference vốn không được đọc lại nội dung hidden. Không có anonymous simulator API.

## Quyền

| Actor | Quyền |
|---|---|
| Owner active, source seller đủ điều kiện | Tạo simulator từ own public preview, đọc lịch sử own session |
| User active khác owner | Đăng ký, đọc own participation/guarantee/bids và đặt giá demo đủ điều kiện |
| ADMIN + auctions.manage_auction_simulations | OPEN/CLOSED/CANCELLED session theo time/state |
| ADMIN + auctions.record_demo_auction_guarantees | Ghi CONFIRMED/RELEASED demo amount cho participant khác mình |
| ADMIN + auctions.view_auction_simulations | Đọc session và danh sách participant riêng cho vận hành |

Staff/role string/quyền review plan hoặc moderate preview không thay thế ba permission riêng. Không tự
cấp bảo đảm, kể cả superuser; source owner không tham gia/bid phiên của mình. Bảo đảm cho account
inactive bị từ chối; release terminal vẫn là tác vụ operator. Không có input bidder/userId để chọn người đặt
hoặc xem lịch sử của người khác. Participant alias UUID được server tạo riêng mỗi session, không là
user ID/username/email hoặc capability đọc dữ liệu participant khác.

## State và thời gian

| Stage hiện tại | Thao tác | Điều kiện | Kết quả |
|---|---|---|---|
| Chưa có session | Owner create | Source public trước endsAt | SCHEDULED |
| SCHEDULED | Admin OPEN | startsAt <= now < endsAt, fresh source | OPEN |
| SCHEDULED/OPEN | Admin CLOSED | now >= endsAt | CLOSED |
| SCHEDULED/OPEN | Admin CANCELLED | Được phân quyền, không cần source còn public | CANCELLED |
| CLOSED/CANCELLED | Thao tác stage mới | Từ chối | Terminal |

Register được ở SCHEDULED/OPEN trước endsAt; bid chỉ OPEN và đúng cửa sổ. Gate dùng giờ server,
client không gửi thời gian. Không có implicit status update khi đọc hoặc khi đồng hồ đi qua endsAt;
đến hạn bid đã bị chặn dù status chưa CLOSED. Admin đóng session ghi người dẫn đầu **demo** đã nhận,
hoặc không có leader nếu chưa có bid. Không tạo người thắng/đơn/nghĩa vụ thanh toán thật, SCO hoặc phạt.
Cancel không xóa giá lịch sử. CLOSE/CANCEL và RELEASE vẫn xử lý được khi source preview đã mất.

## Bảo đảm demo và nghĩa vụ tính toán

Đăng ký ban đầu guaranteeStatus=NONE, amount=0; chấp nhận điều lệ không cấp quyền đặt giá.
Admin ghi CONFIRMED với số tiền dương, không giảm so với confirmed amount cũ và trước endsAt.
Guarantee expiry do server đặt đúng endsAt, không nhận expiry hoặc trạng thái PSP từ client. Mỗi record
được ghi cùng audit bất biến và guaranteeRevision tăng; bid_count không tăng revision bảo đảm.

| Cơ chế frozen | Số tiền demo cần để nhận bid |
|---|---|
| POSTPAID_DEPOSIT | max(depositMinimum, ceil theo currency unit của startingPrice × depositPercent / 100) |
| FULL_COVERAGE | Giá bid đề xuất + fixed buyerFee |

POSTPAID_DEPOSIT là khoản tham gia cố định tính từ startingPrice theo điều lệ simulator này, không bảo
đảm toàn bộ giá trúng; phí/chi phí khác chỉ là mô tả cấu hình. FULL_COVERAGE kiểm đủ price + fixed fee cho
mỗi bid. Decimal string theo VND 0 decimal, USD/EUR 2 decimal; không FX hoặc làm tròn giá đặt. Ví dụ
VND startingPrice=101, depositPercent=1, minimum=0 cần 2 đơn vị (ceil), không 1.01 hoặc 1.

CONFIRMED là assertion của admin demo, không verified PSP. Cap đến 2000000000000 đơn vị cùng
currency để bao gồm giá+fixed fee; giới hạn giá bid vẫn theo cấu hình validator (tối đa 1000000000000).
History không nhận số tài khoản/thẻ/ngân hàng/giao dịch thật. Đến expiry, read trả effective EXPIRED mà
không ghi lại row. Sau CLOSED/CANCELLED, admin có thể RELEASED với amount="0"; giữ audit trước đó,
không hoàn tiền thật. RELEASED terminal, chỉ retry nonce cũ được nhận; không tự re-hold hoặc release khi đọc.

Participation output có requiredForNextBid, sufficientForNextBid và localWindowOpen. sufficientForNextBid
chỉ xác nhận phép tính theo bảo đảm demo, không đảm bảo source vẫn public hoặc bid sẽ được nhận.
Server luôn kiểm source/time/revision/increment/caps lại khi bid. guaranteeExpiresAt null khi NONE/RELEASED.

## Nhận giá

Bid mới phải đáp ứng đồng thời:

- Active user đã đăng ký đúng session, đã chấp nhận frozen terms, không là source owner.
- Session OPEN trong cửa sổ và source preview/product/variant vẫn hợp lệ tại fresh read.
- expectedRevision khớp session hiện tại, không ghi đè giá cạnh tranh từ quote cũ.
- Bid đầu >= startingPrice; bid tiếp >= highestAmount + bidIncrement; mọi amount nằm đúng lattice
  startingPrice + n × bidIncrement, không phần lẻ vượt currency scale.
- Guarantee CONFIRMED chưa hết hạn và đủ theo công thức cơ chế; không có pending/unknown PSP được
  coi là quyền đặt giá vì simulator không tích hợp PSP.
- Chưa chạm effectiveBidLimit của participant và maxBidsPerSession trong limits snapshot.

Cấu hình maxBids=0 là không có giới hạn nghiệp vụ đề xuất, nhưng simulator có technical cap được hiển thị
trong limits và ràng buộc termsDigest. effective_bid_limit = min(maxBids nếu dương, server cap), hoặc
server cap nếu maxBids=0. User phải chấp nhận các giới hạn này trước khi đăng ký; không gọi demo cap là
một phiên live không giới hạn.

Accepted bid tăng sequence, session revision/count/leader và own participant count trong một transaction.
Bid/leader update lỗi thì tất cả rollback. Giá sai, source/provider failure, collateral thiếu hoặc stale revision
không đổi người dẫn đầu/counter. Bid cùng user/session/amount/nonce retry trả bid cũ changed=false dù đã
đóng/gỡ source; không tạo giao dịch mới. expectedRevision chỉ là guard cho bid mới, không xét lại quote của
một bid đã commit. Nonce khác amount/session trả CONFLICT, không âm thầm tăng giá.

## API

Tất cả input sau là req, không null/default; demoAccepted phải true, termsAccepted phải true và digest khớp.
Field lạ bị GraphQL từ chối. Mutation cần session/CSRF. Không cho client override local/DEBUG/policy,
source configuration, aliases, guaranteed expiry hoặc kết quả PSP.

| API | Input |
|---|---|
| createMyLocalAuctionSimulation | previewId:UUID!, clientReference:UUID!, demoAccepted:Boolean! |
| changeLocalAuctionSimulation | id:UUID!, clientReference:UUID!, expectedRevision:Int!, status:String!, demoAccepted:Boolean! |
| registerMyLocalAuctionParticipation | id:UUID!, clientReference:UUID!, termsDigest:String!, termsAccepted:Boolean!, demoAccepted:Boolean! |
| recordDemoAuctionGuarantee | participantId:UUID!, clientReference:UUID!, expectedRevision:Int!, status:String!, amount:String!, demoAccepted:Boolean! |
| placeMySimulatedAuctionBid | id:UUID!, clientReference:UUID!, expectedRevision:Int!, amount:String!, demoAccepted:Boolean! |
| demoAuctionSimulation | id:UUID! (session) |
| demoAuctionSimulationForPreview | id:UUID! (preview) |
| myDemoAuctionParticipation | id:UUID! (session), nullable khi chưa đăng ký |
| myDemoAuctionBids | id:UUID! (session), own accepted bids, sequence giảm dần |
| adminDemoAuctionParticipants | id:UUID! (session), permission view riêng |

Stage status chỉ OPEN/CLOSED/CANCELLED. Guarantee status chỉ CONFIRMED/RELEASED. Revision >=1;
stage/bid dùng session revision, guarantee dùng guaranteeRevision participant. amount là decimal string
tối đa 32 ký tự, không float/NaN/Infinity hoặc số âm; không có currency input ngoài frozen config.

Mutation trả ok/changed, errors và một session/participant/bid nullable khi lỗi. Session gồm UUID,
previewId, status/revision, currency, configuration/limits/termsDigest, startsAt/endsAt/expiresAt,
bidCount, currentDemoAmount nullable (null trước bid đầu), demoLeaderAlias nullable, nextMinimum và
các cờ demo/real ở đầu tài liệu. Không có source plan ID/account owner ID trong type này.

Participant gồm alias UUID, sessionId, guaranteeRevision/effective status/confirmedDemoAmount/expiry,
requiredForNextBid, sufficientForNextBid/localWindowOpen, acceptedTermsDigest, bidCount, source ADMIN_DEMO,
pspVerified=false/realFundsHeld=false và guaranteeEvents (status/amount/revision/createdAt). Chỉ admin type
có userId. My bids gồm id, sessionId, sessionRevision hiện tại, sequence, amount, participantAlias,
createdAt, source LOCAL_AUCTION_SIMULATOR/isDemo=true. Không trả danh tính đối thủ hoặc audit actor qua
owner participation/bid API. Danh sách bounded theo limits snapshot, không public bidder list.

## Nonce, quota và khóa

Create nonce theo owner; register và bid nonce theo user qua các sessions, namespace tách nhau.
Stage nonce theo actor qua lifecycle events, guarantee nonce theo operator qua guarantee events.
Retry không tăng count/revision hoặc hồi sinh status/guarantee đã release. HMAC cho stage/guarantee
ràng buộc action/session hoặc participant/revision/amount; khác payload CONFLICT. Auth, local gate,
acknowledgment và retention luôn áp dụng; xoay SECRET_KEY có thể làm stage/guarantee replay CONFLICT.
termsDigest đã snapshot không tự đổi khi key/policy thay đổi và không là credential để nhận tiền.

Writers khóa actor User (guarantee khóa actor/participant user theo PK), rồi source plan/preview khi cần,
session và participant. Close/release không lấy source lock sau session để vẫn xử lý source mất và giữ
lock order. Accepted bid được serialize theo session cùng stale revision; không hứa native CAS hoặc
exactly-once tài chính. SQLite tests không chứng minh PostgreSQL lock races/deadlock.

## Policy và retention

`.env.template` → `config/modules/auction_simulation.toml` → validated policy; init/up bổ sung config/migration
mà giữ env/data. `publicConfig.auctionSimulation.enabled` là effective gate local+DEBUG+flag;
realBiddingEnabled=false và isDemo=true kể cả khi enabled. Không đổi policy features.auctions.

| Biến | Mặc định | Giới hạn |
|---|---|---|
| POLICY_AUCTION_SIMULATION_ENABLED | false | true/false, thêm local + DEBUG |
| POLICY_AUCTION_SIMULATION_MAX_SESSIONS_PER_OWNER | 10 | 1–100, mọi session retained |
| POLICY_AUCTION_SIMULATION_MAX_PARTICIPANTS | 50 | 1–200/session |
| POLICY_AUCTION_SIMULATION_MAX_BIDS_PER_SESSION | 200 | 1–1000 |
| POLICY_AUCTION_SIMULATION_MAX_BIDS_PER_PARTICIPANT | 50 | 1–200, <= maxBidsPerSession |
| POLICY_AUCTION_SIMULATION_MAX_GUARANTEE_UPDATES | 10 | 1–100 CONFIRMED updates/participant |
| POLICY_AUCTION_SIMULATION_RETENTION_DAYS | 30 | 1–365, sau endsAt |
| POLICY_AUCTION_SIMULATION_CLEANUP_BATCH_SIZE | 50 | 1–500/session mỗi lệnh |

Các participant/bid/guarantee caps được snapshot vào session; thay policy không rewrite terms đã nhận.
RELEASED cuối cùng vẫn được phép khi đạt guarantee update cap. Retention expiresAt cố định = endsAt +
retention tại tạo, áp dụng mọi stage kể cả session chưa đóng; local-only data không giữ nghĩa vụ tiền thật.
Đến hạn mọi query/mutation/replay bị chặn AUCTION_SIMULATION_EXPIRED trước khi xóa vật lý.

Session giữ public preview UUID/product/config snapshot độc lập, không FK cascade từ source plan/preview.
Source bị gỡ/xóa khiến không nhận bid/register/open mới, nhưng giữ own participant history đến deadline
riêng; không vô tình xóa bid audit sớm khi chạy source-plan cleanup. Operator chủ động chạy bounded command:

```bash
python manage.py prune_demo_auction_sessions
```

Cleanup chạy cả khi feature/gate tắt, xóa expired session và participant/bid/guarantee/lifecycle events,
không User, product, source plan, native order hay payment. Không tự cài scheduler; không hứa retry vô hạn
sau dữ liệu đã xóa hoặc thu hồi bản client/backup từng lưu. Demo leader không phát sinh thanh toán/SCO.

## Ví dụ

```graphql
mutation RegisterDemo($session: UUID!, $nonce: UUID!, $terms: String!) {
  registerMyLocalAuctionParticipation(
    id: $session clientReference: $nonce termsDigest: $terms termsAccepted: true demoAccepted: true
  ) {
    ok changed participant { id guaranteeRevision guaranteeStatus pspVerified }
    errors { code field message }
  }
}
```

Sau admin ghi nhận demo guarantee và OPEN trong cửa sổ:

```graphql
mutation DemoBid($session: UUID!, $nonce: UUID!, $revision: Int!, $amount: String!) {
  placeMySimulatedAuctionBid(
    id: $session clientReference: $nonce expectedRevision: $revision amount: $amount demoAccepted: true
  ) {
    ok changed bid { id sequence amount sessionRevision isDemo }
    errors { code field message }
  }
}
```

Đọc lại session/participation trước bid tiếp theo; không auto nâng giá sau CONFLICT. Dùng admin
recordDemoAuctionGuarantee(status:"RELEASED", amount:"0") sau CLOSED/CANCELLED để kết thúc bảo đảm demo.

## Lỗi và phạm vi

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED/AUTH_FORBIDDEN | Session/active/role/permission sai, self-grant hoặc owner tham gia own session |
| FEATURE_DISABLED | Không local/DEBUG hoặc feature off |
| NOT_FOUND | Source hiện không public, unknown session/participation hoặc không được đọc historical session |
| AUCTION_PLAN_ACK_REQUIRED | Chưa chấp nhận demo |
| AUCTION_SIMULATION_TERMS | Chưa đồng ý hoặc termsDigest không khớp |
| AUCTION_SIMULATION_STATE | Sai stage/window, duplicate session, release sớm hoặc terminal |
| AUCTION_SIMULATION_LIMIT | Retained session/participants/bids/guarantee cap |
| AUCTION_SIMULATION_EXPIRED | Session quá expiresAt, kể cả retry |
| AUCTION_DEMO_GUARANTEE | Chưa đủ/confirmed/valid bảo đảm demo, giảm cap hoặc giá trị không hợp lệ |
| AUCTION_BID_INVALID | Chưa đủ minimum hoặc sai exact increment |
| CONFLICT | Stale revision hoặc nonce trùng khác binding/payload |
| VALIDATION_INVALID | UUID/revision/status/amount/scale sai |
| UPSTREAM_NETWORK/PROVIDER_UNAVAILABLE | Không xác minh được public source |

F051/F067 có local simulated bidding/own history, F052–F054 và F042 có phần đăng ký/giới hạn/lịch sử/
release demo, F059 mới đóng simulator và xem demo leader. Không coi đó là live auction, PSP-confirmed
hold, kết quả người thắng hoặc nghĩa vụ thanh toán đã thực hiện. Bằng chứng ở [TESTING](../../TESTING.md);
không xác nhận live Saleor, PSP, Docker hoặc PostgreSQL concurrency từ các test SQLite/native mocks.

## Rút giá mô phỏng riêng tư

[BID_WITHDRAWALS](BID_WITHDRAWALS.md) bổ sung yêu cầu và admin xét duyệt. Session thêm activeBidCount, tách tổng bidCount đã nhận; bid thêm withdrawn/withdrawnAt. Sau khi rút hết giá, leader/amount null dù bidCount còn dương. Không hoàn lượt đã dùng hoặc thay đổi bảo đảm demo.

Simulator chỉ nhận plan/publication DEMO; publication chính thức MANUAL được chặn WORKFLOW_MODE để không dùng cấu hình vận hành thật với bảo đảm/giá giả. Xem [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md).

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

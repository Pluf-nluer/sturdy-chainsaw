[🧭 Điều hướng tài liệu](../NAVIGATION.md)

# Architecture

Ranh giới trách nhiệm và các nguyên tắc nghiệp vụ của fuzzy-pancake.
Trạng thái triển khai được lưu riêng trong báo cáo/cập nhật.

## Modular monolith + Saleor Core

```mermaid
flowchart TD
  C["API clients"] --> A["fuzzy-pancake Django / GraphQL"]
  A --> D["Application database"]
  A --> S["Saleor GraphQL"]
  S --> SD["Saleor database"]
  A --> Q["Valkey / Celery"]
  Q --> W["Application workers"]
  W --> P["Provider adapters"]
```

- Django của fuzzy-pancake sở hữu định danh public, shop ownership, đấu giá, grading, lưu kho, moderation.
- Saleor sở hữu catalog thương mại, variants, stock, checkout, order và transaction thương mại.
- Hai database riêng trong một PostgreSQL cluster ở local; không viết trực tiếp vào bảng Saleor.
- Local chia sẻ cluster owner để khởi tạo ít file; production dùng role riêng, quyền tối thiểu.
- Không fork Saleor. Các custom field/quan hệ lưu trong backend, liên kết bằng opaque ID Saleor.
- Không giả định token ứng dụng được Saleor chấp nhận. Identity integration phải quy định mapping user,
  account lifecycle và quyền trước khi mở API commerce cho người dùng.
- Adapter commerce dùng `SALEOR_API_URL`; app token giữ ở server và chỉ có quyền cần thiết.
- Seller có năng lực mua hàng và quyền bổ sung theo shop; admin được kiểm tra quyền cụ thể ở từng thao tác.
- Seller không được nhận staff/app token Saleor. Token đó chỉ dùng server-side sau khi kiểm tra ownership.
- Saleor public host port chỉ để test local. Khi production, đặt Saleor trên private network và chỉ expose facade
  hoặc allowlist các operation public; không public đường quản trị để vượt kiểm tra seller.

## Ranh giới module

| Namespace dưới `backend/apps/` | Trách nhiệm |
|---|---|
| `core` | Policy, lỗi, GraphQL root, health, tác vụ chung |
| `accounts` | Email/phone registration/login, OAuth, verification, recovery, profile, address, account admin |
| `stores` | Seller onboarding/duyệt hồ sơ, ownership, tìm kiếm và hồ sơ gian hàng |
| `catalog` | Saleor catalog adapter, tìm kiếm/highlights, favorites, rating/reply |
| `commerce` | Saleor checkout/cart/order adapter, order ownership và seller projections |
| `payments` | PSP, COD, authorization/capture/release, đối soát, webhook inbox |
| `fulfilment` | Carrier adapter, tracking, mapping shipments về order |
| `buying_requests` | Nhu cầu tìm mua, phản hồi seller và quyền xem |
| `auctions` | Auction rules, participation, bid, closure, SCO, dispute |
| `grading_ai` | Ảnh thẻ, job prediction, confidence, lịch sử, kết quả tham khảo |
| `grading` | Hồ sơ gửi grading, intake, xác nhận, batch, kết quả/chứng nhận, lựa chọn sau grading |
| `warehouse` | Vị trí thẻ, chain of custody, phí và gia hạn/rút thẻ |
| `conversations` | Bình luận, phản hồi, report/block; realtime khi cần |
| `moderation` | Report, fraud, enforcement, content review, audit |
| `notifications` | Hộp thư riêng theo tài khoản, category catalog, outbox, subscription, tin shop và polling nguồn; tách activity |
| `reporting` | Tổng quan nền tảng / seller theo phạm vi quyền |

## Notification center

Domain transaction ghi NotificationEvent; worker fanout có checkpoint thành Notification của từng người,
kiểm preference và quan hệ owner/follow/bid/permission. Thông báo không cấp quyền mở record nguồn.
Danh mục ORDERS/SELLER_NEWS/AUCTIONS/PRODUCTS/ACCOUNT được expose qua API; delivery không dùng activity collector.
Native order/product thay đổi được quan sát bằng các lượt polling giới hạn, không giả webhook hoặc realtime.
Chi tiết: [Notifications](modules/NOTIFICATIONS.md).

## Quy tắc phải giữ khi triển khai nghiệp vụ

### Identity và session

Tài khoản hỗ trợ đăng ký bằng email HOẶC số điện thoại.
`email` nullable, phone nullable, nhưng ít nhất một contact; username unique không phân biệt hoa/thường,
email unique không phân biệt hoa/thường; phone chuẩn E.164 unique nếu có. Cả hai verification mặc định false.
Google/Facebook cần consent điều khoản, state/nonce, kiểm tra token provider, liên kết có reauthentication;
không tự ghép tài khoản chỉ vì cùng email chưa được tin cậy. Seller nộp hồ sơ, admin duyệt; không tự nâng role.
Lệnh quản trị Django dùng username nội bộ; luồng public dùng identifier theo phương thức đăng nhập đã liên kết.

Session mặc định 24h, remember me tối đa 14 ngày là policy. Cookie session lưu DB, HttpOnly, SameSite=Lax.
Luồng login/logout/remember me phải rotate session key khi login, dùng `set_expiry`
theo rememberMe, logout thu hồi session phía server, policy thay đổi không tự viết lại session đã tồn tại.
Nếu bổ sung JWT public, quy định riêng thời hạn, rotation và thu hồi refresh token; không suy ra từ cookie session.

### Order và marketplace

Dùng Saleor checkout làm cart; không tạo cart có giá/tồn kho độc lập. Revalidate giá, stock, shipping
khi tạo đơn; mua ngay và cart dùng cùng service đặt hàng. Multi-seller cần mapping theo order line,
seller chỉ xem phần giao dịch của mình. Chốt chính sách tách đơn/thanh toán/phí/hoàn tiền trước khi code;
không coi Saleor là marketplace multi-vendor có sẵn.

### Đấu giá và PSP

- Server time là nguồn thời gian, lưu UTC; lock row/transaction để kiểm tra bid cạnh tranh.
- Không giữ DB lock trong lúc chờ PSP qua mạng. Dùng reservation/payment state + webhook,
  sau đó transaction khóa auction và kiểm tra lại thời hạn, bước giá, hạn mức trước khi ghi bid hợp lệ.
- Chỉ chấp nhận bid khi PSP xác nhận bảo đảm còn hiệu lực; pending/unknown không là thành công.
- Hai mode tách biệt: bảo đảm tham gia + trả sau và bảo đảm toàn phần.
- Không lưu PAN/CVV/thông tin tài khoản ngân hàng thô; chỉ provider reference và trạng thái cần thiết.
- Capture/release idempotent; xác minh chữ ký webhook, inbox unique event ID, chống replay,
  hỗ trợ sự kiện đến sai thứ tự và đối soát. Outbox được commit cùng thay đổi DB trước khi worker gửi đi.
- Winner do hệ thống xác định từ bid hợp lệ, seller không chọn lại. Không mặc nhiên thu toàn bộ bảo đảm.
- SCO theo giá hợp lệ của chính người được mời; từ chối không bị phạt; chấp nhận cần kiểm tra lại bảo đảm.
- Scheduler chỉ kích hoạt đóng phiên; DB transaction mới là nguồn quyết định đúng một lần.

### Grading, AI và kho

- AI prediction là ước tính, không là grading/chứng nhận chính thức; lưu model/version/input hash.
- Bằng chứng intake phải là ảnh mới, ghi nhận kiện, nhãn, phiếu kê, số lượng và định danh từng thẻ.
- Người gửi xác nhận thực nhận và giải quyết sai lệch trước khi gom lô gửi tổ chức grading.
- fuzzy-pancake là trung gian; kết quả chính thức thuộc tổ chức grading. Có chain of custody và audit lịch sử.
- Không tự động bán hoặc hồi hương thẻ khi người dùng chưa chọn.
- Retention sau grading phải dựa trên policy được chủ dự án phê duyệt; không tự giả định 7 ngày.
- Ảnh riêng tư/chứng cứ dùng object storage private + signed URL khi production; local volume
  dành cho lưu trữ phát triển. Không expose `/media/` mặc định.

## Hạ tầng chọn theo nhu cầu

Ưu tiên PostgreSQL full-text + pg_trgm cho tìm kiếm; chỉ bổ sung search engine/event broker riêng
khi yêu cầu và số liệu vận hành chứng minh nhu cầu. Celery/Valkey xử lý job nền, cache và broker; không dùng Valkey làm sổ cái
thanh toán hoặc nguồn tồn kho/auction chính. Chat và auction realtime có thể bổ sung ASGI/SSE/WebSocket;
lựa chọn giao thức phải phù hợp mô hình kết nối và triển khai. AI provider, PSP, SMS, OAuth, carrier, object storage cần
credentials và hợp đồng adapter thực; feature chỉ bật sau khi adapter đáp ứng contract; không giả lập thành công ở chế độ vận hành thực.

---

## Owner-bound commerce integration

`apps.commerce` chỉ giữ CartLink local và điều phối Saleor Checkout bằng operation cố định không có token quản trị. Checkout ID là capability bí mật; ownership do session của ứng dụng xác định trước mọi operation. Saleor giữ vai trò tính giá, thuế, phí và validation tồn. Transaction local tuần tự hóa mutation cùng tài khoản nhưng không thể rollback tác dụng phụ của request Saleor.

`config/access.py` và `apps.core.access` xử lý endpoint test tùy chọn, không mở public management API Saleor. Scope proxy trust theo đúng Host và scheme ngrok, trong khi session/CSRF vẫn do Django kiểm tra.

## Product ownership and reconciliation

Store/ManagedProduct là nguồn quyền sở hữu local; Saleor giữ commerce data. Desired state không phải quote hoặc bản sao tự đồng bộ mọi thay đổi Dashboard. Operation privileged cố định kiểm tra owner/permission trước khi gọi integration; seller không được gửi query/token/upstream identity tùy ý. App token được giữ server-side; anonymous catalog vẫn không dùng token.

Local setup dùng upstream ORM trong image pin, không fork Saleor. Dashboard là service profile loopback tùy chọn, có API proxy cùng origin và identity staff riêng; không phải frontend marketplace hoặc seller portal được cấp staff toàn nền tảng.

## Product discussion lifecycle

`apps.conversations` giữ aggregate ProductComment: root, seller reply một tầng, moderation state và clientReference chống trùng. Quyết định F096 nằm cùng aggregate để status/revision/history có transaction chung; reporting/block/chat có namespace riêng và không được suy ra là đã có từ comment API. Ownership dựa trên ManagedProduct/Store, visibility kiểm tra bằng public Saleor transport, không app token. Owner redaction và admin hide/delete không phụ thuộc upstream để xử lý nội dung khi Saleor gián đoạn. Không dùng comment để thu thập activity hoặc tính verified-purchase rating. [PRODUCT_COMMENTS](modules/PRODUCT_COMMENTS.md) mô tả quyền và vòng đời.

## Private case review

`apps.moderation` sở hữu ViolationReport và ReportDecision trong cùng transaction. Target là public resource reference; subject local được server xác định tại tiếp nhận, không phải user ID từ caller. Case content chỉ reporter và reviewer có permission được đọc; projection reporter không chứa identity người khác. CONFIRMED là kết luận hồ sơ, không cấp hoặc thực thi quyền khóa/ẩn đối tượng. Account/store/comment/product enforcement vẫn đi qua module chuyên trách. Retention xóa cả case và history theo tuổi từ createdAt, không phải activity tracking. Xem [VIOLATION_REPORTS](modules/VIOLATION_REPORTS.md).

## Store logo transaction and delivery

Store branding dùng một JPEG nhỏ đã chuẩn hóa trong StoreLogo, tách khỏi truy vấn metadata Store và khỏi media sản phẩm native Saleor. Blob/alt/digest/revision cập nhật cùng database transaction; HTTP GET đọc blob và visibility/revision trong cùng SQL snapshot để không trộn ảnh mới với URL cũ. Không có filesystem write hoặc orphan cleanup lane; database backup chứa logo. Đây là dữ liệu branding có quota byte cố định, không phải kho attachment tổng quát. Endpoint kiểm tra quyền cả khi caller biết URL, không public-cache ảnh bỏ qua suspension. Xem [STORE_LOGOS](modules/STORE_LOGOS.md).

## Activity API isolation contract

Activity recording được thiết kế trong một module/API duy nhất, chỉ ghi theo lời gọi endpoint rõ ràng; không chèn tracking vào middleware/signal/model/resolver/service search, product hoặc login. Event/consent/quota dùng alias SQLite riêng, identity và role vẫn từ hệ thống chính, không relation xuyên database. Cổng xem thống kê và cổng ghi độc lập; loại event có allowlist cấu hình riêng. [ACTIVITY_API_DESIGN](modules/ACTIVITY_API_DESIGN.md) mô tả quyết định kiến trúc; [ACTIVITY](modules/ACTIVITY.md) là API vận hành. Route gốc /api/activity/ vẫn 501; collector chỉ dùng /api/activity/events/.

## Owner-bound checkout preparation

Commerce dùng native Checkout API không Authorization header để đọc/cập nhật capability do CartLink server giữ. Local user lock serialize cart và preparation mutations; timestamp kiểm tra stale input, không phải compare-and-swap native hoặc distributed transaction. AddressBook membership được kiểm tra trước gửi PII. Delivery options được tính qua mutation tường minh và chỉ xuất HMAC handle bound user/cart/native method/quote price; không trả raw CheckoutDelivery ID. Không charge/order completion hoặc auto activity. [CHECKOUT_PREPARATION](modules/CHECKOUT_PREPARATION.md) nêu giới hạn và recovery.


## Buying intent and private proposals

`apps.buying_requests` lưu bài tìm mua và đề nghị trong database của ứng dụng. Owner và store lấy từ session/registry local; nội dung đề nghị chỉ chủ bài và chủ shop đọc. Đóng bài/rút đề nghị là terminal, ghi cùng quota trong transaction local; không liên hệ Saleor, tạo order/payment hoặc activity. Xem [BUYING_REQUESTS](modules/BUYING_REQUESTS.md).


## Grading service information

`apps.grading.ServicePackage` và `PackageRevision` lưu thông tin gói grading do operator quản lý trong database của ứng dụng. Public chỉ đọc gói published/đang hiệu lực; compare lấy một SQL snapshot với cùng quantity/currency, không FX, không quote/booking. Permission riêng và revision bảo vệ full replacement; audit snapshot commit chung. Timeline là thông tin dự kiến của dịch vụ, không phải trạng thái submission. Xem [GRADING_SERVICE_GUIDE](modules/GRADING_SERVICE_GUIDE.md).


## Grading intake registration

`Submission` giữ cards/package/policy snapshots riêng tư cùng fee estimate; `SubmissionEvent` giữ lịch sử trạng thái tối thiểu trong transaction chung. Owner lấy từ session; reviewer cần permission riêng. READY_TO_SEND là cho phép gửi, không phải physical receipt. Snapshot không tự đổi theo guide/env; thay điều kiện chặn duyệt gửi và cần người dùng xác nhận lại trên hồ sơ mới. Không gọi Saleor/payment/activity và không tự suy ra custody hay grading result. Xem [GRADING_SUBMISSIONS](modules/GRADING_SUBMISSIONS.md).


## Versioned physical receipts

IntakeImage/IntakeImageContent tách metadata khỏi blob JPEG private; upload không đưa ảnh vào static media. IntakeReceipt là phiên bản bất biến của thông tin kho/đối chiếu/mapping ảnh và giải quyết sai lệch. SubmissionEvent FK liên kết đúng biên bản đã ghi/xác nhận/phản đối. Quyền receive_grading_cards tách review hồ sơ; owner chỉ xác nhận bản mới nhất đã giải quyết, có thẻ. RECEIPT_CONFIRMED chưa phải grading/batch/shipment quốc tế. Xem [GRADING_RECEIPTS](modules/GRADING_RECEIPTS.md).


## Outbound grading allocation

GradingBatch/BatchMember giữ toàn bộ thẻ của các receipt đã được owner xác nhận, cùng dịch vụ/revision/currency. Conditional unique constraint trên active allocation ngăn hồ sơ thuộc hai lô. Hủy DRAFT giữ history và giải phóng allocation; dispatch kiểm tra lại membership và liên kết chứng từ riêng tư. BatchEvent tách publicMessage khỏi internalNote; SubmissionEvent liên kết batch/receipt trong cùng transaction. Owner chỉ đọc manifest slice của mình; shipment source là OPERATOR, không giả carrier integration. BatchProof/Content tách blob và chỉ chia sẻ ảnh đã được operator duyệt ownerVisible. Xem [GRADING_BATCHES](modules/GRADING_BATCHES.md).


## Private grading inquiries

GradingCase/GradingCaseEvent lưu yêu cầu chậm/thất lạc riêng với cổng và permission riêng. Owner/session giới hạn submission; context chỉ snapshot shipment facts của owner, không copy shared manifest hay staff notes. Review không thay custody/shipment/grade/payment; internalNote không có trong schema owner. Conditional unique active case, revision, quota và transactional event bảo vệ cập nhật; active investigation không tự expire, closed retention chỉ xóa case/timeline. Xem [GRADING_CASES](modules/GRADING_CASES.md).


## Durable customer order intent

OrderPlacement commit trước native orderCreateFromCheckout, dùng app order riêng có HANDLE_CHECKOUTS/MANAGE_ORDERS/MANAGE_CHANNELS; không thay quyền/token provisioning catalog. Owner từ session và checkout từ CartLink. PENDING/UNKNOWN chặn cart/checkout writes; reconcile chỉ query checkout UUID/channel server-bound và không retry create. Native order phải khớp checkout/channel trước khi công bố PII; local IDs/snapshot tách capability. Snapshot/history có observedAt và explicit refresh, không giả payment collection hoặc native CAS. Giá/status/paid bất thường giữ order tồn tại và attention flag. Xem [ORDER_PLACEMENT](modules/ORDER_PLACEMENT.md).

## Customer shipment observations

OrderDeliverySnapshot cache fulfillment native sau owner-bound read; order snapshot được cập nhật cùng transaction. Native IDs chỉ ở server, shipment reference là HMAC. OrderReceiptConfirmation là lời xác nhận local bất biến của customer, với revision/digest/snapshot riêng. FULFILLED không suy ra carrier delivered hoặc paid. Fresh query và local revision guard không phải native CAS. Xem [ORDER_DELIVERY](modules/ORDER_DELIVERY.md).

## Isolated external-service demonstrations

DemoShipment/Event là admin-authored timeline có audit/revision, không trộn vào Saleor OrderDeliverySnapshot hoặc customer receipt. SandboxPayment giữ VNPAY thử nghiệm với quote/UUID riêng; callback MAC được kiểm tra trước lookup và IPN chỉ cập nhật observation sandbox. Return chỉ kiểm tra integrity. Mặc định các cổng demo tắt; không tăng quyền role, bật thanh toán thật hoặc dùng gateway production. Gunicorn log path-only tránh query chứa chữ ký/bank reference. Xem [DEMO_SHIPPING](modules/DEMO_SHIPPING.md), [VNPAY_SANDBOX](modules/VNPAY_SANDBOX.md).

## Manual and demo grading results

Result bind vào active outbound BatchMember, snapshot đúng physical references và package organization. Result version bất biến, owner decision độc lập với source statements; audit/result/status commit chung. Internal notes/actor identity tách owner type, không chia sẻ manifest của member khác. Nguồn OPERATOR_MANUAL là biên bản admin kiểm tra thực tế, cần recordsChecked/evidenceReference và permission ghi riêng; OPERATOR_DEMO giữ nguyên lịch sử giả lập. Không trộn mode giữa versions và không coi cả hai nguồn là certificate verified. Follow-up chỉ là ý định, actionExecuted=false; không native order/payment/activity side effect. Xem [GRADING_RESULTS](modules/GRADING_RESULTS.md).

## Historical seller entitlements and reputation

OrderPlacement giữ private seller_snapshot tại checkout trước native write; native line product/variant/quantity proof tạo entitlement bất biến theo order/store. Review cần entitlement và owner receipt, không suy seller theo catalog hiện tại hoặc native SKU. Review/reply xuất bản riêng bởi moderator, stats chỉ dùng published visible reviews; customer identity/order PII không lộ công khai. Withdraw xóa text và không thể hồi sinh qua retry. Xem [SELLER_REVIEWS](modules/SELLER_REVIEWS.md).

## Cancellation inquiry coordination

Customer và historical-entitled seller gửi inquiry riêng, admin chỉ thay local workflow. Native CANCELED observation mới đóng active inquiry; không gọi orderCancel/refund hoặc đánh đồng approval với canceled. Cache write theo actor/order/inquiry locks, không lấy customer lock sau order lock. Public requester projections không chứa PII/shared order data/staff notes; terminal access retention và bounded cleanup độc lập với native order. Xem [ORDER_CANCELLATIONS](modules/ORDER_CANCELLATIONS.md).

## Per-store seller demo processing

SellerOrderWork bind entitlement đã prove, chỉ giữ native line projection của own product/variant/quantity. Read cache và local stage có revision riêng; explicit fresh query precedes transition, actor/order/work lock kiểm lại inquiries và cache freshness. Customer chỉ đọc public progress. Handover atomically tạo một store-bound SELLER_DEMO parcel; admin journey reuse demo shipping, không native fulfillment/payment/stock/activity. Xem [SELLER_ORDERS](modules/SELLER_ORDERS.md).

## Cohort reporting observations

Reporting đọc cache local theo created_at intent trong timezone cấu hình. Admin cần permission riêng; seller chỉ historical proven entitlements. Tiền nhóm theo currency, paid-order gross tách khỏi observed charge/settlement, không nhận VNPAY demo thành tiền thật. Nullable current line facts đồng bộ theo native updatedAt; thiếu data khiến totals null, không fake zero. Aux holds/demo counts không hứa repeatable-read xuyên hệ thống. Xem [ORDER_REPORTING](modules/ORDER_REPORTING.md).

## Isolated phone verification demonstration

DemoPhoneChallenge lưu keyed digest/binding, owner inbox dựng OTP khi gọi tường minh; không plaintext code hoặc external send. DemoPhoneProof độc lập real phone_verified/login recovery. Local+DEBUG+feature gates, user-first locks và durable transactions giữ counter commit khi sai mã; per-owner cleanup không đảo lock. Không activity/implicit tracking. Xem [PHONE_VERIFICATION_DEMO](modules/PHONE_VERIFICATION_DEMO.md).

## Private manual identity decisions

IdentitySubmission giữ declaration và UUID evidence riêng, events là snapshot bất biến theo revision. User locks theo PK trước submission lock; state/event commit chung. Owner và admin list không lộ evidence, permission view/review tách biệt; cấm self-review. APPROVED là quyết định manual reference review, không auth/KYC/seller grant. Fixed access expiry áp dụng mọi trạng thái và bounded cleanup xóa toàn bộ private versions. Xem [IDENTITY_REVIEW](modules/IDENTITY_REVIEW.md).

## Explicit grading return demonstration

GradingReturnRequest bind latest confirmed RETURN_DOMESTIC decision và toàn bộ physical references; address snapshot do owner xác nhận không tự đổi theo address book. Request/event revision riêng, không sửa Submission/result/payment/custody. Admin permission riêng, owner-safe timeline và terminal private retention/redaction giữ tombstone chặn double return. Source GRADING_RETURN_DEMO không tạo shipment thật; explicit owner confirmation chỉ kết thúc mô phỏng. Xem [GRADING_RETURNS](modules/GRADING_RETURNS.md).

## Private discussion preferences

CommentAuthorBlock không sửa moderation/content/account. Outbound preference lọc authenticated public-discussion view; active pair ở cả hai chiều chặn new root tới store owner và seller reply tới root author. Ordered participant User locks trước product/comment serialize block/post trên nhiều sản phẩm. Withdrawn terminal rows có fixed access expiry/cleanup; tắt cổng tạo không vô hiệu hóa preferences hiện có. Không ảnh hưởng seller ratings/activity; xem [COMMENT_BLOCKING](modules/COMMENT_BLOCKING.md).

## Version-bound private identity photos

IdentityEvidenceImage bind Submission + evidenceReference + kind và createdRevision; bytes tách Content. Upload owner-only tăng revision và EVIDENCE_ADDED atomic, reference đã có human decision không nhận ảnh mới. Current/event projections không nhận ảnh ở revision tương lai; HTTP bind permission/owner/expiry/bytes trong một SQL read. Cascade cleanup theo expiresAt gốc, không official KYC hoặc auth grants. Xem [IDENTITY_EVIDENCE](modules/IDENTITY_EVIDENCE.md).

## Private auction configuration proposals

AuctionPlan giữ cấu hình demo và snapshot managed-product revision, events giữ immutable proposals/decisions. Submit/approve dùng anonymous native product/variant read nhưng không giữ stock hoặc mở auction. Owner/admin permission tách biệt, User locks theo PK trước plan/product; terminal retention xóa plan/history theo batch. Source AUCTION_CONFIGURATION_DEMO không nâng features.auctions hoặc tạo nghĩa vụ tài chính/activity. Xem [AUCTION_PLANS](modules/AUCTION_PLANS.md).

## Explicit public demo previews

AuctionPreview chụp approved plan revision sau owner consent, UUID public tách private plan ID. Public read kiểm source/currency/time/ownership/snapshot và anonymous native variant; scan cap không trả false end-of-list. Withdrawal/moderation terminal, follow preference owner-only không copy nội dung và không cấp quyền đọc hidden source. Cleanup source cascade preview/history/follows; no bids/stock/guarantee/payment/activity effects. Xem [AUCTION_PREVIEWS](modules/AUCTION_PREVIEWS.md).

## Local auction bidding demonstration

DemoAuctionSession chụp preview/config/limits và giữ retention độc lập source; participation acceptance không là PSP hold. AdminDemo guarantee monotonic, bid checks fresh source/window/caps/exact amount/coverage under source→session→participant locks. Leader/counter/bid commit atomic; terminal leader/release không real order/money/custody/activity. Local+DEBUG gate không bật features.auctions. Xem [AUCTION_SIMULATION](modules/AUCTION_SIMULATION.md).

Private DemoBidWithdrawalRequest/Event tách hồ sơ và audit khỏi bid. APPROVED soft-withdraw một bid, recompute active leader/count và tăng session revision atomic; accepted counts/sequence/guarantee giữ nguyên. Migration 0004 backfill active counts trước constraint. Xem [BID_WITHDRAWALS](modules/BID_WITHDRAWALS.md).

Mode MANUAL/DEMO được lưu ở aggregate gốc; publication/follow kế thừa plan, shipment handover cùng mode SellerOrderWork, grading return cùng mode confirmed result. Canonical APIs gọi nghiệp vụ chung với nguồn cố định, cấm client override hoặc relabel. Bằng chứng opaque UUID chỉ ở staff timeline, mode/evidence bind nonce; không tự suy ra native paid/fulfillment, carrier verification hoặc certificate verification. Xem [MANUAL_OPERATIONS](modules/MANUAL_OPERATIONS.md).

Warehouse Holding bind latest confirmed MANUAL result/HOLD và whole physical manifest; owner xác nhận HMAC offer trước actual admin RECEIVE. Contract rate/day snapshot không tự đổi theo policy, extension approval mới tăng end/agreed fee; no auto overdue fee/payment. Custody/case/end/fee/audit atomic, unique live submission/pending extension; physical handover chưa terminal đến owner confirm. Terminal redaction giữ tombstone, active custody không auto expire. Xem [WAREHOUSE](modules/WAREHOUSE.md).

GradingListingRequest bind MANUAL confirmed LIST_FOR_SALE, own active Store và từng physical card hash. Signed channel/terms offer, immutable desired price/currency và dedicated grading+catalog permissions bảo vệ atomic local draft approval/audit. expectedCurrency được giữ trên ManagedProduct và kiểm lại trước sync mutation, không FX. Request không native publish/stock/transfer custody; source proof chung ở grading.postgrading phục vụ cả listing và warehouse. Xem [GRADING_LISTINGS](modules/GRADING_LISTINGS.md).

Moderation USER nhận subject qua nguồn COMMENT/STORE public, không user directory. CERTIFICATE chỉ own MANUAL grading report với consent, snapshot đúng một certificate context, subject=null và source actor riêng chặn conflict. Private permission lọc admin queue/detail/history, fixed consent expiry độc lập policy thay đổi; report/decision/cleanup không tự grade/account/content enforcement hoặc certificate verification. Xem [CONTEXT_REPORTS](modules/CONTEXT_REPORTS.md).

## Kiểm duyệt nội dung tìm mua

[BUYING_MESSAGE_REPORTS](modules/BUYING_MESSAGE_REPORTS.md) bind public post và recipient-visible private proposal vào case moderation. Private message chỉ được chụp khi recipient đồng ý, có fixed expiry và permission riêng; decision không sửa nguồn/enforce sanction. Source locks theo actor/post/store/proposal, retry không khôi phục message đã rút hoặc refresh inbox.

## Quyết định kiểm duyệt nguồn tìm mua

[BUYING_MESSAGE_MODERATION](modules/BUYING_MESSAGE_MODERATION.md) tách cờ ẩn/revision/audit khỏi owner lifecycle và report findings. Admin public-post scope và private proposal-through-report scope khác nhau; private action không mở inbox hoặc sao chép body vào audit. Restore không mở lại CLOSED/WITHDRAWN, audit cleanup không bỏ cờ ẩn.

## Availability local của giỏ

[CART_AVAILABILITY](modules/CART_AVAILABILITY.md) dùng cùng predicate ownership/store state ở cart và order preparation. Dòng native merchant không map local trả flag null. Guard local không thay Saleor publication/price/stock, không tự sửa giỏ khi đọc; giảm/xóa vẫn theo native absolute-quantity mutations.

## Trạng thái gian hàng có audit

[STORE_STATUS](modules/STORE_STATUS.md) dùng shared statusRevision, actor/store lock và audit riêng cho owner availability/admin suspension. Legacy setters cùng serialization, không giả có CAS/nonce khi input cũ không cung cấp. Admin unsuspend không mở shop owner đã pause; không có native publication, order hoặc payment side effects.

## Onboarding theo phiên bản

[SELLER_APPLICATION_HISTORY](modules/SELLER_APPLICATION_HISTORY.md) tách revision của record khỏi submissionVersion, canonical review bind đúng revision đã đọc. Audit không copy declaration; owner/reviewer projection riêng. Approval role/Store/state/event/budget atomic; reviewer/applicant User locks theo PK order trước application, không native KYC hoặc Saleor side effects.

## Kiện grading từ grader trở về

[GRADING_RETURN_BATCHES](modules/GRADING_RETURN_BATCHES.md) gắn một actual return parcel vào whole outbound manifest. Owner projection/count chỉ own slice, private proof/admin notes tách biệt. Parcel RECEIVED không sửa Submission/result/custody; nếu có ledger thì kết quả mới chỉ MANUAL sau receipt, không DEMO. Terminal private data có fixed expiry, source tombstone giữ duplicate guard.

## Support context theo chặng grading

[GRADING_SHIPMENT_CASES](modules/GRADING_SHIPMENT_CASES.md) mở inquiry từ một owned outbound/international-return/manual domestic-return source. Owner đồng ý share minimum tracking snapshot, dùng case lifecycle độc lập source TTL; không giữ source lock theo thứ tự ngược, không auto sửa shipment hoặc copy private evidence/address. Legacy contexts không bị rewrite.

## Grading overview chỉ đọc

[GRADING_PROGRESS](modules/GRADING_PROGRESS.md) tổng hợp metadata của tám owner-bound sources, giữ riêng availability/coverage và source provenance. Không hợp nhất thành phần trăm hoàn thành, không native refresh hoặc auto-execute owner choice; disabled/expired count null, NOT_STARTED chỉ khi thực sự không có source record. Các source reads không là global repeatable-read snapshot.

## Order agreements, cases and held-transfer custody

CancellationConsent ghi một quyết định bất biến/counterparty/request; native execution kiểm tất cả affected
parties dưới order lock trước lưu intent. OrderComplaint tách theo entitlement, thread/audit riêng và support
permission; OPEN chặn preparation/whole-order financial disposition. OrderFunds/SellerObligationConfirmation
và OrderGovernanceEvent giữ manual custody/obligation assertions, không PSP hold/native paid. State và audit
commit chung; new complaint thu hồi RELEASE_READY về HELD. Xem [ORDER_GOVERNANCE](modules/ORDER_GOVERNANCE.md)
và [HELD_TRANSFERS](modules/HELD_TRANSFERS.md).

## Đấu giá, native stock và nghĩa vụ credit

Marketplace giữ phiên, ownership, consent, offer, review và sổ tiền trong database ứng dụng. Tồn kho và order thuộc Saleor. Package fuzzy_saleor cung cấp bề mặt kỹ thuật cho reservation native có tham chiếu bền vững, cập nhật checkout theo người nhận và cleanup theo vòng đời nghĩa vụ. API, worker và beat dùng cùng settings extension.

Backend commit stock/order intent trước native write. Kết quả chưa rõ được đọc đối chiếu theo đúng reference. Native slot chuyển sang allocation của order một lần, credit chuyển sang nghĩa vụ wallet order trong cùng intent local. Chuyển sang SCO giữ slot và thay context/contact của checkout. Phí và bồi thường có ledger riêng với quyền và bằng chứng tương ứng. Xem [MARKETPLACE_AUCTIONS](modules/MARKETPLACE_AUCTIONS.md).

[🧭 Điều hướng tài liệu](../NAVIGATION.md)

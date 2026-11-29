[Điều hướng tài liệu](../../NAVIGATION.md)

# Notification center

## Phạm vi và danh mục bắt buộc

`apps.notifications` là hộp thư thông báo **trong ứng dụng**, riêng cho từng tài khoản. Customer, seller và admin
sử dụng cùng API và danh mục, nhưng chỉ nhận thông báo có quan hệ nghiệp vụ hoặc quyền vận hành tương ứng.
Đây là dữ liệu nghiệp vụ, tách khỏi activity/telemetry; không suy hoạt động duyệt web thành thông báo.
Bản này không gửi email, SMS hoặc web push và không xin quyền notification của trình duyệt.

`notificationCategories` là danh mục chuẩn, có mã ổn định, label, mô tả, số lượng tổng/chưa đọc và `enabled`
của caller. Không phân loại bằng cách đoán nội dung title/body. `category` là nhóm để lọc, `kind` là mã sự kiện
chi tiết do server tạo. Thứ tự danh mục giữ ổn định; thứ tự bản tin được chọn riêng qua `sort`.

| Category ID | Nhãn | Nguồn và người nhận |
|---|---|---|
| `ORDERS` | Orders | Customer của đơn; seller đã có entitlement đúng shop/slice; trạng thái đơn, chuẩn bị/giao hàng, review và trạng thái thanh toán đã quan sát |
| `SELLER_NEWS` | Shop news | Người theo dõi shop tại lúc phát sinh tin; loại tài khoản không hạn chế |
| `AUCTIONS` | Auctions | Chủ phiên, tài khoản đã bid, người follow; người thắng/người nhận SCO và chủ phiên nhận thêm thông báo offer riêng |
| `PRODUCTS` | Products | Chủ favorite hoặc subscription sản phẩm; một người chỉ nhận một bản cho cùng sự kiện dù dùng cả hai |
| `GRADING` | Grading | Chủ hồ sơ GradeSubmit, loại actual actor; sự kiện milestone, inspection, owner action và quan sát công khai |
| `ACCOUNT` | Account & operations | Người gửi hồ sơ seller/chủ shop; admin có quyền `stores.review_sellerapplication` nhận hồ sơ cần duyệt |

Danh mục có cả nhóm chưa có thông báo. API danh mục cần đăng nhập vì số lượng và tùy chọn là dữ liệu riêng.
Muốn thêm nhóm mới cần cập nhật `models.CATEGORIES`, migration choices, producer, test và tài liệu; không
nhận category/kind/recipient tùy ý qua public mutation. Các nguồn khác có thể dùng `services.emit` với mã nhóm đã xác định.

## Quyền và luồng theo vai trò

- **Customer:** đơn của mình, shop đã follow, các phiên đã bid/follow, favorite/follow sản phẩm, kết quả hồ sơ seller của mình.
- **Seller:** các cập nhật như một thành viên; thêm đơn thuộc shop mình, trạng thái shop, phiên tự tổ chức và offer thanh toán/SCO;
  có thể đăng/rút tin **của shop mình** khi quyền và trạng thái shop cho phép.
- **Admin:** hộp thư cá nhân và follow như các tài khoản khác; nhận thêm hồ sơ seller cần duyệt khi có permission đúng.
  Vai trò ADMIN không biến inbox thành quyền đọc thông báo, contact hoặc đơn riêng của tài khoản khác.

API không có tham số `userId` để chọn người nhận/hộp thư khác. Link trong thông báo không cấp quyền:
backend của màn hình đích luôn kiểm tra lại quyền hiện tại. Body chỉ có thông tin tối thiểu; không sao chép
địa chỉ, email, số điện thoại, bank/evidence, legal declaration, internal note hoặc danh tính người bid.
Thông báo chuẩn bị/giao hàng và inquiry seller chỉ gửi customer + seller của slice liên quan; không gửi nội dung
riêng của shop này tới seller khác trong đơn nhiều shop.

## Nguồn phát sinh

| Sự kiện nguồn | Thông báo / điều kiện |
|---|---|
| `OrderPlacement` đổi state hoặc trạng thái native đã quan sát | `ORDER_STATUS_CHANGED`; refresh cùng nội dung không phát lại |
| `OrderSellerEntitlement` mới | `SELLER_ORDER_ASSIGNED` cho seller đúng shop |
| `SellerOrderWorkEvent` đổi status | `ORDER_PREPARATION_CHANGED`; bỏ qua refresh chỉ đổi snapshot nhưng giữ status |
| `DemoShipmentEvent` | `SHIPMENT_STATUS_CHANGED`; chỉ mô tả record và source, không giả xác nhận carrier |
| `OrderCancellationEvent`, `OrderGovernanceEvent` | `ORDER_REVIEW_UPDATED`; giữ phạm vi customer/seller slice |
| `StoreNews` công bố | `STORE_NEWS_PUBLISHED` tới shop followers; body thông báo không sao chép nội dung tin |
| Marketplace auction tạo/bid/đóng/settlement | `AUCTION_CREATED`, `AUCTION_BID`, `AUCTION_CLOSED` và action tương ứng; actor vừa thực hiện không nhận broad echo của chính action đó |
| Offer của auction | `AUCTION_OFFER_OFFERED`, `PAYMENT_DUE`, `DECLINED`, `EXPIRED`, `FAILED`, `PAID_SIMULATED`, `DEADLINE_PASSED` sau prefix `AUCTION_OFFER_` |
| Auction bắt đầu theo lịch | `AUCTION_STARTED`; một lần cho phiên, không phụ thuộc số lượt bid |
| Auction preview đổi revision/status | `AUCTION_PREVIEW_UPDATED` tới follower; preview vẫn tách khỏi phiên có bid |
| Public product thay đổi sau baseline | `PRODUCT_UPDATED` hoặc `PRODUCT_UNAVAILABLE`; so sánh giá/thông tin/media/availability công khai |
| Seller application / shop status audit | `SELLER_APPLICATION_UPDATED`, `STORE_STATUS_CHANGED` |

Thanh toán auction vẫn **mô phỏng** theo [Marketplace auctions](MARKETPLACE_AUCTIONS.md). Thông báo không
biến `PAID_SIMULATED` thành tiền thật hoặc tạo order Saleor. SKU/giá/tồn thay đổi trực tiếp ở Saleor chỉ
được biết khi lượt đọc công khai tiếp theo quan sát thấy; API catalog hiện không cung cấp đầy đủ inventory,
nên không hứa thông báo chính xác từng mức tồn kho. Lỗi provider không được coi là sản phẩm ngừng bán.

## Theo dõi và tin shop

1. Trang shop → **Follow shop**. Seller → **Notifications → Publish shop news** để viết tin công khai.
2. Trang sản phẩm → favorite hoặc **Follow product updates**. Favorite tự tham gia nhận nhóm PRODUCTS;
   explicit follow hoạt động độc lập với favorite. Muốn dừng mọi cập nhật của sản phẩm phải bỏ cả hai hoặc mute PRODUCTS.
3. Chi tiết auction → **Follow auction**. Tài khoản đã bid vẫn nhận các cập nhật tham gia dù bỏ follow;
   mute AUCTIONS nếu muốn tắt toàn bộ nhóm. Việc bỏ follow không rút bid hoặc hủy nghĩa vụ.
4. Notification center → **Following** để lọc STORE/PRODUCT/AUCTION/PREVIEW và bỏ theo dõi.
5. Preview follow cũ được sao chép sang subscription bằng migration; thay đổi qua API follow cũ tiếp tục
   đồng bộ. Unfollow PREVIEW ở trung tâm cũng rút follow legacy, không để hai nguồn tự bật lại nhau.

Subscription mới được kiểm tra subject hiện đang công khai/có thể truy cập. Unfollow vẫn cho phép dọn
subscription đã có dù subject không còn công khai. Giới hạn 1.000 explicit subscriptions/account.
Follow sau khi sự kiện đã phát sinh không nhận lại lịch sử; bỏ follow trước lúc worker giao tin sẽ bỏ qua sự kiện đang chờ
(trừ cập nhật có quan hệ độc lập như favorite/bid/ownership). Thông báo đã giao giữ nguyên sau khi unfollow.

Tin shop có title 1–200 ký tự và body 1–5.000 ký tự, tối đa 20 tin/account trong 24 giờ. Seller phải sở hữu
shop đang hoạt động và không bị suspended. News public được đọc qua `storeNews`; UI hiển thị plain text,
không chạy HTML do người đăng nhập. Rút tin chỉ ẩn khỏi bảng tin công khai, không tự xóa lịch sử thông báo.
`clientReference` UUID ràng buộc author + title/body; replay đúng input trả record hiện có, không phát tin trùng;
đổi input với UUID cũ bị CONFLICT. Replay tin đã rút không công bố lại.

## API

Các operation, field selection và scalar đầy đủ ở [query reference](../GRAPHQL_QUERY_REFERENCE.md),
[mutation reference](../GRAPHQL_MUTATION_REFERENCE.md) và [SDL](../graphql/schema.graphql).

| Query | Nội dung và bộ lọc |
|---|---|
| `notificationCategories` | Catalog chuẩn với `id,label,description,totalCount,unreadCount,enabled` của caller |
| `myNotificationSummary` | `unreadCount`, `latestId`, catalog kèm count; dùng cho badge |
| `myNotifications(category, unreadOnly, sort, after, first)` | Inbox chủ tài khoản; `NEWEST`, `OLDEST`, `UNREAD_FIRST`; mặc định 20, tối đa 50 mục/trang |
| `myNotificationSubscriptions(kind, beforeId, first)` | Các follow của caller, cursor id và tối đa 50 mục/trang |
| `isNotificationFollowed(kind, objectId)` | Trạng thái follow riêng của caller |
| `storeNews(storeId, beforeId, first)` | Tin công khai của shop còn public; không cần đăng nhập |

Notification có `id,category,kind,title,body,target,createdAt,readAt`. `createdAt` là lúc phát sinh event;
sort theo thời gian này và id ổn định, không theo thời gian worker giao tin. Cursor inbox được ký, hết hạn
sau 24 giờ và gắn owner + category/unread/sort; không dùng lại cursor cho bộ lọc hoặc tài khoản khác.
Đổi trạng thái đọc có thể đổi vị trí ở UNREAD_FIRST; UI quay về trang đầu sau thao tác đọc.

| Mutation | Input và quy tắc |
|---|---|
| `markNotificationRead(id, read)` | Đọc/chưa đọc một notification thuộc caller; lặp read không đổi timestamp đã đọc |
| `markNotificationsRead(upToId, category)` | Đọc các mục tới snapshot id; category tùy chọn; bản tin tới sau cutoff giữ chưa đọc |
| `setNotificationPreference(category, enabled)` | Bật/tắt delivery của nhóm; không xóa lịch sử đã giao |
| `setNotificationSubscription(kind, objectId, followed)` | Follow/unfollow STORE, PRODUCT, AUCTION, PREVIEW; không thay đổi favorite hoặc bid |
| `publishMyStoreNews(title, body, clientReference)` | Chỉ shop của caller; trả `{ok,changed,news,errors}`, news có id/published để reconcile |
| `withdrawMyStoreNews(id)` | Chỉ author vẫn sở hữu shop; idempotent |

Mutation thông thường dùng Result `ok/errors/warnings`; API không cho client tự tạo notification/recipient.
Giao thức dùng session/CSRF hiện có. Các mã lỗi tiêu biểu: AUTH_REQUIRED, AUTH_FORBIDDEN, NOT_FOUND,
VALIDATION_INVALID, CONFLICT, RATE_LIMITED, FEATURE_DISABLED và lỗi provider khi kiểm tra public subject.

Ví dụ:

```graphql
query Inbox {
  notificationCategories { id label unreadCount enabled }
  myNotifications(category: "AUCTIONS", unreadOnly: true, sort: NEWEST, first: 20) {
    items { id category kind title body target createdAt readAt }
    hasNextPage
    endCursor
    latestId
  }
}
```

## Outbox, lịch chạy và bảo trì

`NotificationEvent` được ghi trong cùng transaction của luồng nghiệp vụ. Worker fanout từng chunk và lưu
`recipientAfter`; ràng buộc `(user,event)` bảo vệ replay. Transaction rollback không để lại event hoặc inbox
mồ côi. `deliveredAt` chỉ được ghi khi đã quét hết audience hiện còn đủ điều kiện. Không dựa vào một callback
broker sau commit để giữ bằng chứng sự kiện; broker ngắt không làm mất outbox đã commit.

| Tác vụ / queue `cxtra` | Lịch mặc định | Phạm vi mỗi lượt |
|---|---|---|
| `deliver_notifications` | 10 giây | 20 chunk, tối đa 100 recipient/chunk; tiếp tục checkpoint nếu audience lớn |
| `advance_notification_auctions` | 30 giây | Tối đa 100 auction đang mở/chờ settlement, vòng quét UUID; bắt đầu/đóng/offer hết hạn/deadline |
| `observe_notification_orders` | 5 phút | 10 order đã có native binding; gọi read refresh hiện có, không tạo order/payment |
| `observe_notification_products` | 5 phút | 10 product từ UNION favorite/follow; query công khai, baseline đầu không tạo lịch sử giả |
| `prune_notifications` | 04:30 theo timezone Celery đã cấu hình | Xóa event đã giao quá 90 ngày và inbox liên quan; giữ pending outbox, dọn observation không còn người theo dõi |

Tác vụ quét có DB lease 10 phút và cursor để tránh các beat trùng chạy cùng một lượt hoặc chỉ quét mãi 10
record đầu. Với lượng dữ liệu lớn, độ trễ là một hoặc nhiều vòng quét, **không phải SLA realtime**. Bản này dùng
polling; chưa có Saleor webhook/push transport. Notification preferences được kiểm ở lúc giao tin.
Theo dõi lỗi worker và Saleor; không diễn giải một lượt quét thất bại thành thay đổi nghiệp vụ.

Chạy một lượt thủ công khi worker/beat chưa chạy:

```powershell
.\scripts\devctl.cmd notifications-process
.\scripts\devctl.cmd notifications-process --observe
```

Bash tương ứng: `bash scripts/devctl.sh notifications-process [--observe]`.
`--observe` bổ sung read-only polling nguồn; lệnh không tạo account/product/tiền hoặc đặt đơn. Lệnh có thể
xác định kết quả auction đã hết giờ theo quy tắc hiện có và tạo/cập nhật record thông báo. Trực tiếp bằng Django:
`python manage.py notifications_process [--observe]`.

## Cập nhật và vận hành

Giữ `.env`, `.env.fuzcake`, database và volume; cập nhật cùng gói source/config/script.
Chạy `devctl init` để thêm `POLICY_NOTIFICATIONS_ENABLED=true`, `devctl up` để rebuild/migrate và khởi động
api/worker/beat, rồi `devctl frontend-builtin` để rebuild giao diện. Hoặc dùng `builtin-setup` cho toàn
quy trình tích hợp. Không chỉ rebuild frontend vì API/tables mới và Celery schedule đều nằm ở backend.

Cờ notifications tắt thì API inbox/subscription/news bị khóa và không tạo outbox mới. Retention vẫn có thể
chạy để dọn lịch sử cũ. Record/subscription hiện có không bị reset; đổi cờ cần nạp lại backend/worker/beat.
Migration không dựng lại notification cho mọi sự kiện lịch sử. Existing favorites có baseline ở lần quan sát đầu.

Trong UI: chuông header → Notification center; chọn category, Unread only và thứ tự; mở nguồn hoặc Mark read/
Mark unread. Mark all/category dùng snapshot bound của feed. Badge và inbox polling 15 giây khi tab hiển thị,
refresh khi focus/visibility trở lại và sau mutation; giữ nội dung trong lúc tải. Không full-page reload.

## Đề nghị đổi đơn vị vận chuyển

[CARRIER_CHANGES](CARRIER_CHANGES.md) ghi sự kiện cùng transaction với đề nghị/quyết định. Người mua nhận đề nghị mới hoặc việc người bán rút; người bán còn sở hữu shop nhận kết quả người mua trả lời. Không phát cho follower/shop khác hoặc gửi lại cho người vừa thao tác. Nội dung chỉ hướng dẫn mở đơn xem điều kiện, không sao chép lý do hoặc dữ liệu riêng. Tùy chọn ORDERS và worker giao inbox tiếp tục được áp dụng; nonce gửi lại không tạo thông báo thứ hai.

## Điều phối fuzcake Delivery

fuzcake Delivery ghi sự kiện ORDERS khi tạo/hủy lịch, đổi hãng, cập nhật và correction. Buyer/seller đúng scope nhận thông tin; người có quyền manage_fuzcake_delivery nhận lịch mới để điều phối; loại actor và tôn trọng preference. Không sao chép địa chỉ/ghi chú; không phát đôi shipment/preparation cho cùng sự kiện. Xem [hợp đồng courier](FUZCAKE_DELIVERY.md).

## Đánh giá sản phẩm sau mua

[Product review](PRODUCT_REVIEWS.md) ghi outbox ORDERS cùng transaction khi tạo, phản hồi hoặc thay hiển thị. Chỉ buyer/seller còn đúng scope nhận tin, loại actor và tôn trọng preference; không đưa body, reason, receipt hoặc contact vào thông báo.

## Mua hàng bằng credit fuzcake

WalletPaymentEvent ghi ORDERS outbox cùng trạng thái credit, đúng buyer/seller lịch sử hiện còn sở hữu shop, không body balance/contact. RESERVED/VOIDED không broadcast ý định mua cho seller. Worker auto có actor hệ thống rõ; receipt muộn chỉ báo nhận hàng, không báo chuyển tiền lần nữa. Xem [WALLET_ORDER_PAYMENTS](WALLET_ORDER_PAYMENTS.md).


## Thông báo tin nhắn riêng

Category MESSAGES có preference riêng cho tin mới trong [DIRECT_MESSAGES](DIRECT_MESSAGES.md). Outbox chỉ có lời nhắc chung và link hội thoại, không có body/tệp/filename/contact; chỉ SEND phát sự kiện, replay và thao tác đọc/sửa/gỡ/chặn không gửi lại. Admin không được đọc chat từ link nếu không là thành viên.

## GradeSubmit outbox

Sự kiện GradeSubmit tạo category GRADING, kind GRADESUBMIT_<event kind> trong transaction nghiệp vụ, key theo journey/revision. Body tối thiểu không mang internal note/evidence hoặc PII; target /grading. Dispatch áp dụng preference/dedupe/retention hiện có, không gửi email/SMS hoặc tạo activity. Không backfill các quan sát chưa xảy ra. [GRADESUBMIT](GRADESUBMIT.md) mô tả quyền đọc và private retention độc lập.

[Điều hướng tài liệu](../../NAVIGATION.md)

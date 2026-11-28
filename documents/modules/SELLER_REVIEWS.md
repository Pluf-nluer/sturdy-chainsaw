[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Receipt-confirmed seller reviews and reputation

`apps.catalog.reviews` cung cấp đánh giá người bán sau giao dịch, thống kê uy tín và phản hồi của chủ gian hàng. Đánh giá gắn với một order/store đã chứng minh bằng dữ liệu server; không phải bình luận sản phẩm, chat, xác thực định danh hoặc hoạt động thu thập ngầm. Luồng này không gọi payment/carrier, đổi order, tồn kho, tiền hoặc tạo activity.

## Bằng chứng và quyền đánh giá

Trước native create, OrderPlacement giữ `seller_snapshot` private theo ManagedProduct/Store, gồm product/variant ID, store/seller ID và quantity. Sau khi native order đã khớp checkout/channel, backend đối chiếu đúng product/variant/quantity để tạo OrderSellerEntitlement. Các native query dùng [SDL Saleor 3.23.44](../../backend/apps/catalog/tests/fixtures/saleor-3.23.44.graphql); variant null/xóa/sai mapping không được đoán theo SKU hoặc tên. Capture không phụ thuộc cổng review để đơn mới có thể sử dụng khi tính năng được bật sau đó.

Để review, caller active phải sở hữu local order CREATED/CREATED_REVIEW_REQUIRED, có entitlement đúng store/seller và có OrderReceiptConfirmation từ [ORDER_DELIVERY](ORDER_DELIVERY.md). Mỗi order/store chỉ có một review. Không cho self-review, order của người khác hoặc tái gán seller theo catalog hiện tại. Đơn cũ không có seller_snapshot **không được backfill suy đoán**; sản phẩm native không thuộc ManagedProduct không được gán seller tùy ý.

`verifiedPurchase=true` nghĩa đúng server-bound order/store và customer đã chủ động xác nhận nhận hàng sau native fulfillment guard. Không có nghĩa đã thu COD, đã xác minh KYC, chứng minh hãng vận chuyển giao thực tế hoặc đảm bảo chất lượng hàng. Demo shipment DELIVERED/VNPAY sandbox SUCCEEDED không thay customer receipt. Receipt là assertion lịch sử bất biến; thay đổi/hoàn tiền native về sau không tự xóa trải nghiệm đánh giá đã được ghi nhận.

Review bắt đầu PENDING, phản hồi seller cũng PENDING. Chỉ admin active có role ADMIN và permission riêng `catalog.moderate_seller_reviews` được công bố/ẩn. Không tự cấp quyền theo role/is_staff; cấm author, store owner và seller gốc tự kiểm duyệt đánh giá của mình. Quyền comment/report hiện có không thay thế quyền review này.

## API đọc

| Query | Input | Phạm vi và kết quả |
| --- | --- | --- |
| `myReviewableStores` | `orderId: ID!` req | Owner; list storeId/storeName/alreadyReviewed; chưa có receipt trả [] |
| `mySellerReviews` | first/beforeId opt | Owner, gồm pending/hidden/withdrawn; orderId chỉ trả cho author |
| `myStoreReviews` | first/beforeId opt | SELLER của store active, chỉ các parent review PUBLISHED; có phản hồi riêng của seller kể cả pending |
| `sellerReviews` | storeSlug: String! req; first/beforeId opt | Công khai/anonymous, chỉ review PUBLISHED với author active, store active/không suspended/owner active |
| `sellerReputation` | storeSlug: String! req | Thống kê cùng phạm vi công khai |
| `adminSellerReviews` | status: String opt-def PENDING; first/beforeId opt | Moderator có permission; queue theo trạng thái parent **hoặc reply** để không bỏ sót pending response |

ID local dương signed-64-bit; slug 1..180; không nhận owner/native IDs. first bỏ qua/null dùng page_size, 1..page_size; beforeId bỏ qua/null bắt đầu trang mới nhất, nếu có phải ID hợp lệ. Các page trả items/hasNextPage/endId, thứ tự id giảm; endId=null nếu trống. status queue nhận PENDING/PUBLISHED/HIDDEN/WITHDRAWN, null không hợp lệ. Store tạm nghỉ/đình chỉ/owner inactive không có public review/reputation; NOT_FOUND không tiết lộ dữ liệu ẩn. Author vẫn có thể đọc/rút nội dung của mình khi store ẩn.

Public review trả id/storeId, orderId=null, buyerLabel="Verified customer", verifiedPurchase/source, stars/body/status/revision, reply nullable và createdAt/updatedAt. Không trả customer username, user ID, email, địa chỉ, native capability hoặc contacts. Author xem private review của mình mới có orderId; seller/moderator không cần order ID để đọc nội dung. source=RECEIPT_CONFIRMED_ORDER. stars nullable chỉ khi WITHDRAWN; body có thể rỗng. Reply trả id/body/status/createdAt khi đã PUBLISHED hoặc caller là reply actor/moderator. Customer không xem pending response của seller.

Reputation trả reviewCount, averageStars nullable, distribution đủ 5 bucket {stars,count}, storeId và source=PUBLISHED_RECEIPT_CONFIRMED_REVIEWS. Chưa có review công khai: count=0, averageStars=null, không giả điểm 0. Trung bình tính từ tất cả rating trong phạm vi, Decimal làm tròn half-up 2 chữ số; chỉ dùng review đã publish, không cộng pending/hidden/withdrawn/inactive-author. Không dự đoán uy tín ngoài dữ liệu này.

## API ghi

Mọi mutation cần session/CSRF, cổng seller_reviews bật, clientReference UUID giữ nguyên khi retry và trả `ok`, `changed`, `review`, `errors`. Các input req không có mặc định/null; input opt-def mô tả dưới đây.

| Mutation | Input req | Input opt-def |
| --- | --- | --- |
| `createMySellerReview` | orderId: ID!, storeId: ID!, clientReference: UUID!, stars: Int! (1..5) | body: String, bỏ qua `""`, null sai; tối đa body_max_length |
| `replyToMyStoreReview` | id: ID!, clientReference: UUID!, expectedRevision: Int!, body: String! | Không có; body trim phải có nội dung, tối đa body_max_length |
| `adminModerateSellerReview` | id: ID!, clientReference: UUID!, expectedRevision: Int!, target: String!, status: String!, reason: String! | Không có |
| `withdrawMySellerReview` | id: ID!, clientReference: UUID!, expectedRevision: Int! | Không có |

Text trim/NFC/chuẩn hóa CRLF, không HTML rendering, cấm controls/surrogates ngoại trừ newline/tab. Không nhận body=null, field không khai báo hoặc stars ngoài 1..5. Empty body hợp lệ khi customer chỉ chấm sao. expectedRevision là số nguyên dương, đúng review revision hiện tại; parent revision dùng chung cho reply/moderation/withdraw để phát hiện thao tác xen kẽ.

Seller phải role SELLER, đúng owner store đang active và parent PUBLISHED. Chỉ một phản hồi, không sửa nội dung hoặc mở chat thread. Role/store/gate được kiểm tra lại cả khi replay. Public reply chưa tự công bố khi seller gửi; moderator duyệt target=REPLY riêng. Parent bị ẩn thì toàn bộ response cũng không có trong public list.

Moderation target REVIEW hoặc REPLY, status PUBLISHED hoặc HIDDEN. PUBLISHED cần reason CONTENT_APPROVED; HIDDEN cần SPAM/ABUSE/PERSONAL_DATA/OFF_TOPIC/OTHER. Cho phép pending/hidden → published, published/pending → hidden; không lặp cùng state bằng nonce mới. Không duyệt reply khi parent chưa PUBLISHED. Audit lưu actor/kind/reason/revision/timestamp, không copy text/contact/order. Khi cần xử lý nội dung nghi vấn, moderator dùng queue và HIDDEN; module này chưa tích hợp target review vào hệ thống báo cáo vi phạm của người dùng.

## Rút nội dung, retry và giới hạn

Author có thể rút review bằng revision hiện tại. Body bị xóa, status WITHDRAWN, public stars/reply không hiển thị; text reply cũng bị xóa và chuyển WITHDRAWN. Rating số và digest giữ riêng trong database để audit/chống đánh giá lại, không còn trong public statistics. Không có API sửa/khôi phục review đã rút. Moderator không publish lại tombstone. Bản sao đã đọc trước đó không thể thu hồi.

Một UUID dùng cho một operation/payload của actor. Cùng nonce/payload retry trả projection hiện tại với changed=false; không phục hồi nội dung gốc hoặc revision cũ. Dùng nonce khác để tạo review thứ hai cùng order/store, reply thứ hai, hoặc thay payload của nonce cũ bị CONFLICT. Trạng thái ẩn/rút về sau không bị replay ghi đè. Current auth/feature và input validation vẫn áp dụng; không yêu cầu expectedRevision cũ khớp khi replay đã commit.

User lock + order/review lock serialize writes local. Unique entitlement/reply/nonce/revision constraints bảo vệ dữ liệu; review/reply/status/revision và audit event commit cùng transaction. Lỗi audit rollback cả thay đổi. max_updates giới hạn tổng revision; withdrawal vẫn được phép khi chạm quota để xóa nội dung. Không ghi activity hay gửi thông báo bên ngoài ngầm. SQLite/adapter tests không chứng minh PostgreSQL row-lock concurrency hoặc native CAS.

## Ví dụ

```graphql
query {
  myReviewableStores(orderId: "12") { storeId storeName alreadyReviewed }
}
```

```graphql
mutation {
  createMySellerReview(
    orderId: "12", storeId: "3"
    clientReference: "07470a76-0c99-4aa9-b565-0f96ef0f9026"
    stars: 5, body: "Accurate description and careful packaging."
  ) {
    ok changed review { id status revision }
    errors { code field message }
  }
}
```

```graphql
mutation {
  adminModerateSellerReview(
    id: "7", expectedRevision: 1
    clientReference: "59cc490b-5022-443d-b387-5fd02da405af"
    target: "REVIEW", status: "PUBLISHED", reason: "CONTENT_APPROVED"
  ) { ok changed review { id status revision } errors { code field message } }
}
```

```graphql
query {
  sellerReputation(storeSlug: "example-store") {
    reviewCount averageStars distribution { stars count }
  }
  sellerReviews(storeSlug: "example-store", first: 10) {
    items { id buyerLabel stars body reply { body } }
    hasNextPage endId
  }
}
```

## Cấu hình và triển khai

`.env.template` → `backend/config/modules/seller_reviews.toml` → validated policy/publicConfig.sellerReviews. Biến policy bắt buộc tồn tại, không rỗng/null; không cho client override. `devctl init` merge biến mới, giữ secrets/data; `devctl up` áp dụng commerce 0005 và catalog 0003/0004 theo dependency graph. Đơn cũ seller_snapshot=[] và không tự có entitlement. Quyền moderator được tạo bởi migration/post_migrate, không tự gán cho account cũ.

| Biến POLICY_SELLER_REVIEWS_* | Mặc định template | Giới hạn |
| --- | --- | --- |
| ENABLED | true | boolean; không tự publish pending content |
| BODY_MAX_LENGTH | 1000 | 1..3000 |
| PAGE_SIZE | 20 | 1..100, cũng là trần first |
| MAX_UPDATES | 30 | 2..100 revision/review, withdrawal được vượt trần một lần |

History order phải bật cho myReviewableStores/create; public reputation và private review history không phụ thuộc cổng checkout hay native API đang online. Các bản ghi giữ cùng order/store đến khi author rút text; không có job tự xóa public review hoặc audit. Không xóa dữ liệu để tạo lại nhiều rating cho cùng transaction.

REVIEW_INELIGIBLE: thiếu native-proven entitlement/receipt, self-review hoặc mapping seller không còn phù hợp. REVIEW_STATE: trạng thái không cho reply/moderation/withdraw. REVIEW_UPDATE_LIMIT: hết quota; withdrawal vẫn được phép. CONFLICT: nonce/revision/duplicate review/reply. Các lỗi auth/not-found/input/gate theo registry chung. Native mapping không chứng minh được chỉ làm thiếu quyền rating, không tự khẳng định order creation thất bại hoặc cho phép đặt đơn trùng.

## Đánh giá sản phẩm sau mua

[Đánh giá sản phẩm](PRODUCT_REVIEWS.md) độc lập với rating gian hàng ở tài liệu này. Một đơn có thể có các review sản phẩm riêng; seller reply và permission quản trị của hai loại không thay thế nhau.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

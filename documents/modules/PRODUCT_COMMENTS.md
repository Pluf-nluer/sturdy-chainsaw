[🧭 Điều hướng](../../NAVIGATION.md)

# Product comments and seller replies

Module conversations cung cấp bình luận công khai trên sản phẩm (F090), seller trả lời bình luận thuộc sản phẩm gian hàng của mình (F092) và admin có quyền kiểm duyệt duyệt/ẩn/xóa nội dung (F096). Đây là trao đổi về sản phẩm; không phải đánh giá sau giao dịch, chat riêng hoặc thu thập hoạt động người dùng. Báo cáo vi phạm bình luận công khai nằm ở module [VIOLATION_REPORTS](VIOLATION_REPORTS.md), với permission và vòng đời hồ sơ riêng. Không tạo email, push notification, WebSocket hoặc RabbitMQ khi đăng nội dung.

## Cấu hình và dữ liệu

`backend/config/modules/comments.toml` ánh xạ các biến sau; client không thể hạ giới hạn server.

| Biến | Kiểu / mức | Default / giới hạn |
|---|---|---|
| POLICY_COMMENTS_ENABLED | Boolean / def | true; bật đọc công khai và đăng mới |
| POLICY_COMMENTS_MODERATION_REQUIRED | Boolean / def | true; bình luận và seller reply mới có trạng thái PENDING |
| POLICY_COMMENTS_BODY_MAX_LENGTH | Int / def | 2000; từ 1 đến 5000 code point |
| POLICY_COMMENTS_POSTS_PER_WINDOW | Int / def | 10; từ 1 đến 100 bản ghi mới đã commit mỗi user/window |
| POLICY_COMMENTS_WINDOW_SECONDS | Int / def | 60; từ 1 đến 86400 giây |
| POLICY_COMMENTS_AUDIT_RETENTION_DAYS | Int / def | 365; từ 1 đến 3650 ngày, áp dụng decision history |

Phân trang dùng POLICY_CATALOG_DEFAULT_PAGE_SIZE và POLICY_CATALOG_MAX_PAGE_SIZE (tối đa 100), cùng các API catalog hiện có. `publicConfig.productComments` công khai enabled, moderationRequired, bodyMaxLength, postsPerWindow và windowSeconds để hướng dẫn giao diện. Không phải quyền thay đổi policy. Tắt cờ không đổi trạng thái nội dung đã lưu; owner vẫn xem/xóa nội dung của mình và admin vẫn đọc/ẩn/xóa được. Publish và đăng mới bị chặn khi tắt.

ProductComment lưu local ManagedProduct, author, parent tùy chọn, clientReference UUID, body plain text, status, revision và thời gian. Status cố định: PENDING, PUBLISHED, HIDDEN, DELETED. Revision bắt đầu 1; tăng khi quyết định làm đổi trạng thái. Parent chỉ có thể là root của cùng sản phẩm; không hỗ trợ reply nhiều tầng. Unique(author, clientReference) chống tạo trùng khi client gửi lại.

Body phải không rỗng sau trim, được chuẩn hóa CRLF/CR thành LF và Unicode NFC. Cả input thô và kết quả chuẩn hóa phải không vượt bodyMaxLength. Chấp nhận Unicode/emoji; từ chối control character, ngoại trừ newline/tab. Không parse HTML, Markdown hoặc fetch URL trong body. Client phải hiển thị bằng plain text/escape phù hợp, không gán body vào HTML thực thi. Không có ảnh đính kèm trong API này.

## Quyền và điều kiện sản phẩm

| Thao tác | Quyền |
|---|---|
| productComments | Công khai; chỉ nội dung PUBLISHED có author active, trong sản phẩm/store đang hiển thị |
| postProductComment không parentId | User đang đăng nhập và active; không yêu cầu đã mua hàng vì đây không phải rating |
| postProductComment có parentId | Owner hiện tại của Store, role SELLER; admin sở hữu Store cần quyền quản lý sản phẩm như store API |
| myProductComments / deleteMyProductComment | Chỉ author hiện tại; không truyền author/userId để chọn người khác |
| adminProductComments / productCommentHistory / moderateProductComment | User active, role ADMIN và conversations.moderate_product_comments |

Role ADMIN, staff flag hoặc quyền catalog.manage_all_products riêng lẻ không thay thế permission kiểm duyệt. Ngược lại, admin kiểm duyệt không được trả lời thay seller của shop khác. Admin local do bootstrap tạo là superuser nên có permission theo Django. Với nhân sự khác, operator cấp quyền qua ORM/group:

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
moderator = User.objects.get(username="comment_moderator")
assert moderator.is_active and moderator.role == "ADMIN"
moderator.user_permissions.add(Permission.objects.get(
    content_type__app_label="conversations", codename="moderate_product_comments"
))
```

ProductId là Saleor product ID, không phải UUID ManagedProduct. Cần có ownership record READY, desiredPublished=true, Store active/không suspended và owner active. Ngoài kiểm tra local, mỗi lần đọc công khai/đăng mới/publish còn xác nhận product đang visible qua public Saleor query trong SALEOR_CHANNEL, không gửi app token. Native product chưa có ownership mapping không hỗ trợ discussion và trả COMMENT_PRODUCT_UNAVAILABLE.

Store tạm ẩn, bị suspended, owner bị khóa, product bị unpublish/xóa hoặc local sync chưa READY thì public discussion không được trả. Lỗi kết nối Saleor được báo rõ, không giả trang rỗng. Nội dung riêng của author và queue admin không cần gọi Saleor, nên vẫn có thể xóa/ẩn khi upstream gián đoạn. Author bị khóa thì nội dung của họ không xuất hiện công khai; mở khóa có thể làm nội dung PUBLISHED hiện lại. Muốn giữ ẩn phải dùng quyết định HIDDEN/DELETED riêng.

Seller reply được kiểm tra owner tại lúc gửi. Reassign sản phẩm không chuyển quyền tác giả: seller cũ không gửi reply mới cho sản phẩm đó, seller mới được gửi. Reply cũ là nội dung lịch sử đã gửi của tác giả ban đầu; sellerReply đánh dấu loại reply, không phải badge xác minh hay xác nhận giao dịch.

## Đăng và đọc

| API / input | Kiểu | Mức | Quy tắc |
|---|---|---|---|
| postProductComment.productId | ID | req | Saleor ID không rỗng, tối đa 255 ký tự |
| postProductComment.body | String | req | Plain text theo quy tắc trên; không null |
| postProductComment.clientReference | UUID | req | UUID mới cho một nội dung mới; giữ nguyên khi retry |
| postProductComment.parentId | ID | opt | Bỏ qua/null để tạo root; cung cấp để tạo seller reply cho root PUBLISHED |
| productComments.productId | ID | req | Sản phẩm cần xem |
| productComments.parentId | ID | opt | Bỏ qua/null lấy roots; cung cấp lấy replies của root PUBLISHED cùng product |
| productComments.first | Int | opt/def | Page size cấu hình; null như bỏ qua |
| productComments.afterId | ID | opt | Keyset tăng dần theo id; null như bỏ qua |
| myProductComments.first / beforeId | Int / ID | opt | Author riêng; keyset giảm dần theo id |
| adminProductComments.first / beforeId | Int / ID | opt | Queue giảm dần theo id |
| adminProductComments.status | String | opt | Lọc một trong PENDING/PUBLISHED/HIDDEN/DELETED; thiếu/null lấy tất cả |
| adminProductComments.productId | ID | opt | Lọc Saleor ID; thiếu/null không lọc |

Comment ID/cursor là số nguyên ASCII dương trong phạm vi signed 64 bit. Không chấp nhận parent khác sản phẩm, pending/hidden/deleted, reply làm parent hoặc root có author inactive. Client không truyền status/author/store vào thao tác đăng. Thay moderationRequired chỉ ảnh hưởng bản ghi mới, không tự duyệt các bản ghi PENDING cũ.

```graphql
mutation {
  postProductComment(
    productId:"UHJvZHVjdDox"
    body:"Can you confirm the card language?"
    clientReference:"e73dbf98-aab1-4e98-9b3c-fc5eaabafeb1"
  ) {
    ok changed comment { id body status revision } errors { code field message }
  }
}
```

ID trên là ví dụ; lấy productId thực từ products/storeProducts. `ok=true` nghĩa là đã lưu, **không đồng nghĩa đã công khai**. Với default, status=PENDING, chỉ author và admin thấy. Cùng author/clientReference/product/parent/body đã chuẩn hóa trả lại bản ghi cũ, changed=false và không tiêu quota, kể cả khi sản phẩm không còn visible. Đổi payload nhưng dùng lại reference trả CONFLICT; reference của nội dung DELETED trả COMMENT_REMOVED, không tạo lại body. Không retry với UUID mới chỉ để bỏ qua lỗi mạng.

Seller trả lời bằng mutation trên với parentId là root công khai; reply mặc định cũng PENDING. Customer tiếp tục trao đổi bằng một root mới; API không phải hội thoại nhiều tầng.

```graphql
query {
  publicConfig { productComments { enabled moderationRequired bodyMaxLength } }
  productComments(productId:"UHJvZHVjdDox",first:20) {
    comments { id body authorLabel sellerReply status revision createdAt updatedAt }
    hasNextPage endId
  }
}
```

Khi đã đăng nhập, gọi riêng `myProductComments(first:20)` để xem `comments { id productId parentId body status revision }`, hasNextPage và endId của chính mình.

Gọi productComments với parentId=root.id để lấy replies. Các trang trả comments, hasNextPage, endId, không total count. Cursor không phải snapshot; nội dung có thể được duyệt/ẩn giữa các lần đọc. Public response không tự đưa nội dung pending/hidden vào trang.

Comment projection gồm id, productId, parentId, body, authorLabel (displayName hiện tại), sellerReply, status, revision, createdAt, updatedAt. Body null khi DELETED; parentId null cho root. Không trả email, phone, username, authorId, credential, clientReference hoặc lý do kiểm duyệt. AuthorLabel được công khai cùng nội dung người dùng chủ động đăng; không coi comment là nhận xét ẩn danh. Query admin dùng cùng projection tối thiểu.

| Field trong comment | Kiểu / nullable | Nguồn / ý nghĩa |
|---|---|---|
| id / productId | ID! | ID comment local / ID product Saleor |
| parentId | ID, nullable | null cho root; ID root cho seller reply |
| body | String, nullable | Plain text; null khi DELETED |
| authorLabel | String! | displayName hiện tại; "Unavailable account" ở private view khi author inactive |
| sellerReply | Boolean! | Server xác định từ parent; client không ghi được |
| status | String! | PENDING, PUBLISHED, HIDDEN hoặc DELETED |
| revision | Int! | Bắt đầu 1, tăng khi chuyển trạng thái |
| createdAt / updatedAt | DateTime! | Timestamp server có timezone |

CommentResult có ok/changed Boolean!, comment nullable và errors [Issue!]!. changed=true khi tạo record hoặc đổi trạng thái; không phải số lượt xem hoặc số người tham gia.

## Kiểm duyệt và xóa

```graphql
query {
  adminProductComments(status:"PENDING",first:20) {
    comments { id productId parentId body status revision }
    hasNextPage endId
  }
}
```

```graphql
mutation {
  moderateProductComment(id:"1",status:"PUBLISHED",expectedRevision:1,reason:"APPROVED") {
    ok changed comment { id status revision } errors { code field }
  }
}
```

| API / input | Kiểu / mức | Quy tắc |
|---|---|---|
| moderateProductComment.id | ID / req | Comment cần xử lý |
| moderateProductComment.status | String / req | PUBLISHED, HIDDEN hoặc DELETED; không chuyển lại PENDING |
| moderateProductComment.expectedRevision | Int / req | Từ 1, phải khớp revision hiện tại |
| moderateProductComment.reason | String / req | PUBLISHED bắt buộc APPROVED; HIDDEN/DELETED dùng SPAM, ABUSE, OFF_TOPIC, PERSONAL_DATA hoặc OTHER |
| deleteMyProductComment.id | ID / req | Comment do caller viết; foreign ID trả NOT_FOUND |
| deleteMyProductComment.expectedRevision | Int / req | Revision hiện tại, từ 1 |
| productCommentHistory.commentId | ID / req | Comment tồn tại, admin permission bắt buộc |
| productCommentHistory.first / beforeId | Int / ID / opt | Lịch sử giảm dần theo id, có retention |

HIDDEN giữ body để admin có thể xét lại và chuyển PUBLISHED. Ẩn/xóa root khiến toàn bộ replies không còn truy cập công khai qua root đó; không tự xóa body của tác giả reply khác. Khôi phục root HIDDEN có thể làm replies PUBLISHED hiện lại. Publish reply còn yêu cầu root PUBLISHED và author root/reply active. Để ẩn riêng reply, moderate reply ID.

DELETED xóa body khỏi row và không thể restore qua API. Owner được xóa nội dung của mình ở bất kỳ trạng thái nào, không cần Saleor hoạt động và không được xóa nội dung người khác. Row ID, retry reference, FK và thời gian vẫn được giữ để bảo toàn luồng thảo luận/chống tạo lại; đây là redaction nghiệp vụ, không hứa xóa khỏi backup hay xóa toàn bộ dữ liệu cá nhân.

Status/revision và event được ghi trong cùng transaction, có row lock. Lỗi ghi history rollback quyết định. Revision cũ trả CONFLICT; đọc lại trước khi quyết định retry. Nếu revision hiện tại và trạng thái đã đúng, changed=false, không tạo event hoặc tăng revision. Replay request cũ sau một transition thành công có thể trả CONFLICT vì revision đã tăng. Không có API sửa body, đổi author hoặc chuyển comment sang sản phẩm khác.

## Rate limit, history và retention

New post khóa các User liên quan theo PK tăng dần (actor, store owner và root author khi reply) trước product/comment để bảo vệ quota, clientReference và serialize với preference chặn; không lấy actor lock trước rồi mới lấy peer lock. RateBucket lưu budget theo khóa hash user, không lưu body hoặc danh sách URL đã xem. Chỉ post mới commit thành công tiêu quota; retry cùng reference không tiêu quota, lỗi provider không giữ budget tăng. Giới hạn này không thay thế giới hạn HTTP/GraphQL toàn hệ thống. Không có event tracking sản phẩm đã xem, thời lượng xem hoặc tìm kiếm.

CommentModerationEvent lưu id, comment, actor, previousStatus, status, revision, reason, createdAt; không sao chép body, contacts, IP hoặc payload. Xóa của owner có reason AUTHOR_REMOVAL do server đặt. `productCommentHistory` trả events, hasNextPage, endId chỉ cho admin có permission; actorId chỉ có trong history riêng, không trong public comment. Không cho client ghi/sửa event trực tiếp.

History query lọc retention window. Celery beat gửi task prune_comment_moderation_history mỗi ngày 03:15 theo timezone Celery mặc định UTC, queue cxtra. Nếu worker/beat dừng, xóa vật lý bị trễ; cờ comments.enabled=false không dừng cleanup. Chạy đồng bộ khi cần:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py prune_comment_moderation_history
```

Retention này chỉ xóa decision events, không xóa comment đã công bố. Body được lưu đến khi author/admin xóa; cần quy trình riêng nếu operator muốn thay đổi vòng đời nội dung. Foreign key bảo vệ product/author/actor còn được tham chiếu; không có endpoint xóa user/product row vật lý qua discussion API.

## Thử với dữ liệu mẫu

Chạy init rồi up để thêm config và migration. Dùng customer mẫu đăng root trên một product có ownership, nhận PENDING. Dùng admin local duyệt qua adminProductComments/moderateProductComment; kiểm tra productComments ở phiên anonymous. Để thử seller reply, dùng product của seller đã được duyệt và sync/publish trong Store của seller đó. Admin không trả lời thay seller của shop khác; với demo store thuộc admin local, admin sở hữu store và quyền quản lý sản phẩm có thể reply.

## Lỗi và ranh giới

Mutation trả ok=false, changed=false, comment=null và errors cho lỗi dự kiến; query dùng GraphQL extensions.code. Mã: AUTH_REQUIRED, AUTH_FORBIDDEN, FEATURE_DISABLED, VALIDATION_REQUIRED, VALIDATION_INVALID, PARAMETER_TYPE, NOT_FOUND, CONFLICT, RATE_LIMITED, COMMENT_PRODUCT_UNAVAILABLE, COMMENT_REMOVED, UPSTREAM_NETWORK, PROVIDER_UNAVAILABLE, INTERNAL_ERROR. Không giả thành công khi body chưa được lưu hoặc khi public visibility không kiểm tra được.

Danh sách chặn tác giả riêng tư và điều kiện tương tác mới được mô tả ở [COMMENT_BLOCKING](COMMENT_BLOCKING.md). Authenticated productComments lọc outbound preferences của caller; anonymous, owner history và queue moderation giữ phạm vi riêng.

CSRF/session theo [API_GUIDE](../API_GUIDE.md). Rating sau giao dịch, block/report chat, báo cáo gian lận và thông báo thời gian thực có ranh giới riêng, không được suy ra từ comment/reply API.

[🧭 Điều hướng](../../NAVIGATION.md)

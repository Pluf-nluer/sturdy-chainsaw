[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Private product-comment author blocks

Chặn tác giả bình luận bổ sung quyền kiểm soát tương tác cho phần thảo luận sản phẩm thuộc F091.
Đây là preference riêng tư của tài khoản và điều kiện cho tương tác mới; không phải khóa tài khoản,
quyết định kiểm duyệt hay chức năng chat riêng. Báo cáo nội dung vẫn qua
[VIOLATION_REPORTS](VIOLATION_REPORTS.md), độc lập với chặn.

Khi A chặn B:

- Trong `productComments` có session A, bình luận/reply của B bị lọc trên mọi sản phẩm. Root của B bị ẩn
  thì truy vấn replies theo parentId đó trả NOT_FOUND để không lộ một thread mồ côi.
- Cả A và B không được tạo root mới trên sản phẩm thuộc gian hàng của người kia, hoặc seller reply
  trực tiếp tới root của người kia. Quyền sở hữu sản phẩm/seller reply và moderation vẫn được kiểm tra.
- Preference của A không lọc lượt xem của B. B vẫn có thể thấy nội dung công khai của A; không có API
  cho B xem ai đang chặn mình. Lỗi tương tác là mã chung, không trả phía đã tạo block.
- Anonymous và người không liên quan vẫn thấy nội dung PUBLISHED đáp ứng visibility như trước.
  Chặn không thể thu hồi nội dung công khai, bản đã tải hoặc lượt xem không đăng nhập.

Danh sách `myProductComments`, xóa của author, queue/history kiểm duyệt và báo cáo vi phạm không bị lọc
bởi preference này. Chặn không ẩn seller reviews, không đổi điểm uy tín, sản phẩm, đơn hàng, payment,
email/phone verification hoặc trạng thái tài khoản. Không tự gửi thông báo/email/SMS, tạo activity event,
chat, WebSocket hay broker. Lỗi tương tác có thể cho người gọi suy luận rằng thao tác không khả dụng;
API không cam kết che được mọi suy luận từ việc thử tạo nội dung.

## Actor và target

Mọi tài khoản đang đăng nhập/active có thể quản lý preference của chính mình; không truyền userId,
ownerId hay targetId. Target được server suy ra từ tác giả của một `commentId` công khai: comment phải
PUBLISHED, author active, root của reply cũng PUBLISHED và active, sản phẩm/gian hàng còn visible qua
anonymous Saleor transport. Không gửi app token cho browser hay dùng app token để vượt public visibility.
Không nhận tên người dùng, email, số điện thoại hoặc ID tài khoản để dò target. Không chặn chính mình.

Owner có quyền xem/rút các block của mình kể cả khi comment nguồn đã ẩn/xóa, sản phẩm không còn public,
Saleor gián đoạn hoặc cổng tạo block/comments đã tắt. Admin/superuser không có endpoint xem hoặc bỏ
preference của người khác. Mỗi hướng chặn là độc lập: A bỏ chặn B không xóa block B → A; nếu hướng còn lại
vẫn active thì điều kiện tương tác hai chiều tiếp tục áp dụng.

## API và thuộc tính

| API | Input | Kết quả |
|---|---|---|
| blockProductCommentAuthor | commentId, clientReference | Tạo ACTIVE hoặc trả lại record của retry |
| unblockProductCommentAuthor | id, expectedRevision | Chuyển preference của owner sang WITHDRAWN |
| myProductCommentBlocks | beforeId?, includeWithdrawn? | Danh sách riêng của session owner |

`req` bắt buộc, không null, không có mặc định; trường không khai báo bị GraphQL từ chối.

| Input | Kiểu | req/opt/def | Validation và ví dụ |
|---|---|---|---|
| commentId | ID! | req khi block | ID comment local dương signed-64-bit, ví dụ `"12"`; không phải Saleor product ID |
| clientReference | UUID! | req khi block | UUID mới cho preference mới; giữ nguyên khi retry |
| id | ID! | req khi unblock | ID block thuộc session owner, ví dụ `"3"` |
| expectedRevision | Int! | req khi unblock | >=1; ACTIVE cần 1; retry WITHDRAWN chấp nhận 1 hoặc 2 |
| beforeId | ID | opt trên list | Bỏ qua/null: trang đầu; ID dương để lấy ID nhỏ hơn |
| includeWithdrawn | Boolean | opt-def trên list | Bỏ qua false; true thêm record WITHDRAWN còn hạn; null sai |

Mutation cần session/CSRF, trả `ok`, `changed`, `block` nullable khi lỗi, `errors[{code,severity,field,message,params}]`.
Query trả `items`, `hasNextPage`, `endId` nullable khi rỗng; page size server và thứ tự ID giảm dần.
Không nhận size/user selector từ client. Phân trang comment công khai lọc preference bằng SQL trước
khi tính page/hasNextPage, không lấy một batch rồi loại khiến trang thiếu sai hoặc bỏ sót dữ liệu.

| Field của block | Kiểu / nullable | Ý nghĩa |
|---|---|---|
| id | ID! | Tham chiếu preference riêng để bỏ chặn |
| sourceCommentId | ID! | Comment khởi tạo block, có thể không còn visible; không trả nội dung nguồn |
| authorLabel | String! | Display name hiện tại của target; `Unavailable account` nếu target inactive |
| status | String! | ACTIVE hoặc WITHDRAWN |
| revision | Int! | 1 khi ACTIVE; 2 sau khi bỏ chặn |
| createdAt | DateTime! | Thời gian server tạo preference |
| withdrawnAt | DateTime, nullable | null khi ACTIVE, timestamp khi bỏ chặn |
| expiresAt | DateTime, nullable | null khi ACTIVE; hạn truy cập record đã bỏ chặn |
| scope | String! | Luôn PRODUCT_COMMENTS |
| isAccountSuspension | Boolean! | Luôn false |

Không trả owner/target account ID, email, phone, username, nonce, comment body hoặc incoming blocks.
Source comment ID trong preference không cấp quyền đọc lại một comment đã ẩn/xóa hoặc sản phẩm private.
Author label không phải bản snapshot định danh đã xác minh; không dùng để nhận diện pháp lý.

## Vòng đời và retry

ACTIVE giữ hiệu lực đến khi chính owner bỏ chặn, không tự hết hạn do tuổi record hoặc tài khoản target bị
khóa/mở lại. WITHDRAWN là terminal: retry block bằng clientReference cũ trả record WITHDRAWN,
changed=false; không tạo lại hiệu lực. Nếu muốn chặn lại phải gửi nonce mới, tạo một record khác.
Retry unblock trên record cũ không được làm mất hiệu lực của record chặn mới.

Unique(owner, clientReference) ràng buộc nonce với sourceCommentId ban đầu. Retry đúng source trả record
hiện tại trước khi cần public visibility/cổng tạo; khác source trả CONFLICT. Một nonce mới cho tác giả đã
có ACTIVE block cũng trả CONFLICT, kể cả comment nguồn khác của cùng tác giả; không lưu alias nonce
để tránh replay về sau tạo lại preference ngoài ý định. Client đọc danh sách riêng để tìm block đang có.

Bỏ chặn yêu cầu revision phù hợp. Lần đầu revision 1 → 2 và ghi withdrawnAt/expiresAt trong cùng
transaction; retry revision 1 hoặc 2 trả changed=false, không gia hạn retention. Revision khác trả CONFLICT.
Trạng thái/timestamp của chính record tạo lịch sử tối thiểu, không tạo bản sao body hoặc moderation event.

Post comment cũ replay đúng nonce trả lại chính record đã lưu, kể cả khi hai bên bị chặn sau đó;
không tạo nội dung hay tương tác mới. Retry không khôi phục comment đã DELETED và không đổi trạng thái
moderation. New post bị chặn không tiêu rate budget hoặc để lại comment một phần.

## Khóa và tính nhất quán

Block và post lấy các User liên quan theo thứ tự PK tăng dần, trước khi khóa product/comment. Với root,
post khóa actor và store owner; reply còn bao gồm tác giả root. Tham chiếu owner/author được đọc sơ bộ
rồi kiểm lại sau lock; nếu thay đổi ngoài dự kiến trả CONFLICT. Block khóa owner/target author, còn
unblock/cleanup chỉ cần owner rồi block row. Mọi thao tác lấy cùng participant lock trước khi ghi nên
post và block giữa cùng hai tài khoản được serialize cả khi comment nguồn và bài mới ở hai sản phẩm khác.
Nếu post đã commit trước block, nó là nội dung lịch sử; block không tự xóa lịch sử đó.

Public view là đọc có lọc preference, không snapshot isolation qua nhiều trang; thay đổi preference hoặc
moderation có thể làm kết quả trang sau thay đổi. API không bỏ qua kiểm tra Saleor visibility chỉ vì đang lọc
hết comments. Queue admin vẫn dùng đúng permission và public publication vẫn theo moderation riêng.
SQLite tests không xác nhận row-lock concurrency/deadlock trên PostgreSQL thật.

## Policy và retention

Các biến đi qua `.env.template` → `config/modules/comment_blocking.toml` → validated policy.
`publicConfig.commentBlocking` trả hướng dẫn và `existingBlocksEnforced=true`, không cho client ghi policy.
Chạy init rồi up khi nâng source để bổ sung biến cấu hình/migration, giữ `.env` và dữ liệu hiện có.

| Biến | Mặc định | Giới hạn |
|---|---|---|
| POLICY_COMMENT_BLOCKING_ENABLED | false | true/false, chỉ cổng tạo mới |
| POLICY_COMMENT_BLOCKING_PAGE_SIZE | 20 | 1–100 |
| POLICY_COMMENT_BLOCKING_MAX_ACTIVE | 100 | 1–1000, không lớn hơn maxRetained |
| POLICY_COMMENT_BLOCKING_MAX_RETAINED | 200 | 1–2000, gồm ACTIVE và WITHDRAWN chưa dọn |
| POLICY_COMMENT_BLOCKING_BLOCKS_PER_WINDOW | 10 | 1–100 record mới đã commit/owner/window |
| POLICY_COMMENT_BLOCKING_WINDOW_SECONDS | 3600 | 1–86400 giây, fixed window |
| POLICY_COMMENT_BLOCKING_WITHDRAWN_RETENTION_DAYS | 30 | 1–365, snapshot khi bỏ chặn |
| POLICY_COMMENT_BLOCKING_CLEANUP_BATCH_SIZE | 200 | 1–1000 record/lệnh |

Tạo mới cần cả comment_blocking.enabled và comments.enabled. Tắt cổng tạo không vô hiệu hóa ACTIVE
preferences, không bỏ lọc/tương tác guard và không chặn list/unblock. Không coi thay flag là sự đồng ý
của người dùng để khôi phục tương tác. Có thể luôn bỏ chặn khi đạt quota hoặc Saleor gián đoạn.
RateBucket namespaced theo owner, không sao chép body/search/view events; retry hoặc lỗi không giữ
budget tăng. HTTP/GraphQL infrastructure limits vẫn có trách nhiệm riêng.

WITHDRAWN hết hạn bị loại khỏi list; mutation/retry với record đó trả COMMENT_BLOCK_EXPIRED dù chưa
xóa vật lý. Đổi retention policy không sửa expiresAt cũ. Dữ liệu active không bị cleanup tự động theo tuổi.
Operator chủ động chạy định kỳ trong container API:

```bash
python manage.py prune_withdrawn_comment_blocks
```

Mỗi lần dọn một batch; gọi lại để xử lý tiếp. Không tự cài scheduler. Cleanup dùng owner-first transaction,
xóa record WITHDRAWN hết hạn và nonce liên quan; không xóa User, comment, body, moderation event,
ACTIVE block hoặc preference của hướng còn lại. Quota retained được giải phóng sau xóa vật lý.
Không hứa idempotency vô hạn sau cleanup: nonce cũ đã bị xóa có thể được dùng như yêu cầu mới nếu
public source còn đủ điều kiện. Không tự xóa bản backup hoặc thu hồi dữ liệu client đã tải.

## Ví dụ

```graphql
mutation BlockAuthor($comment: ID!, $nonce: UUID!) {
  blockProductCommentAuthor(commentId: $comment, clientReference: $nonce) {
    ok changed
    block { id sourceCommentId authorLabel status revision scope }
    errors { code field message }
  }
}
```

```graphql
query {
  myProductCommentBlocks {
    items { id authorLabel sourceCommentId status revision createdAt }
    hasNextPage endId
  }
}
```

```graphql
mutation UnblockAuthor($id: ID!, $revision: Int!) {
  unblockProductCommentAuthor(id: $id, expectedRevision: $revision) {
    ok changed
    block { id status revision withdrawnAt expiresAt }
    errors { code field message }
  }
}
```

## Lỗi và phạm vi

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED | Không đăng nhập hoặc owner inactive |
| FEATURE_DISABLED | Cổng tạo block/comments tắt, áp dụng thao tác mới |
| NOT_FOUND | Source không public hoặc block không thuộc owner; không có admin bypass |
| COMMENT_PRODUCT_UNAVAILABLE / UPSTREAM_NETWORK / PROVIDER_UNAVAILABLE | Không chứng minh được public product visibility |
| COMMENT_INTERACTION_UNAVAILABLE | Không cho tương tác mới giữa hai phía; không chỉ ra ai đã chặn |
| COMMENT_BLOCK_LIMIT | Hết quota ACTIVE hoặc retained |
| COMMENT_BLOCK_EXPIRED | Preference WITHDRAWN đã hết hạn truy cập |
| CONFLICT | Nonce/source trùng không khớp, ACTIVE pair đã có hoặc stale revision |
| RATE_LIMITED | Quá số preference mới trong window |
| VALIDATION_INVALID | ID/UUID/revision/null sai hoặc chặn chính mình |

Mutation lỗi không lưu preference/rate một phần. Phân quyền seller reply, giới hạn đăng comment,
kiểm duyệt và báo cáo vẫn áp dụng độc lập. Private chat/block chat không được suy ra là đã triển khai;
F091 chỉ có phần chặn/báo cáo bình luận sản phẩm. Kiểm thử ở [TESTING](../../TESTING.md).

## Báo cáo tác giả

[CONTEXT_REPORTS](CONTEXT_REPORTS.md) cung cấp reportCommentAuthor từ comment public và reportStoreOwner từ Store public. Block preference không cần rút để phản ánh hành vi đã thấy; report không chép body, thông báo peer hoặc tự khóa account.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

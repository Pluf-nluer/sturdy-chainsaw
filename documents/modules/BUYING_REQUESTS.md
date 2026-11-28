[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Buying requests and seller proposals

API cộng đồng công khai mới được mô tả tại [PUBLIC_COMMUNITY_AND_REVIEWS](PUBLIC_COMMUNITY_AND_REVIEWS.md). Luồng SellerProposal và trao đổi riêng tư trong tài liệu này vẫn giữ nguyên phạm vi; không tự đưa dữ liệu cũ lên trang cộng đồng.


Module `apps.buying_requests` phục vụ F047 và các thao tác cần để hình thành luồng: CUSTOMER đăng bài tìm mua; SELLER có gian hàng gửi đề nghị; chủ bài xem danh sách phản hồi. Tất cả API dưới đây dùng GraphQL `POST /graphql/`, session fuzzy-pancake và CSRF như [ACCOUNTS](ACCOUNTS.md). Không cần Saleor để thực hiện luồng này.

## Phạm vi và quyền

| Thao tác | Người được phép | Phạm vi |
|---|---|---|
| Xem bài mở | Tài khoản đang hoạt động, đã đăng nhập | Bài OPEN của owner còn hoạt động |
| Đăng bài | CUSTOMER | Owner lấy từ session, tối đa số bài mở đã cấu hình |
| Xem bài của mình, kể cả CLOSED | Owner còn hoạt động | Không có tham số chọn owner |
| Đóng bài | Owner còn hoạt động | Revision chính xác; không có mở lại |
| Gửi đề nghị | SELLER còn hoạt động, có shop đang mở và không bị đình chỉ | Bài OPEN của người khác; một đề nghị/shop/bài |
| Xem tất cả đề nghị của bài | Owner của bài | Nội dung riêng tư, không trả cho người xem bài hoặc seller khác |
| Xem đề nghị đã gửi | Chủ shop còn hoạt động | Chỉ đề nghị của shop mình, kể cả khi shop tạm nghỉ/đình chỉ |
| Rút đề nghị | Chủ shop còn hoạt động | Kể cả sau khi bài đóng hoặc shop nghỉ/đình chỉ; revision chính xác |

ADMIN không mặc nhiên được đọc đề nghị riêng tư. Đây không phải inbox/chat, báo giá có hiệu lực, xác nhận tồn kho, đặt chỗ, tạo order hoặc thanh toán. Không có upload, fetch URL hoặc attachment. Bài đăng ngay ở trạng thái OPEN; module không có hàng đợi duyệt bài hay thao tác admin ẩn riêng từng bài. Nội dung hiển thị phải được render như plain text, escape HTML; không đăng thông tin liên hệ hay chứng từ nhạy cảm trong bài công khai cho tài khoản đăng nhập.

## Đối tượng

`req`: bắt buộc; `opt`: tùy chọn, server không tự điền; `def`: server áp dụng mặc định khi bỏ qua. Input không cho `null` ở các trường req. Không chấp nhận ownerId, storeId hay trạng thái tùy ý từ client. Tên API dùng camelCase.

| Trường | Kiểu / chế độ | Mặc định và giới hạn | Null / quyền / ví dụ |
|---|---|---|---|
| title | String / req | Không mặc định; 1–titleMaxLength, trần 180 ký tự | Không null/rỗng; CUSTOMER; `Wanted: English card` |
| body | String / req | Không mặc định; 1–bodyMaxLength, trần 5000 ký tự | Không null/rỗng; bài hoặc đề nghị; `Looking for a near-mint copy.` |
| clientReference | UUID / req khi đăng bài | Client tạo một UUID cho một thao tác đăng; tái sử dụng khi retry | Không null; chỉ owner gửi, không trả trong projection |
| requestId | ID / req cho gửi hoặc xem đề nghị | ID bài, số nguyên dương 64-bit | Không null; ví dụ `12` |
| id | ID / req cho chi tiết, đóng hoặc rút | ID đối tượng đúng loại; số nguyên dương 64-bit | Không null; không phải Saleor ID |
| expectedRevision | Int / req khi đóng hoặc rút | Số nguyên không âm, phải bằng revision hiện tại | Không null; revision ban đầu `0` |
| first | Int / def khi phân trang | Mặc định pageSize; 1–pageSize | Bỏ qua/null dùng mặc định; ví dụ `10` |
| beforeId | ID / opt khi phân trang | Không mặc định; chỉ lấy ID nhỏ hơn cursor | Bỏ qua/null là trang đầu; dùng endId trang trước |

Text được normalize NFC, trim hai đầu, CRLF/CR thành LF. Body cho xuống dòng/tab; title không cho xuống dòng/tab. Ký tự control khác và surrogate bị từ chối. Giới hạn đo bằng số ký tự Python trước và sau normalize; không phải số byte hoặc grapheme. Markdown/HTML không được thực thi bởi backend.

Post trả `id, title, body, status, revision, createdAt, updatedAt`, không trả owner ID/contact, retry key hoặc số lượng đề nghị. Proposal trả `id, requestId, storeId, body, status, revision, createdAt, updatedAt`; storeId phục vụ tra cứu profile shop công khai, không phải private seller identity. Khi WITHDRAWN, body là null trong mọi response, kể cả retry và truy vấn của seller. Nội dung gốc vẫn được giữ trong database để kiểm tra retry, không phải thao tác xóa dữ liệu.

## Endpoint GraphQL

| Query / mutation | Kết quả |
|---|---|
| buyingRequests(first, beforeId) | Trang bài OPEN; không bao gồm bài có owner bị khóa |
| myBuyingRequests(first, beforeId) | Trang bài của mình, OPEN/CLOSED |
| buyingRequest(id) | Chi tiết bài theo quyền trên |
| buyingRequestProposals(requestId, first, beforeId) | Trang đề nghị của bài mình; lọc đề nghị ACTIVE nếu shop/owner hiện không đủ điều kiện |
| myBuyingProposals(first, beforeId) | Trang đề nghị shop mình đã gửi |
| publishBuyingRequest(title, body, clientReference) | `ok, changed, post, errors` |
| closeBuyingRequest(id, expectedRevision) | `ok, changed, post, errors` |
| submitBuyingProposal(requestId, body) | `ok, changed, proposal, errors` |
| withdrawBuyingProposal(id, expectedRevision) | `ok, changed, proposal, errors` |

Trang có `items, hasNextPage, endId`; sắp xếp ID giảm dần, dùng endId làm beforeId. Trang rỗng trả endId=null. Không phải snapshot cố định giữa nhiều lần đọc. Query lỗi trả GraphQL errors với `extensions.code`; mutation lỗi trả `ok=false, changed=false, errors`, đối tượng null. Issue theo [ERRORS](../ERRORS.md).

## Ví dụ sử dụng

Sau khi đăng nhập CUSTOMER, tạo một UUID và giữ nguyên UUID/payload nếu request mất response:

```graphql
mutation {
  publishBuyingRequest(
    title: "Wanted: English card"
    body: "Looking for a near-mint copy. Please describe the condition."
    clientReference: "da454fd0-d880-46fe-9906-136445f85b7b"
  ) {
    ok changed
    post { id title status revision }
    errors { code field message }
  }
}
```

Seller đăng nhập bằng tài khoản riêng, tìm bài và gửi đề nghị. `12` trong ví dụ phải thay bằng ID bài thực tế:

```graphql
query {
  buyingRequests(first: 10) {
    items { id title body revision }
    hasNextPage endId
  }
}
```

```graphql
mutation {
  submitBuyingProposal(requestId: "12", body: "I have an English copy in near-mint condition.") {
    ok changed
    proposal { id requestId storeId body status revision }
    errors { code field }
  }
}
```

Chủ bài đăng nhập lại và xem phản hồi của bài mình:

```graphql
query {
  buyingRequestProposals(requestId: "12", first: 10) {
    items { id storeId body status revision createdAt }
    hasNextPage endId
  }
}
```

Sau khi không còn nhu cầu, chủ bài đóng bài. Seller có thể rút đề nghị bằng ID và revision của đề nghị, không dùng revision bài:

```graphql
mutation {
  closeBuyingRequest(id: "12", expectedRevision: 0) {
    ok changed post { id status revision } errors { code field }
  }
}
```

```graphql
mutation {
  withdrawBuyingProposal(id: "7", expectedRevision: 0) {
    ok changed proposal { id status body revision } errors { code field }
  }
}
```

## Retry, trạng thái và transaction

Post `OPEN → CLOSED`; proposal `ACTIVE → WITHDRAWN`. Không sửa nội dung, mở lại hay gửi thay thế cho cùng shop/bài. Đăng bài với cùng owner/clientReference và payload normalize giống nhau trả bản hiện tại, changed=false; khác payload trả CONFLICT. Gửi đề nghị lặp với cùng shop/bài và body giống nhau trả hiện tại, changed=false; body khác trả CONFLICT. Một UUID mới là thao tác đăng bài mới, không phải retry.

Replay không mở lại bài hoặc khôi phục đề nghị rút. Replay bản đã có vẫn trả trạng thái hiện tại khi bài đã đóng hoặc shop đã nghỉ; gate module, tài khoản và role gửi vẫn phải hợp lệ. Không cấp thêm quyền đọc nội dung của người khác. Retry key tồn tại cùng record; xóa record qua vòng đời tài khoản/maintenance có thể làm mất bảo đảm chống trùng. Không tự động retry lỗi validation, quyền hoặc CONFLICT.

Đóng/rút yêu cầu expectedRevision chính xác. Gửi lại revision cũ sau response bị mất có thể CONFLICT; hãy đọc lại trạng thái rồi quyết định. Gọi lại với revision hiện tại và trạng thái terminal trả changed=false.

Write khóa actor, bài, rồi shop/proposal khi cần; quota và dữ liệu commit chung. Đóng bài và gửi đề nghị tuần tự hóa trên row bài ở PostgreSQL. Unique constraints bảo vệ owner/reference và shop/bài. SQLite test không chứng minh hành vi row lock trên PostgreSQL. Không có transaction phân tán hoặc side effect Saleor.

## Cấu hình và vận hành

Cấu hình duy nhất tại `backend/config/modules/buying_requests.toml`, giá trị trong `.env`; client đọc hướng dẫn qua `publicConfig { buyingRequests { enabled titleMaxLength bodyMaxLength maxOpenPosts postsPerWindow windowSeconds pageSize } }` nhưng không được override policy.

| Biến môi trường | Mặc định | Giá trị hợp lệ |
|---|---:|---|
| POLICY_BUYING_REQUESTS_ENABLED | true | true/false; false chặn cả đọc, ghi và retry module |
| POLICY_BUYING_REQUESTS_TITLE_MAX_LENGTH | 180 | 1–180 |
| POLICY_BUYING_REQUESTS_BODY_MAX_LENGTH | 3000 | 1–5000 |
| POLICY_BUYING_REQUESTS_MAX_OPEN_POSTS | 10 | 1–100, theo owner |
| POLICY_BUYING_REQUESTS_POSTS_PER_WINDOW | 10 | 1–100, tổng bài và đề nghị mới theo actor |
| POLICY_BUYING_REQUESTS_WINDOW_SECONDS | 3600 | 1–86400 |
| POLICY_BUYING_REQUESTS_PAGE_SIZE | 20 | 1–100, mặc định và tối đa một trang |

Quota fixed window bắt đầu từ lần ghi mới đầu tiên; request thất bại và replay không tiêu quota, đóng/rút không tiêu quota này. Không phải giới hạn tổng số request HTTP. Init bổ sung các biến còn thiếu; giữ các file env/dữ liệu rồi chạy:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

Migration tạo bảng trong database nghiệp vụ fuzzy-pancake, không trong SQLite activity hoặc Saleor. Backup database fuzzy-pancake chứa bài/đề nghị. Dữ liệu giữ đến khi owner bị xóa qua vòng đời tài khoản hoặc bảo trì được kiểm soát; đóng/rút không tự xóa vật lý. Không thêm worker, broker, dịch vụ ngoài hoặc frontend. Các API này không ghi activity; client chỉ ghi activity nếu chủ động gọi collector và đáp ứng policy/consent riêng.

## Lỗi

| Code | Ý nghĩa / xử lý |
|---|---|
| AUTH_REQUIRED | Đăng nhập bằng tài khoản đang hoạt động |
| AUTH_FORBIDDEN | Role/shop không được gửi đề nghị hoặc đăng bài |
| FEATURE_DISABLED | Operator tắt module |
| NOT_FOUND | ID không tồn tại hoặc ngoài phạm vi đọc/thao tác; không dò đối tượng private |
| VALIDATION_INVALID | Sửa field, text, ID, first hoặc revision |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa hợp đồng GraphQL trước khi gửi lại |
| BUYING_REQUEST_LIMIT | Đóng bài đang mở trước khi đăng bài mới |
| RATE_LIMITED | Chờ cửa sổ quota; không đổi reference để thử vượt giới hạn |
| CONFLICT | Payload retry khác hoặc revision cũ; đọc lại bản hiện tại |
| INTERNAL_ERROR | Kết quả chưa chắc chắn ở phía client; đọc lại hoặc retry đúng tham chiếu/payload, không tạo thao tác mới |

Mất kết nối giữa client và API có thể xảy ra sau commit; không thể đảm bảo response lỗi tới client. Module không có warning thành công riêng.

## Báo cáo nội dung đáng ngờ

[BUYING_MESSAGE_REPORTS](BUYING_MESSAGE_REPORTS.md) mô tả reportBuyingRequest cho bài public và reportReceivedSellerProposal cho một đề nghị ACTIVE do chính chủ bài nhận. Nội dung private cần consent/shareProposalDetails và reviewer permission riêng; báo cáo không rút đề nghị hoặc đóng bài. Đề nghị WITHDRAWN không được khôi phục để tạo report mới; case đã chia sẻ giữ snapshot đến deadline riêng.

## Admin ẩn/hiện nội dung

[BUYING_MESSAGE_MODERATION](BUYING_MESSAGE_MODERATION.md) mô tả cờ isHidden, moderationRevision và moderationReason độc lập owner status/revision. Hidden public post không nhận đề nghị/báo cáo mới; hidden ACTIVE proposal bị lọc khỏi recipient list nhưng sender vẫn xem own state. Owner close/withdraw tiếp tục hoạt động, moderation restore không hồi sinh CLOSED/WITHDRAWN.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

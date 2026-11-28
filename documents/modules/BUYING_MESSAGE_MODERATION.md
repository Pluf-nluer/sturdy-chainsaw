[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Kiểm duyệt nội dung tìm mua

Admin có quyền riêng được chủ động ẩn/hiện bài tìm mua hoặc đề nghị seller đã được người nhận chia sẻ
trong hồ sơ báo cáo. Đây là thao tác chính thức trên dữ liệu local, có audit và kiểm soát revision.
Kết luận trong [BUYING_MESSAGE_REPORTS](BUYING_MESSAGE_REPORTS.md) không tự thực hiện thao tác này.
Không có lời gọi carrier, ngân hàng, Saleor, thông báo bên ngoài hoặc activity collector.

## Trạng thái và tác dụng

BuyingRequest và SellerProposal có isHidden:Boolean!, moderationRevision:Int!, moderationReason:String!.
Các field này chỉ server ghi; dữ liệu cũ có false/0/chuỗi rỗng. Chúng độc lập status/revision của người
đăng. Admin không sửa title/body, đóng/mở bài, rút/khôi phục đề nghị hoặc khóa account qua API này.

| Thao tác | Tác dụng |
|---|---|
| Ẩn bài tìm mua | Bỏ khỏi danh sách public, detail ngoài owner và khả năng nhận đề nghị mới; không xóa các đề nghị đã gửi |
| Hiện bài tìm mua | Bỏ riêng cờ ẩn; bài CLOSED hoặc owner inactive vẫn không public |
| Ẩn đề nghị seller | Bỏ đề nghị ACTIVE khỏi danh sách người nhận; sender vẫn thấy nội dung/trạng thái own proposal |
| Hiện đề nghị seller | Bỏ riêng cờ ẩn; visibility store/seller và trạng thái ACTIVE vẫn được kiểm tra |
| Owner đóng bài/rút đề nghị | Vẫn được phép; không tự bỏ cờ ẩn. WITHDRAWN chỉ trả tombstone/body=null cho người nhận |

Retry publish/propose của owner không bỏ moderation flag. Hạn mức bài OPEN vẫn tính cả bài bị ẩn;
owner có thể đóng bài nhưng không dùng retry để mở lại. Hiện lại không phục hồi WITHDRAWN, không
mở CLOSED và không làm active lại store/account. Khi cổng thao tác moderation tắt, bộ lọc nội dung
đã ẩn vẫn hoạt động; bật/tắt policy không tự sửa trạng thái nguồn.

Nguồn ẩn không nhận báo cáo mới. Case đã chia sẻ giữ snapshot/deadline riêng, không bị cập nhật/xóa
chỉ vì nguồn bị ẩn. Report finding CONFIRMED và hành động ẩn là hai quyết định độc lập; admin phải gọi
mutation xử lý nguồn rõ ràng. Thao tác xử lý nguồn không thay status/revision hoặc quyết định report.

## Quyền truy cập

Mọi query/mutation admin yêu cầu session active, role ADMIN và
buying_requests.moderate_buying_messages. Không tự cấp quyền cho staff hiện có. Admin không xử lý
hoặc đọc qua admin queue/history bài của chính mình; caller không truyền owner/actor/subject ID.

Public post có thể được xử lý trực tiếp bằng ID. Admin queue chỉ chứa bài tìm mua, không phải inbox
proposal; bao gồm CLOSED và hidden để phục vụ rà soát, lọc conflict trước phân trang.

Private proposal chỉ được xử lý qua **reportId**, không nhận proposalId. Admin còn cần cả
moderation.review_violation_reports và moderation.review_proposal_reports. Report phải SELLER_PROPOSAL,
còn hạn, thuộc phạm vi reviewer, có recipient consent; không yêu cầu phải CONFIRMED trước khi ẩn
nội dung cần rà soát. Reporter/subject không được tự xử lý dù sau đó được cấp role/quyền admin.

Server đối chiếu đúng proposal, chủ bài, chủ store, revision và nội dung trong snapshot đã chia sẻ.
Source phải còn ACTIVE, không bị đổi text ngoài API bất biến. Không bỏ qua scope khi retry, khi case
đã hết hạn hoặc khi source đã rút/xóa. Admin chỉ có source-moderation permission không được mở
inbox hoặc đọc report riêng tư. Kết quả thao tác/history của private proposal không trả body, contact,
reporter/subject IDs, report reference hoặc các đề nghị khác.

Hạn chia sẻ là điều kiện cả cho ẩn và hiện lại private proposal. Khi report hết hạn/bị dọn hoặc source
đã rút, API này không cho xử lý tiếp qua report đó; cờ ẩn không tự hết hạn. Quyền admin không thay thế
đồng ý chia sẻ. Sender vẫn có thể rút own proposal theo luồng thường, để người nhận chỉ thấy tombstone.

## Mutation

| Input | Kiểu / mức | Default / null / quy tắc |
|---|---|---|
| id | ID! / req | Chỉ moderateBuyingRequest; positive signed-64-bit, ID local bài |
| reportId | ID! / req | Chỉ moderateReportedSellerProposal; positive signed-64-bit, ID case đã chia sẻ |
| expectedModerationRevision | Int! / req | Không null, ≥0; đọc moderationRevision hiện tại, không dùng revision owner |
| hidden | Boolean! / req | Không null; true để ẩn, false để hiện |
| reason | String! / req | Không null; khi ẩn: SPAM/ABUSE/FRAUD/PERSONAL_DATA/OTHER; khi hiện: NO_VIOLATION/APPEAL_ACCEPTED/OTHER |
| clientReference | UUID! / req | Không null; client sinh, giữ nguyên payload khi retry |

Không có default cho input. ID nhận ASCII digits, tối đa 19 chữ số và 9223372036854775807; không
nhận URL hoặc username. Reason là enum ngữ nghĩa truyền bằng String, không phải free-text hay preset
do caller tùy chọn. Không nhận body, isHidden trong owner input, sourceContext hoặc policy override.

```graphql
mutation HideBuyingPost($id: ID!, $reference: UUID!) {
  moderateBuyingRequest(
    id: $id
    expectedModerationRevision: 0
    hidden: true
    reason: "SPAM"
    clientReference: $reference
  ) {
    ok
    changed
    target { id kind status isHidden moderationRevision moderationReason }
    errors { code field message }
  }
}
```

```graphql
mutation HideReportedOffer($reportId: ID!, $reference: UUID!) {
  moderateReportedSellerProposal(
    reportId: $reportId
    expectedModerationRevision: 0
    hidden: true
    reason: "FRAUD"
    clientReference: $reference
  ) {
    ok
    target { id kind status isHidden moderationRevision moderationReason }
    errors { code field message }
  }
}
```

Mutation trả ok:Boolean!, changed:Boolean!, target nullable và errors:[Issue!]!. Target chỉ có ID
nguồn, kind, owner status và ba moderation field; ID này không cấp quyền đọc private body. Một quyết
định mới tăng moderationRevision đúng một, giữ owner revision/status/body. Revision stale hoặc new
nonce yêu cầu trạng thái đã áp dụng trả CONFLICT, không tiêu hao ngân sách.

## Query và lịch sử

| Query | Input / default | Output / phạm vi |
|---|---|---|
| adminBuyingRequests | hidden:Boolean opt; first:Int opt; beforeId:ID opt | BuyingPostPage; omit hidden để xem cả hai, omit first dùng pageSize; title/body của bài công khai trước đó, không có proposal body |
| adminBuyingRequestModeration | id:ID req; first/beforeId opt | Target và page audit của bài không thuộc caller |
| adminReportedProposalModeration | reportId:ID req; first/beforeId opt | Target/audit đúng proposal trong report còn hạn; không có body |

Optional field nếu truyền null có nghĩa bỏ lọc/default. First 1..publicConfig.buyingRequests.pageSize,
pageSize tối đa 100; beforeId positive signed-64-bit. Kết quả list/history có items, hasNextPage và
endId nullable, theo ID giảm dần. Không cắt một trang rồi mới lọc ownership hoặc trạng thái hidden.

Audit item gồm id, actorId, previousHidden, hidden, reason, revision và createdAt; chỉ moderator hợp
lệ được xem. Không lưu bản sao nội dung/PII/report evidence vào audit. Reporter vẫn dùng API report
để đọc case; sender/owner nhìn thấy cờ/lý do ẩn ở own message nhưng không nhận actorId/reportId.

## Tính nguyên tử, retry và dọn dữ liệu

Actor được khóa trước nguồn; private source theo post → store → proposal, tương thích thao tác gửi/rút
đề nghị và intake report. Report scope được kiểm tra khi xử lý; local visibility, moderation revision,
nonce, audit và admin budget commit cùng transaction. Audit thất bại không để lại source bị ẩn nửa chừng.
Không coi kiểm thử SQLite là bằng chứng row locking trên PostgreSQL.

Unique(actor, clientReference) dùng chung cho hai mutation. Digest giữ kind/source-or-report ID,
expected revision, hidden và reason, không có body. Retry đúng payload còn trong thời hạn audit trả
changed=false và **trạng thái hiện tại**; không áp lại quyết định cũ sau lần hiện lại mới hơn. Payload
khác trả CONFLICT. Quyền/scope/gate hiện tại vẫn được kiểm tra, retry không vượt report expiry.

| Cấu hình | Kiểu / mức / default | Giới hạn / tác dụng |
|---|---|---|
| POLICY_BUYING_REQUESTS_MODERATION_ENABLED | Boolean / def / true | Cho phép admin query/thao tác; không điều khiển bộ lọc cờ đã ẩn |
| POLICY_BUYING_REQUESTS_MODERATION_RETENTION_DAYS | Int / def / 180 | 1..3650 ngày, audit và nonce theo createdAt/policy |
| POLICY_BUYING_REQUESTS_POSTS_PER_WINDOW | Int / def / 10 | 1..100 thao tác admin đã commit, budget namespace riêng khỏi user message/report |
| POLICY_BUYING_REQUESTS_WINDOW_SECONDS | Int / def / 3600 | 1..86400 giây, cửa sổ cố định trên admin |
| POLICY_BUYING_REQUESTS_PAGE_SIZE | Int / def / 20 | 1..100 mục mỗi trang |

Các giá trị thực tế lấy từ publicConfig.buyingRequests; hai moderation field mới công khai là policy,
không phải cấp quyền. Cổng buying_requests.enabled tắt vẫn cho moderation nếu moderation_enabled bật;
không cần bật intake để xử lý nội dung cũ. Khởi tạo env theo hướng dẫn dự án, giữ giá trị env đã có.

prune_buying_message_moderation xóa audit/nonce hết hạn theo batch 500 và chạy cả khi cổng thao tác
tắt. Không xóa body nguồn, không bỏ cờ ẩn, không thay case hoặc owner status. Event dùng số tham chiếu
nguồn tối thiểu, có thể tồn tại đến hạn audit sau khi nguồn bị xóa; không thể đọc qua history nếu không
còn source/report hợp lệ. Sau cleanup không hứa dedup theo nonce; expectedModerationRevision cũ vẫn
chặn áp lại quyết định. Operator lập lịch command theo chính sách retention của môi trường.

Migration thêm defaults cho dữ liệu cũ, không tự ẩn nguồn, không tạo audit/case hoặc sửa nonce,
title/body, OPEN/CLOSED/ACTIVE/WITHDRAWN hay revision của người dùng.

## Mã lỗi

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED | Session/tài khoản không hoạt động |
| AUTH_FORBIDDEN | Thiếu role/quyền hoặc tự xử lý public post |
| FEATURE_DISABLED | Cổng source moderation đang tắt |
| NOT_FOUND | Nguồn/report không tồn tại, hết hạn hoặc ngoài scope private |
| VALIDATION_INVALID | ID, UUID, reason, hidden, first hoặc moderation revision sai |
| CONFLICT | Revision stale, trạng thái đã áp dụng, nonce/payload khác, source đã rút/không còn khớp snapshot |
| RATE_LIMITED | Chờ admin budget reset, không đổi nonce để vượt giới hạn |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa request theo schema |
| INTERNAL_ERROR | Kết quả có thể chưa rõ ở client; đọc lại hoặc retry đúng payload/nonce |

Không có warning thành công riêng. Lỗi mạng có thể xảy ra sau commit; không tự đổi reference hoặc
giả định quyết định chưa lưu chỉ vì client không nhận response.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

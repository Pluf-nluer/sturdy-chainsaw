[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Báo cáo người dùng theo ngữ cảnh và nghi vấn chứng chỉ

Phần mở rộng của [VIOLATION_REPORTS](VIOLATION_REPORTS.md) cho phép phản ánh hành vi tài khoản từ
bình luận/gian hàng công khai và phản ánh chứng chỉ từ kết quả grading MANUAL thuộc chính người gửi.
Đây là hồ sơ kiểm duyệt chính thức, do admin được phân quyền xử lý; không tự khóa account, ẩn content,
đổi grade/custody/payment hoặc đánh dấu chứng chỉ đã xác minh. Case CONFIRMED là kết luận về phản
ánh trong hồ sơ, không phải certificateVerified=true của tổ chức grading.

## Báo cáo tài khoản từ nguồn công khai

reportCommentAuthor nhận commentId; reportStoreOwner nhận storeId. Server xác định subject từ author/
owner của tài nguyên, không nhận account ID, email, username hoặc subjectId tùy chọn. USER targetReference
được chuẩn hóa thành COMMENT:<id> hoặc STORE:<id>; sourceContext chỉ có source_kind/source_reference,
không sao chép body, contact hoặc danh tính private của đối tượng.

Comment phải PUBLISHED, author active, product/store hiện còn visible qua anonymous Saleor. Reply
cần root public và author root active. Store phải active, không suspended và owner active. Nguồn bị gỡ,
inactive hoặc không còn public không tạo case mới, không tiêu hao rate budget đã commit. Người gửi
không báo cáo chính mình qua hai API này. Các tài nguyên công khai vẫn có thể dùng làm ngữ cảnh phản
ánh sau khi caller đã block author; preference block và reporting độc lập, không buộc phải unblock để
báo cáo hành vi đã thấy. Không gửi thông báo cho subject hoặc tự tạo block khi nhận case.

submitViolationReport cũng hỗ trợ targetKind=USER với targetReference hai dạng trên. ID context là
positive signed-64-bit; leading zero chuẩn hóa về số thập phân. USER:<account-id>, bare user ID, URL,
username và email bị từ chối. Đây là báo cáo hành vi gắn nguồn public, không mở một directory tài khoản.

USER reason chỉ FRAUD/IMPERSONATION/ABUSE/SPAM/OTHER. Case bắt đầu OPEN/revision 1 và dùng chung
state/decision/revision/retention/rate của moderation. Subject được đóng băng lúc nhận; retry sau khi
source đổi hoặc bị gỡ trả original case, không truy vấn lại target hoặc cập nhật subject ngầm.

## Chia sẻ một chứng chỉ grading để phản ánh

reportMyGradingCertificate chỉ nhận resultId/cardReference của chính caller trên report OPERATOR_MANUAL.
Không yêu cầu CONFIRM hoặc latest version: owner có thể phản ánh chứng chỉ nghi sai trong report còn
RESULT_REVIEW, có issue identity, hoặc report cũ đã được thay thế. Thẻ được chọn phải outcome=GRADED
và có certificate number; source DEMO, UNGRADED, không có cert hoặc report của người khác trả NOT_FOUND.
Không có API nhập certificate number bất kỳ, fetch URL hoặc tra cứu private certificate của người khác.

shareCertificateDetails:Boolean! phải true trên mọi lần gửi/retry. Server chụp **đúng một chứng chỉ** đã
chọn vào sourceContext; không chép shared manifest, thẻ khác, địa chỉ, ảnh, legal identity hoặc ghi chú
staff. Client không truyền sourceContext, grade, certificateNumber hoặc issuer vào mutation. Thông tin
này do report grading có sẵn cung cấp, không phải xác minh trực tiếp của tổ chức grading.

| sourceContext CERTIFICATE | Ý nghĩa |
|---|---|
| source_kind | MANUAL_GRADING_RESULT |
| result_id / result_version | Report/version được owner chọn, không tự chuyển sang version mới |
| card_reference | Physical reference của đúng thẻ |
| organization / grade / certificate_number | Giá trị operator đã báo trong report được chọn |
| certificate_verified | Luôn false; report/moderation không cấp xác minh chứng nhận |
| sharing_consent | true ghi nhận đồng ý chia sẻ riêng với reviewer được phép |
| sharing_expires_at | Deadline ISO server chụp khi tiếp nhận, khớp privateExpiresAt của case |

Model targetKind=CERTIFICATE, targetReference=RESULT:<result-id>:<card-reference>. Card reference có thể
chứa dấu : và vẫn được giữ nguyên phần sau hai delimiter đầu. Subject của certificate case là null:
người nhập report grading không tự trở thành tài khoản bị cáo buộc hay được suy là issuer. Server giữ
sourceActorId riêng, chỉ admin hợp lệ được đọc, để chặn người đã ghi kết quả tự xem/xử lý case liên quan.

CERTIFICATE reason chỉ SUSPECTED_FAKE/WRONG_CARD/MISLEADING/OTHER. Generic submitViolationReport
không có input consent nên không tạo CERTIFICATE case; phải dùng dedicated mutation. Nonce trùng qua
hai API không bỏ qua consent. User mới cần cả moderation enabled, certificateReportsEnabled trong
policy và grading results enabled. Tắt các cổng intake không xóa hoặc vô hiệu quyền xem hồ sơ đã được
chia sẻ trong thời hạn của chính hồ sơ đó.

## Quyền đọc và xung đột lợi ích

| Caller | Phạm vi |
|---|---|
| Active reporter | Own report/list/sourceContext/status; không thấy subjectId/reporterId/sourceActorId hoặc reviewer identity |
| ADMIN + moderation.review_violation_reports | Legacy PRODUCT/COMMENT/STORE; USER ngoài các case của mình hoặc subject là chính mình |
| ADMIN + cả review_violation_reports và review_certificate_reports | CERTIFICATE ngoài case mình gửi hoặc do mình ghi report grading nguồn |
| Subject/nguồn operator không đủ quyền hoặc có conflict | Không được đọc case mới qua queue/detail/history admin; không được review |

Migration không tự cấp permission chứng chỉ cho reviewer hiện có. `reviewScope` lọc queue theo quyền và
conflict. Lọc targetKind=CERTIFICATE tường minh khi thiếu quyền trả AUTH_FORBIDDEN; direct detail/history
của case không thuộc read scope trả NOT_FOUND. Mutation review kiểm quyền và reporter/subject/source
actor, trả AUTH_FORBIDDEN khi conflict. Owner role ADMIN vẫn dùng own-report API để đọc case của mình.
Read rules legacy public-resource cases giữ tương thích; mọi decision vẫn cấm reviewer là reporter/subject.

Bằng chứng chia sẻ là allegation/context riêng tư. Case CONFIRMED/DISMISSED không tự sửa account,
product/comment, grading result/submission, certificate flags hoặc activity. Enforcement và giải quyết
kết quả grading là thao tác riêng theo quyền hiện có, không suy ra từ thống kê số báo cáo.

## API

Tất cả input trong bảng là req, không null/default. Session active/CSRF theo GraphQL hiện có. Details
trim/NFC và chuẩn hóa newline, không rỗng, tối đa detailsMaxLength, cấm control/surrogate trừ tab/LF.
Mọi nội dung là plain text; không upload hoặc tự fetch URL. UUID nonce giữ nguyên khi retry cùng payload.

| Mutation | Input |
|---|---|
| reportCommentAuthor | commentId:ID!, reason:String!, details:String!, clientReference:UUID! |
| reportStoreOwner | storeId:ID!, reason:String!, details:String!, clientReference:UUID! |
| reportMyGradingCertificate | resultId:ID!, cardReference:String!, shareCertificateDetails:Boolean!, reason:String!, details:String!, clientReference:UUID! |

Card reference 1–64 ký tự theo chuẩn grading; các ID số dương <=9223372036854775807. Reason phải thuộc
allowlist đúng kind. Field lạ bị GraphQL từ chối. Không nhận user selector hoặc cờ cho client tự cho biết
certificate verified. Mutation output giữ ok/changed/report/errors của module gốc.

Report type thêm sourceContext (JSON, {} cho legacy) và privateExpiresAt (DateTime nullable, chỉ
CERTIFICATE có). Admin type thêm sourceActorId nullable. sourceContext dùng snake_case như bảng trên,
không đổi sang camelCase. Owner không có trường identity admin. Dùng myViolationReports/
myViolationReport để xem own case; adminViolationReports/adminViolationReport/violationReportHistory
áp dụng private certificate permission và conflict mới. Pagination/status/decision API không đổi.

```graphql
mutation ReportAuthor($comment: ID!, $nonce: UUID!) {
  reportCommentAuthor(
    commentId: $comment reason: "ABUSE"
    details: "Please review the conduct in this public interaction." clientReference: $nonce
  ) {
    ok changed report { id targetKind targetReference status sourceContext }
    errors { code field message }
  }
}
```

```graphql
mutation ReportCertificate($result: ID!, $nonce: UUID!) {
  reportMyGradingCertificate(
    resultId: $result cardReference: "actual-1" shareCertificateDetails: true
    reason: "SUSPECTED_FAKE" details: "Please review the certificate label in my report."
    clientReference: $nonce
  ) {
    ok changed report { id status sourceContext privateExpiresAt }
    errors { code field message }
  }
}
```

## Cấu hình, retention và retry

Thêm POLICY_MODERATION_CERTIFICATE_REPORTS_ENABLED=false trong `.env.template`, ánh xạ ở
`backend/config/modules/moderation.toml`. Bật true và grading results enabled cho private certificate
intake; global POLICY_MODERATION_ENABLED cũng phải cho phép case mới. publicConfig.reporting.
certificateReportsEnabled là effective flag kết hợp ba cổng, không tự cấp quyền đọc dữ liệu.

Áp moderation 0002 bằng devctl init/up theo quy trình hiện có, giữ env/secrets/data. Migration mở rộng
kind/length, thêm sourceContext/sourceActor/privateExpiresAt và permission; legacy case nhận context={},
sourceActor=null/privateExpiresAt=null, giữ nguyên allegation/subject/nonce/revision/decision history.
Không tự tạo case, xác minh chứng chỉ hoặc grant permission cho account.

Các kind cùng dùng POLICY_MODERATION_REPORTS_PER_WINDOW và WINDOW_SECONDS. False consent, sai
source, rate/provider failure hoặc transaction insert lỗi không để lại shared data/case hay dùng ngân
sách đã commit. Retry trước hết kiểm active identity, consent và case retention; cùng canonical target/
reason/details trả changed=false, không dùng budget hoặc gọi provider/đọc lại report nguồn. Đổi payload
trả CONFLICT. Sau cleanup đã xóa case, reference có thể được dùng như intake mới, vẫn cần source/consent.

CERTIFICATE privateExpiresAt được cố định khi intake bằng giờ server + retentionDays hiện hành, áp dụng
mọi trạng thái. Thay policy sau đó không kéo dài hoặc làm sống lại deadline của certificate case cũ.
PRODUCT/COMMENT/STORE/USER tiếp tục retention policy theo createdAt của module gốc. Khi hết hạn,
queue/detail/history không trả case; replay trả REPORT_EXPIRED nếu row còn lưu vật lý. Lệnh/task
prune_violation_reports xóa case/sourceContext và các ReportDecision hết hạn, kể cả intake đã tắt;
không xóa/sửa report grading hoặc nội dung gốc. Không log certificate/details hoặc reporter identity.

REPORT_CONSENT_REQUIRED yêu cầu shareCertificateDetails=true. Các lỗi chung AUTH_REQUIRED/FORBIDDEN,
NOT_FOUND, VALIDATION_INVALID, FEATURE_DISABLED, RATE_LIMITED, CONFLICT, REPORT_EXPIRED và provider
vẫn theo registry. Không trả kết quả thành công giả khi không đọc được public source. Test SQLite/native
mocks xác minh quyền/data/retention/rollback, không xác minh fraud thật hoặc PostgreSQL row-lock races.

## Nội dung tìm mua

Public buying post và private seller proposal có API riêng trong [BUYING_MESSAGE_REPORTS](BUYING_MESSAGE_REPORTS.md). Quyền review_proposal_reports độc lập với review_certificate_reports; hai loại private dùng deadline cố định, không cấp quyền xem chéo dữ liệu nguồn.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

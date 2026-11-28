[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Báo cáo bài tìm mua và đề nghị đáng ngờ

Người dùng có thể gửi phản ánh về bài tìm mua đang công khai. Chủ bài tìm mua còn có thể chủ động
chia sẻ một đề nghị riêng tư đã nhận để admin có quyền xử lý. Hồ sơ thuộc module moderation, dùng
chung hàng đợi, quyết định và ngân sách chống spam của [VIOLATION_REPORTS](VIOLATION_REPORTS.md).
Đây là thao tác chính thức; không yêu cầu nhà cung cấp bên ngoài và không gửi tin nhắn ra ngoài.

## Điều kiện và phạm vi

reportBuyingRequest nhận requestId của bài OPEN, chủ bài active và module buying_requests đang bật.
Tài khoản active, bao gồm seller, được báo cáo nội dung công khai; không được tự báo cáo bài của mình.
Server xác định người bị phản ánh từ chủ bài. Không nhận user ID, email hoặc username làm selector.
Case dùng targetKind=BUYING_REQUEST và targetReference là ID thập phân của bài. sourceContext chỉ
gồm source_kind, source_reference, source_revision; không sao chép tiêu đề hoặc nội dung bài.

reportReceivedSellerProposal chỉ dành cho **chủ bài đã nhận đề nghị**. Seller gửi đề nghị, seller khác,
customer khác và admin đều không được dùng mutation này để đọc hoặc chia sẻ hộ nội dung. Các ID ngoài
phạm vi hoặc không tồn tại trả cùng NOT_FOUND. Không có quyền admin bỏ qua điều kiện người nhận.

Đề nghị phải ACTIVE, store active/không suspended, chủ store active và vẫn có role SELLER, như điều
kiện xem đề nghị của người nhận. Đóng bài không hủy quyền đọc đề nghị đã nhận còn ACTIVE. Đề nghị
WITHDRAWN chỉ còn tombstone ở API tìm mua, không thể được lấy lại để tạo báo cáo mới. Tạo báo cáo
không rút đề nghị, đóng bài, khóa account, pause store hoặc phát sinh order/payment/activity.

## API

Hai mutation trả ViolationReportResult: ok:Boolean!, changed:Boolean!, report nullable và errors:[Issue!]!.
ok=true xác nhận đã lưu hồ sơ, không xác nhận cáo buộc đúng. Các field sau đều req/không null, không
có default và không nhận chuỗi rỗng sau chuẩn hóa.

| Input | Kiểu | Mutation / giới hạn / ví dụ |
|---|---|---|
| requestId | ID! | reportBuyingRequest; số nguyên dương signed-64-bit, ví dụ "12" |
| proposalId | ID! | reportReceivedSellerProposal; số nguyên dương signed-64-bit, ví dụ "31" |
| shareProposalDetails | Boolean! | Chỉ private proposal; phải true, kể cả retry |
| reason | String! | Cả hai; FRAUD, SPAM, ABUSE, PERSONAL_DATA hoặc OTHER |
| details | String! | Cả hai; tối đa publicConfig.reporting.detailsMaxLength Unicode code point trước/sau chuẩn hóa |
| clientReference | UUID! | Cả hai; client sinh và giữ nguyên khi retry, ví dụ 01a1a9ec-b2c3-4ad5-8e6f-12950de09c13 |

ID chỉ nhận chữ số ASCII, tối đa 19 chữ số và không vượt 9223372036854775807; bỏ số 0 đứng đầu
khi chuẩn hóa. Details chuẩn hóa NFC, CRLF/CR thành LF và trim; từ chối control/surrogate ngoài
LF/tab. Không có preset do client chọn, URL fetch, attachment, HTML thực thi hoặc nhập sourceContext.
Đề nghị đã được chuẩn hóa theo bodyMaxLength của buying_requests; snapshot vẫn phải thỏa giới hạn
này, tối đa 5000 code point. Khi policy nhỏ hơn nội dung cũ, báo cáo mới bị từ chối thay vì cắt nội dung.

```graphql
mutation ReportPublicBuyingPost($requestId: ID!, $reference: UUID!) {
  reportBuyingRequest(
    requestId: $requestId
    reason: "FRAUD"
    details: "Please review the public buying message."
    clientReference: $reference
  ) {
    ok
    report { id targetKind targetReference status revision }
    errors { code field message }
  }
}
```

reason là String; client có thể dùng variable String! cho trường này.

```graphql
mutation ReportReceivedOffer($proposalId: ID!, $reference: UUID!) {
  reportReceivedSellerProposal(
    proposalId: $proposalId
    shareProposalDetails: true
    reason: "FRAUD"
    details: "Please review this received seller offer."
    clientReference: $reference
  ) {
    ok
    report { id targetKind sourceContext privateExpiresAt status revision }
    errors { code field message }
  }
}
```

submitViolationReport hỗ trợ BUYING_REQUEST với targetReference là ID bài. Generic mutation không
nhận consent, nên không tạo được SELLER_PROPOSAL; phải dùng reportReceivedSellerProposal.

## Dữ liệu private được chia sẻ

shareProposalDetails=true là đồng ý gửi đúng nội dung đề nghị được chọn tới reviewer có quyền riêng.
Client cần hiển thị nội dung/phạm vi này trước khi người nhận gửi. Case không mở quyền đọc cả inbox,
không đính kèm các đề nghị khác, body/tiêu đề bài mua, contact, ảnh hoặc lịch sử tài khoản.

| sourceContext SELLER_PROPOSAL | Ý nghĩa |
|---|---|
| source_kind | SELLER_PROPOSAL |
| proposal_id / request_id | Đề nghị được chọn và bài mà chính caller sở hữu |
| source_revision | Revision của đề nghị tại thời điểm chia sẻ |
| body | Một nội dung đề nghị, plain text; hiển thị phải escape |
| sharing_consent | true; đồng ý chia sẻ khi tạo hồ sơ |
| sharing_expires_at | ISO deadline cố định, khớp privateExpiresAt |

Target reference là ID đề nghị. Subject là chủ store tại lúc tiếp nhận, không do client nhập;
sourceActorId=null. Reporter chỉ nhận projection của chính case, không reporterId/subjectId.
Snapshot có thể chứa dữ liệu người gửi đã viết trong body; không tự trích contact hay đi theo URL.
Người dùng nên chỉ gửi phản ánh cần thiết; không thêm secret hoặc giấy tờ vào details.

## Quyền đọc và quyết định

Owner đọc bằng myViolationReports/myViolationReport trong thời hạn lưu. Admin cần role ADMIN và
moderation.review_violation_reports. Với SELLER_PROPOSAL, còn cần
moderation.review_proposal_reports, độc lập quyền review_certificate_reports. Quyền review private
không tự cấp quyền xem account contact hoặc xem trực tiếp các đề nghị khác.

Reporter và subject không được đọc qua admin queue/detail/history hoặc tự quyết định case của mình,
kể cả sau khi được cấp role/quyền admin. Queue lọc trước phân trang. Lọc rõ SELLER_PROPOSAL khi thiếu
quyền riêng trả AUTH_FORBIDDEN; detail/history ngoài scope trả NOT_FOUND. Public BUYING_REQUEST
không yêu cầu private permission nhưng vẫn áp dụng conflict. Không tự cấp quyền cho staff hiện có.

reviewViolationReport giữ OPEN → IN_REVIEW → CONFIRMED/DISMISSED hoặc OPEN → terminal; expectedRevision
bắt buộc, quyết định và audit commit chung. CONFIRMED chỉ kết luận phản ánh trong hồ sơ. Quyết định
không tự sửa/xóa nội dung, cấm tài khoản, gửi thông báo hoặc chứng minh giao dịch đã xảy ra.

## Cấu hình, retry và xóa

| Cấu hình server | Mức / default | Tác dụng |
|---|---|---|
| POLICY_MODERATION_ENABLED | Boolean / def / true | Cổng nhận báo cáo mới |
| POLICY_BUYING_REQUESTS_ENABLED | Boolean / def / true | Cổng nguồn bài và đề nghị |
| POLICY_MODERATION_PROPOSAL_REPORTS_ENABLED | Boolean / def / false | Cho phép người nhận chia sẻ đề nghị riêng tư |
| POLICY_MODERATION_RETENTION_DAYS | Int / def / 180 | 1..3650 ngày; chụp fixed private deadline lúc tạo SELLER_PROPOSAL |

publicConfig.reporting.proposalReportsEnabled chỉ true khi cả ba cổng bật. Biến boolean nhận đúng
định dạng policy của dự án; client không override được cổng hoặc giới hạn. Khởi tạo env/migration
theo [VIOLATION_REPORTS](VIOLATION_REPORTS.md); không sửa giá trị env đang có hoặc tự bật private intake.

Private expiry áp dụng mọi trạng thái. Thay retention policy sau đó không kéo dài/rút ngắn deadline
đã chụp, không khôi phục consent hết hạn. Case/history hết hạn không đọc được trước khi cleanup.
prune_violation_reports xóa case và decisions, không xóa bài/đề nghị nguồn. Báo cáo public BUYING_REQUEST
tiếp tục dùng cutoff createdAt/policy như các nguồn công khai cũ. Migration bảo toàn payload,
snapshot/deadline, nonce, revision và decisions của report cũ, không tạo báo cáo tự động.

Unique reporter/clientReference và ngân sách report dùng chung cho mọi kind. Retry đúng payload trả
original case/snapshot, không đọc lại nguồn hoặc tiêu hao quota, kể cả nguồn đã đóng/rút/xóa hay intake
đã tắt. Consent true vẫn bắt buộc trên private retry. Source rút sau khi chia sẻ không xóa snapshot
trong hồ sơ còn hạn. Payload khác trả CONFLICT; nonce còn trong DB nhưng hết hạn trả REPORT_EXPIRED.
Sau xóa vật lý không còn bảo đảm dedup; client không tự đổi nonce hoặc gửi lặp vô hạn.

Khóa actor rồi post → store → proposal giữ thứ tự tương thích thao tác tìm mua, tránh snapshot một
đề nghị vừa rút trong cùng giao dịch. Ngân sách/case/snapshot commit chung; đọc report không fetch
lại inbox hoặc gọi Saleor. Test SQLite không thay kiểm chứng row locking/concurrency trên PostgreSQL.

## Mã lỗi

| Code | Xử lý |
|---|---|
| AUTH_REQUIRED / AUTH_FORBIDDEN | Kiểm tra session active, ownership/conflict và quyền reviewer |
| REPORT_MESSAGE_CONSENT_REQUIRED | Người nhận phải đồng ý shareProposalDetails=true |
| NOT_FOUND | Nguồn không tồn tại, không còn hợp lệ hoặc ngoài scope; không dùng để dò private proposal |
| FEATURE_DISABLED | Intake hoặc module nguồn đang tắt |
| VALIDATION_INVALID | Sửa ID, reason, details, UUID hoặc nội dung nguồn vượt policy |
| CONFLICT | Nonce/payload khác hoặc revision quyết định đã thay đổi |
| RATE_LIMITED | Chờ cửa sổ ngân sách chung, không thay nonce để vượt quota |
| REPORT_EXPIRED | Hồ sơ đã hết thời hạn; không tự gửi lại cáo buộc |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa cấu trúc GraphQL theo schema |
| INTERNAL_ERROR | Response chưa xác định; đọc lại hoặc retry cùng payload/nonce |

Không có warning thành công riêng. Lỗi mạng có thể xảy ra sau commit; API không bảo đảm response
tới client. Chưa có private chat, tin nhắn hai chiều hoặc report toàn bộ hội thoại qua module này.

## Xử lý nội dung nguồn

[BUYING_MESSAGE_MODERATION](BUYING_MESSAGE_MODERATION.md) cung cấp thao tác admin rõ ràng để ẩn/hiện nguồn; report decision không tự gọi thao tác này. Bài/proposal bị ẩn không nhận report mới; snapshot case đã chia sẻ không thay đổi. Quyền xử lý private proposal vẫn cần retained consented report và quyền riêng, không cấp quyền mở inbox.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

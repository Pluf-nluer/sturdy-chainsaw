[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Grading delay and missing-card inquiries

Module `apps.grading.cases` phục vụ F080: người gửi mở hồ sơ hỗ trợ khi việc grading bị chậm hoặc có lo ngại thất lạc, cung cấp thêm thông tin, xem phản hồi và kết luận điều tra. Đây là hồ sơ riêng tư giữa owner và nhân viên có quyền xử lý, không phải bình luận công khai hoặc activity tracking.

Hồ sơ hỗ trợ là **yêu cầu điều tra**, không tự chứng minh thẻ đã mất/được tìm thấy. Kết luận do nhân viên ghi nhận; API không liên hệ tổ chức grading/carrier để xác minh. RESOLVED không tự đổi trạng thái shipment, xác nhận custody/grade, giải phóng phân bổ, hủy dịch vụ, hoàn tiền hoặc bồi thường. Rút yêu cầu hỗ trợ cũng không hủy hồ sơ grading. Các hành động nghiệp vụ đó cần đi qua module tương ứng và bằng chứng/quyền riêng.

## Phạm vi và quyền

Chỉ mở yêu cầu cho hồ sơ của chính người gửi đã đạt RECEIPT_CONFIRMED, BATCHED, SENT_TO_GRADER hoặc AT_GRADER. Sai lệch ở bản tiếp nhận chưa xác nhận phải dùng luồng DISPUTE của [GRADING_RECEIPTS](GRADING_RECEIPTS.md); không bỏ qua bước đối soát bằng cách mở case này.

Mỗi submission có tối đa một case OPEN/IN_REVIEW. Khi case kết thúc, người gửi có thể mở case mới có tham chiếu mới nếu thực sự có vấn đề mới. Không cần tách một hồ sơ hỗ trợ theo từng thẻ; nội dung details/message dùng mã thẻ của hồ sơ để mô tả chính xác đối tượng cần kiểm tra.

| Thao tác | Quyền |
|---|---|
| Mở yêu cầu, đọc danh sách/chi tiết/lịch sử | Account đang hoạt động, owner lấy từ session; chỉ dữ liệu của mình |
| Bổ sung thông tin/rút yêu cầu | Owner, case còn OPEN/IN_REVIEW và đúng revision |
| Xem/xử lý tất cả case | ADMIN đang hoạt động và `grading.review_grading_cases` |
| Tự review case của mình | Bị từ chối, kể cả khi là reviewer |

Quyền batch, receive, review đăng ký hoặc quản lý gói không thay thế permission case. Không nhận ownerId/actorId/role tùy ý từ caller. Case API có cổng riêng, không phụ thuộc guide/submissions/receipts/batches còn bật hay không; vì vậy vẫn có thể xử lý sự cố của hồ sơ cũ khi tạm ngừng tiếp nhận mới. Identity/session vẫn do accounts xác thực.

## Bật và cấp quyền

Giữ nguyên env/dữ liệu, cập nhật source rồi chạy:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

Mặc định không mở API case. Để vận hành:

```dotenv
POLICY_GRADING_CASES_ENABLED=true
```

Chạy up sau khi sửa env để service nhận cấu hình. Cấp quyền qua group hoặc Django shell; không tự nâng role qua public API:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py shell
```

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
reviewer = User.objects.get(username="grading_case_reviewer")
assert reviewer.is_active and reviewer.role == "ADMIN"
reviewer.user_permissions.add(Permission.objects.get(
    content_type__app_label="grading", codename="review_grading_cases"
))
```

Username là ví dụ, thay bằng nhân sự đã được phê duyệt. Account admin local là superuser theo Django nhưng vẫn tuân theo local-only authentication. Session/CSRF theo [ACCOUNTS](ACCOUNTS.md). API ở `POST /graphql/`.

## API và output

| Operation | Ý nghĩa |
|---|---|
| openMyGradingCase(submissionId, clientReference, kind, details) | Owner mở case hoặc đối chiếu kết quả gửi lại |
| myGradingCases(status, kind, first, beforeId) | Trang summary của owner |
| myGradingCase(id) | Chi tiết case, details và snapshot lúc mở |
| myGradingCaseHistory(id, first, beforeId) | Timeline owner, không có ghi chú nội bộ/actor ID |
| addMyGradingCaseMessage(id, expectedRevision, message) | Owner cung cấp thêm thông tin cho case đang mở |
| withdrawMyGradingCase(id, expectedRevision, message) | Owner rút yêu cầu hỗ trợ |
| adminGradingCases / adminGradingCase / adminGradingCaseHistory | Reviewer xem danh sách/chi tiết/timeline nội bộ |
| reviewGradingCase | Reviewer tiếp nhận, cập nhật, kết luận hoặc từ chối case |

Summary gồm id, submissionId, kind, status, revision, nextUpdateAt, closedAt, createdAt, updatedAt. Không trả details/context trong trang summary. Chi tiết thêm details và context. Context JSON dùng snake_case, giữ trạng thái/revision hồ sơ, code/tổ chức grading, receipt_id và shipment nếu đã có active batch. Shipment snapshot chỉ có batch_id/code/status/carrier/tracking_number/source=OPERATOR, không sao chép manifest khách khác, destination hoặc handoverNote nội bộ.

Context là dữ liệu đã biết **lúc mở yêu cầu**, không tự đổi theo shipment; đọc [GRADING_BATCHES](GRADING_BATCHES.md) nếu cần trạng thái lô hiện tại và quyền tương ứng. Case không tạo hoặc công bố chứng cứ mới từ thông tin client. Các ảnh/biên bản gốc vẫn do module tiếp nhận/lô kiểm tra quyền.

History owner gồm id, status, reason, message, revision, nextUpdateAt, createdAt. Admin detail/summary thêm ownerId; history admin thêm actorId và internalNote. Message của reviewer hiển thị cho owner, vì vậy không dùng message để lưu dữ liệu liên hệ/công việc nội bộ. internalNote không có trên schema owner và không được đưa vào context.

## Hợp đồng input

`req`: bắt buộc, không null; `def`: server mặc định khi bỏ qua; `opt`: có thể bỏ qua/null theo bảng. Input text def bỏ qua dùng chuỗi rỗng; null tường minh bị từ chối.

| Trường | Kiểu / chế độ | Mặc định / giới hạn / ví dụ |
|---|---|---|
| submissionId | ID / req khi mở | Hồ sơ grading của owner; số nguyên dương signed 64-bit |
| clientReference | UUID / req khi mở | UUID mới cho một yêu cầu; giữ nguyên UUID/payload khi retry |
| kind | String / req khi mở | DELAYED hoặc MISSING; do người gửi lựa chọn, không phải kết luận điều tra |
| details | String / req khi mở | 1–detailsMaxLength, ví dụ `Please investigate the delayed grading update for card-001.` |
| id | ID / req khi đọc/xử lý | ID GradingCase, không phải submission/batch/receipt ID |
| expectedRevision | Int / req khi gửi message/rút/review | Revision case hiện tại, từ 1; không dùng revision hồ sơ grading |
| message | String / req khi reply/review | 1–messageMaxLength, nội dung có thể cho owner xem |
| message | String / def khi withdraw | `""`, tối đa messageMaxLength |
| status | String / req khi review | IN_REVIEW, RESOLVED, DISMISSED theo state machine |
| reason | String / req khi review | Enum tương ứng status bên dưới |
| internalNote | String / def khi review | `""`, tối đa messageMaxLength; chỉ reviewer đọc |
| nextUpdateAt | DateTime / opt khi review | Null/bỏ qua: không đặt hoặc xóa mốc cập nhật; nếu có phải trong tương lai, trong maxFollowupDays và status=IN_REVIEW |
| status / kind | String / opt lọc danh sách | Null/bỏ qua không lọc; chỉ enum hợp lệ |
| first | Int / def cho page/history | Null/bỏ qua dùng pageSize; giá trị gửi trong 1–pageSize |
| beforeId | ID / opt | Null/bỏ qua là trang đầu; dùng endId làm cursor trang sau |

DateTime phải có timezone. Text normalize NFC, trim, CRLF/CR thành LF, cho newline/tab, chặn control khác/surrogate; giới hạn đếm ký tự Python trước/sau normalize, không đếm grapheme. Client render plain text và escape HTML. Không có upload/chứng từ/base64 hoặc backend fetch URL ở endpoint này. Không đưa password, token, dữ liệu thanh toán hoặc giấy tờ cá nhân không cần thiết vào details/message.

nextUpdateAt là mốc nhân viên dự kiến cập nhật tiếp theo, không phải thời hạn grading/SLA được đảm bảo. Client có thể hiển thị mốc này; module không tự gửi email/SMS, tạo thông báo bên ngoài hoặc tự đóng case khi tới hạn. Review là giá trị mới hoàn chỉnh cho mốc này: bỏ qua/null sẽ xóa nextUpdateAt trước đó, không phải giữ nguyên. Reply owner giữ nguyên mốc reviewer đã đặt.

## State machine và lý do

| Từ | Tới / actor | Reason hợp lệ |
|---|---|---|
| Chưa có | OPEN / owner | OWNER_OPENED do server ghi |
| OPEN hoặc IN_REVIEW | IN_REVIEW / reviewer | ACKNOWLEDGED, UPDATE_REQUESTED, STATUS_UPDATE |
| OPEN hoặc IN_REVIEW | RESOLVED / reviewer | LOCATION_CONFIRMED, PROGRESS_CONFIRMED, INVESTIGATION_COMPLETED |
| OPEN hoặc IN_REVIEW | DISMISSED / reviewer | DUPLICATE, NO_ISSUE, INSUFFICIENT_INFORMATION |
| OPEN hoặc IN_REVIEW | Giữ status / owner reply | OWNER_MESSAGE do server ghi |
| OPEN hoặc IN_REVIEW | WITHDRAWN / owner | OWNER_WITHDREW do server ghi |

RESOLVED/DISMISSED/WITHDRAWN là terminal, có closedAt; không mở lại/sửa kết luận hoặc thêm message. Reviewer phải cung cấp message giải thích không rỗng. Người gửi đọc kết luận và có thể mở case khác nếu có vấn đề mới, không dùng UUID mới để gửi trùng case đang mở.

Review chỉ ghi nhận trạng thái **hỗ trợ**. LOCATION_CONFIRMED là lời kết luận reviewer kèm giải thích; không cập nhật vị trí kho, tracking, batch, grading score, chứng nhận hoặc tiền. Withdrawal chỉ dừng inquiry; shipment và quyền sở hữu thẻ giữ nguyên theo nghiệp vụ gốc. Nhân viên cần thực hiện thao tác vận hành riêng khi có kết quả điều tra.

## Ví dụ sử dụng

Owner đã đăng nhập, chọn đúng submission của mình đang ở giai đoạn nhận thực tế trở đi, tạo UUID rồi gửi:

```graphql
mutation Open($ref: UUID!) {
  openMyGradingCase(
    submissionId: "12", clientReference: $ref, kind: "DELAYED",
    details: "Please investigate the delayed grading update for card-001."
  ) {
    ok changed
    case { id submissionId kind status revision context createdAt }
    errors { code field message }
  }
}
```

Thay ID bằng hồ sơ thực. Nếu mất response, gửi lại đúng UUID/payload, không tự đổi UUID. Owner đọc danh sách và phản hồi:

```graphql
query {
  myGradingCases(first: 10) {
    items { id submissionId kind status revision nextUpdateAt closedAt }
    hasNextPage endId
  }
  myGradingCase(id: "7") { details context status revision }
  myGradingCaseHistory(id: "7", first: 10) {
    items { status reason message revision nextUpdateAt createdAt }
    hasNextPage endId
  }
}
```

Reviewer đăng nhập bằng quyền case riêng, tiếp nhận và yêu cầu bổ sung:

```graphql
mutation Review($next: DateTime!) {
  reviewGradingCase(
    id: "7", expectedRevision: 1,
    status: "IN_REVIEW", reason: "UPDATE_REQUESTED",
    message: "Please clarify when you last received a grading update.",
    internalNote: "Internal verification reference, not visible to the owner.",
    nextUpdateAt: $next
  ) {
    ok changed case { status revision nextUpdateAt }
    errors { code field message }
  }
}
```

$next phải trong khoảng follow-up cho phép tính từ thời điểm gọi. Owner gửi bổ sung sau khi đọc revision mới nhất:

```graphql
mutation {
  addMyGradingCaseMessage(
    id: "7", expectedRevision: 2,
    message: "The last update was received before the expected service window."
  ) {
    ok changed case { status revision nextUpdateAt }
    errors { code field message }
  }
}
```

Reviewer có thể tiếp tục IN_REVIEW với STATUS_UPDATE hoặc đóng case sau khi điều tra bằng RESOLVED/DISMISSED và reason phù hợp. Ví dụ sau là kết luận nhập bởi nhân viên, không khẳng định backend đã xác minh với grader:

```graphql
mutation {
  reviewGradingCase(
    id: "7", expectedRevision: 3,
    status: "RESOLVED", reason: "PROGRESS_CONFIRMED",
    message: "The operator checked the progress and communicated the investigation outcome.",
    internalNote: "Internal investigation record."
  ) {
    ok changed case { status revision closedAt }
    errors { code field message }
  }
}
```

Nếu không cần hỗ trợ nữa và case còn mở, owner dùng withdrawMyGradingCase với revision hiện tại; không gọi sau case đã RESOLVED:

```graphql
mutation {
  withdrawMyGradingCase(id: "7", expectedRevision: 2, message: "No further assistance is needed.") {
    ok changed case { status revision closedAt }
    errors { code field }
  }
}
```

ID/revision trong các ví dụ là minh họa, không phải chuỗi thao tác tất cả cùng hợp lệ trên một case terminal.

## Retry, quota và cập nhật đồng thời

Open unique theo owner/clientReference; digest gồm submissionId, kind và details đã normalize. Cùng UUID/payload trả case hiện tại changed=false, không tạo event/quota hoặc mở lại case đã đóng. Payload khác cùng UUID trả CONFLICT. Khi case còn lưu vật lý nhưng đã hết retention, replay trả GRADING_CASE_EXPIRED; không tự dùng UUID mới để resubmit. Sau xóa vật lý không còn bảo đảm idempotency của UUID cũ.

Reply/review/withdraw yêu cầu expectedRevision. Hai cập nhật cùng revision chỉ một lần commit; bên còn lại phải đọc lại history. Mất response có thể xảy ra sau commit: không tự thay revision rồi gửi lại message/kết luận vì có thể tạo nội dung trùng. WITHDRAWN được gọi lại với revision hiện tại trả changed=false; revision cũ vẫn CONFLICT. Không có replay thành công giả cho review/message chưa lưu.

Quota mở case và quota message owner là hai fixed window riêng theo actor, cùng windowSeconds. Replay open không tiêu thêm; write lỗi/audit lỗi rollback cả quota. maxOpenCases tính OPEN/IN_REVIEW theo owner, ngoài constraint một active case/submission. maxUpdates giới hạn tổng số event khi reply/tiếp tục IN_REVIEW; khi chạm giới hạn vẫn cho phép RESOLVED/DISMISSED hoặc owner WITHDRAWN để không khóa việc kết thúc case. Một terminal event có thể làm history đạt maxUpdates+1.

Write khóa actor rồi case; mở case khóa submission để chụp context và chống mở đồng thời. Không khóa batch sau submission vì shipment write dùng thứ tự ngược; snapshot lấy từ dữ liệu đã commit trong lúc submission được khóa. Case/status/event/quota commit chung. SQLite tests không chứng minh row locking PostgreSQL hoặc exactly-once qua mạng.

## Cấu hình và retention

Manifest duy nhất `backend/config/modules/grading_cases.toml`, giá trị từ `.env`; client đọc hướng dẫn qua publicConfig.gradingCases. Không override policy qua request.

| POLICY_GRADING_CASES_* | Mặc định | Giới hạn |
|---|---:|---|
| ENABLED | false | true/false, độc lập các cổng grading khác |
| DETAILS_MAX_LENGTH | 3000 | 1–5000 |
| MESSAGE_MAX_LENGTH | 1000 | 1–2000, áp cho message và internalNote |
| PAGE_SIZE | 20 | 1–100, mặc định và tối đa |
| MAX_OPEN_CASES | 5 | 1–100 |
| CASES_PER_WINDOW | 5 | 1–100 |
| MESSAGES_PER_WINDOW | 20 | 1–100 |
| MAX_UPDATES | 100 | 1–1000, không chặn terminal closure |
| WINDOW_SECONDS | 3600 | 1–86400 |
| CLOSED_RETENTION_DAYS | 365 | 1–3650, tính từ closedAt |
| MAX_FOLLOWUP_DAYS | 30 | 1–90 |

OPEN/IN_REVIEW không tự hết hạn hay bị xóa vì điều tra kéo dài; operator phải theo dõi/xử lý active case. Case terminal còn được đọc khi closedAt ≥ now-retention, bị ẩn khỏi API khi vượt hạn dù worker chưa chạy. Thời hạn này là retention của **hồ sơ hỗ trợ**, không phải chính sách lưu thẻ vật lý hay việc tự động xử lý thẻ sau grading; không bật grading.retention_policy_approved hoặc áp mặc định 7 ngày cho thẻ.

Celery beat gửi prune_grading_cases hằng ngày lúc 11:00 Asia/Bangkok (04:00 UTC), queue cxtra. Cleanup chạy cả khi cổng case tắt, chỉ xóa terminal case quá retention và timeline của nó; không xóa submission, batch, receipt, ảnh chứng từ hoặc active case. Có thể chạy đồng bộ:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py prune_grading_cases
```

Case/event dùng database nghiệp vụ fuzzy-pancake, không SQLite activity, và được backup cùng database đó. Owner/actor/submission FK PROTECT giữ liên kết khi case còn tồn tại. Không có public delete hoặc attachment mới. Chính sách vận hành cần tính dữ liệu trong backup và tránh đưa thông tin không cần thiết vào nội dung hỗ trợ. Không gắn collector ngầm, không tạo consent activity hoặc tự gửi tin ra dịch vụ ngoài.

## Lỗi

| Code | Ý nghĩa / xử lý |
|---|---|
| AUTH_REQUIRED / AUTH_FORBIDDEN | Account hoạt động, đúng owner/reviewer; không tự review |
| FEATURE_DISABLED | Cổng case tắt |
| NOT_FOUND | ID ngoài scope/không tồn tại hoặc case đã hết retention |
| VALIDATION_INVALID | Sửa ID/kind/text/reason/revision/follow-up |
| GRADING_CASE_INELIGIBLE | Chưa tới giai đoạn nhận thực tế đã xác nhận; dùng intake dispute nếu phù hợp |
| GRADING_CASE_ACTIVE | Đọc case đang mở của submission thay vì mở trùng |
| GRADING_CASE_LIMIT | Đạt giới hạn active case theo owner |
| GRADING_CASE_UPDATE_LIMIT | Đạt giới hạn cập nhật; vẫn cho phép đóng/rút case |
| GRADING_CASE_STATE | Case terminal không cho thêm message/quyết định |
| GRADING_CASE_EXPIRED | UUID replay thuộc case đóng đã hết retention; dừng retry tự động |
| RATE_LIMITED | Chờ cửa sổ quota; không đổi UUID để vượt giới hạn |
| CONFLICT | UUID khác payload hoặc revision cũ |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa hợp đồng GraphQL |
| INTERNAL_ERROR | Đối chiếu case/history trước khi retry |

Mutation có ok/changed/case/errors, query lỗi dùng top-level errors và extensions.code. HTTP 200 không đủ kết luận thành công. Lỗi mạng có thể xảy ra sau commit mà không có JSON trả về; giữ UUID/payload và đọc history để xác nhận. Không có warning thành công riêng. Xem [ERRORS](../ERRORS.md).

## Chọn chặng vận chuyển

[GRADING_SHIPMENT_CASES](GRADING_SHIPMENT_CASES.md) bổ sung openGradingShipmentCase và shipmentLeg summary/filter cho owned outbound, international return và MANUAL domestic return. Context cần explicit consent, không copy private proof/address và giữ theo case retention độc lập source. API general cũ giữ digest/context cũ và summary GENERAL.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

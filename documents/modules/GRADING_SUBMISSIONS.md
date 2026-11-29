[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Grading submission registration

Module `apps.grading.submissions` tiếp nhận **hồ sơ đăng ký** gửi thẻ tới nền tảng trung gian. Người dùng khai từng thẻ, chọn gói đang hiệu lực, xác nhận trách nhiệm và gửi hồ sơ. Reviewer xét duyệt trước khi hướng dẫn người dùng gửi thẻ. Tiến độ và chi tiết chỉ owner hoặc reviewer có quyền đọc.

Đây là luồng đăng ký trước bàn giao vật lý. `READY_TO_SEND` chỉ là được phép gửi, **không phải kho đã nhận thẻ**. Ảnh/chứng từ tiếp nhận và xác nhận thẻ thực nhận được xử lý riêng ở [GRADING_RECEIPTS](GRADING_RECEIPTS.md), không qua thao tác review hồ sơ. Luồng đăng ký không gom lô, gửi shipment quốc tế, cấp điểm/chứng chỉ, thanh toán hoặc hoàn tiền. Các thông tin đó không được báo thành công giả. Hủy qua API chỉ được thực hiện trước READY_TO_SEND; sau mốc này phải liên hệ operator theo chính sách đã công bố.

## Chuẩn bị vận hành

API mặc định tắt. Giữ env và dữ liệu, cập nhật source rồi chạy:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

Trước khi bật, operator phải chuẩn bị gói đang hiệu lực bằng [GRADING_SERVICE_GUIDE](GRADING_SERVICE_GUIDE.md), điểm tiếp nhận có thật và điều khoản về đóng gói, thời gian gửi, vận chuyển, lưu giữ, xử lý sau mốc không thể hủy và liên hệ hỗ trợ. Không dùng địa chỉ hoặc giá minh họa làm thông tin vận hành. Các giá trị env dưới đây là ví dụ cấu trúc, cần thay nội dung bằng chính sách thực:

```dotenv
POLICY_GRADING_SUBMISSIONS_ENABLED=true
POLICY_GRADING_SUBMISSIONS_TERMS_VERSION=intake-v1
POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS=Wait for READY_TO_SEND; use the receiving location and contact confirmed by the operator.
POLICY_GRADING_SUBMISSIONS_RESPONSIBILITY_NOTICE=Read the published packing, shipping, custody, storage and cancellation responsibilities before accepting.
```

Hướng dẫn thực phải có địa chỉ/điểm tiếp nhận và liên hệ thực tế của operator. File env dùng giá trị một dòng; không đặt credential hoặc thông tin riêng của một khách hàng ở đây vì cấu hình được công khai qua publicConfig. Cập nhật termsVersion mỗi lần sửa điều khoản/hướng dẫn; chạy `up` để service nhận cấu hình. Cấu hình bật nhưng thiếu hướng dẫn hoặc trách nhiệm sẽ bị từ chối ngay lúc khởi động.

## Quyền truy cập

| API | Quyền |
|---|---|
| publicConfig.gradingSubmissions | Public, chỉ thông tin hướng dẫn/giới hạn, không có hồ sơ |
| submitMyGradingSubmission | Bất kỳ tài khoản fuzzy-pancake đang hoạt động; owner lấy từ session |
| myGradingSubmissions / myGradingSubmission / myGradingSubmissionHistory | Owner đang hoạt động, chỉ dữ liệu của mình |
| cancelMyGradingSubmission | Owner, đúng revision, trước mốc được phép gửi |
| adminGradingSubmissions / adminGradingSubmission / adminGradingSubmissionHistory | ADMIN đang hoạt động và `grading.review_grading_submissions` |
| reviewGradingSubmission | Quyền reviewer như trên; self-review chỉ trong ngoại lệ Persona fuzcake/grant ở mục GradeSubmit |

Không nhận ownerId/actorId/role từ client. Permission quản lý gói `grading.manage_service_packages` không cấp quyền đọc hồ sơ. Staff/role ADMIN riêng lẻ không đủ. Không có public lookup bằng clientReference hoặc ID thẻ. Admin local là superuser theo Django nhưng vẫn tuân thủ local-only authentication.

Đối với nhân sự khác, operator cấp quyền qua group hoặc Django shell:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py shell
```

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
reviewer = User.objects.get(username="grading_reviewer")
assert reviewer.is_active and reviewer.role == "ADMIN"
reviewer.user_permissions.add(Permission.objects.get(
    content_type__app_label="grading", codename="review_grading_submissions"
))
```

Thay username bằng account admin đã được phê duyệt; module không tạo reviewer hoặc nâng role qua API. Xác thực session/CSRF theo [ACCOUNTS](ACCOUNTS.md). Tất cả operation dùng `POST /graphql/`.

## Trường input

`req`: bắt buộc; `def`: server mặc định khi bỏ qua; không có quyền thay đổi cấu hình server qua input. Các trường req không nhận null. Các String def bỏ qua dùng chuỗi rỗng; gửi null tường minh bị từ chối.

| Trường | Kiểu / chế độ | Mặc định, giới hạn và ví dụ |
|---|---|---|
| clientReference | UUID / req khi gửi | UUID mới cho một hồ sơ; giữ nguyên để retry |
| packageCode | String / req | Code gói public đang hiệu lực, ví dụ `example-standard` |
| expectedPackageRevision | Int / req | Revision vừa xem trong guide, số dương 32-bit; không tự dùng revision mới sau CONFLICT |
| cards | List<SubmissionCardInput> / req | 1–maxCards, một entry cho **một thẻ vật lý**, không có quantity |
| termsVersion | String / req | Phiên bản đang công bố, tối đa 64 ký tự |
| acceptedTerms | Boolean / req | Phải true sau khi người dùng chủ động đồng ý; không suy ra từ consent activity |
| id | ID / req khi đọc/hủy/xét duyệt | ID hồ sơ, số nguyên dương signed 64-bit; không phải UUID retry hoặc Saleor ID |
| expectedRevision | Int / req khi hủy/xét duyệt | Revision hồ sơ hiện tại, từ 1; khác expectedPackageRevision |
| status | String / req khi xét duyệt | IN_REVIEW, READY_TO_SEND hoặc REJECTED theo state machine |
| reason | String / req khi xét duyệt | Enum tương ứng status bên dưới |
| message | String / def khi xét duyệt | Mặc định `""`; tối đa messageMaxLength; READY_TO_SEND/REJECTED bắt buộc không rỗng |
| first | Int / def khi phân trang | Bỏ qua/null dùng pageSize; gửi trong 1–pageSize |
| beforeId | ID / opt khi phân trang | Bỏ qua/null là trang đầu; dùng endId trang trước |
| status | String / opt khi lọc danh sách | Bỏ qua/null không lọc; chỉ trạng thái trong state machine |

Mỗi `SubmissionCardInput` có:

| Trường | Kiểu / chế độ | Mặc định / giới hạn / ví dụ |
|---|---|---|
| reference | String / req | 1–64 ký tự, nhãn do người gửi đặt, unique trong hồ sơ; `card-001` |
| name | String / req | 1–150 ký tự; `English card` |
| declaredValue | Decimal / req | Không âm, cùng currency với gói; tối đa 12 chữ số phần nguyên; ví dụ chuỗi `"80.00"` |
| setName | String / def | `""`, tối đa 120 ký tự |
| number | String / def | `""`, tối đa 80 ký tự |
| language | String / def | `""`, tối đa 40 ký tự |
| notes | String / def | `""`, tối đa 500 ký tự; tình trạng/nhận dạng do người gửi khai |

Reference chỉ là nhãn khai báo, không chứng minh sở hữu/thẻ tồn tại hoặc kho đang giữ thẻ; không liên kết tự động sang inventory. Không gửi ảnh/base64/URL chứng từ hoặc thông tin thanh toán ở các trường này. Văn bản normalize NFC, trim, CRLF/CR thành LF, cho newline/tab nhưng từ chối control khác/surrogate. Giới hạn đếm ký tự Python trước/sau normalize. Client render plain text và escape HTML.

Decimal gửi bằng JSON string; VND không có phần lẻ, USD/EUR tối đa hai số thập phân. Không chấp nhận số âm, exponent, NaN/Infinity hoặc tự làm tròn. Server kiểm tra số thẻ tối thiểu của gói và giá trị khai báo **từng thẻ** so với maximumDeclaredValue. Phí dự kiến là feePerCard × số thẻ + handlingFee, chưa gồm excludedFees; không phải hóa đơn hoặc giá được giữ chỗ.

## Dữ liệu và trạng thái

Response chi tiết gồm id, cards, packageSnapshot, policySnapshot, feeTotal, status, revision, canCancel, createdAt, updatedAt. Bản snapshot dùng key snake_case vì là JSON, khác tên field GraphQL bên ngoài. packageSnapshot giữ thông tin gói/revision/giá/nguồn/hiệu lực tại lúc đăng ký; policySnapshot giữ terms_version, accepted_at, intake_instructions, responsibility_notice và cancellation_cutoff. Snapshot không tự đổi khi gói hoặc env đổi. Xem snapshot để biết người gửi đã đọc điều kiện nào, không lấy gói mới ghi đè lịch sử.

Response admin chi tiết có thêm ownerId; response owner không có trường đó. Trang danh sách chỉ có summary id, packageCode, cardCount, status, revision, createdAt, updatedAt; admin summary có ownerId. Không đưa danh sách thẻ/ghi chú vào list summary. History trả id, status, reason, message, revision, createdAt; không lộ reviewer identity cho owner. Message xét duyệt hiển thị cho owner, không phải ghi chú nội bộ bí mật.

| Từ | Tới / actor | Điều kiện |
|---|---|---|
| Chưa có | SUBMITTED / owner | Gói đang public/hiệu lực, revision khớp, đủ điều kiện thẻ, chấp nhận điều khoản hiện tại |
| SUBMITTED | IN_REVIEW / reviewer | reason=REVIEW_STARTED |
| SUBMITTED hoặc IN_REVIEW | READY_TO_SEND / reviewer | reason=INTAKE_APPROVED, message không rỗng, gói và chính sách chưa đổi |
| SUBMITTED hoặc IN_REVIEW | REJECTED / reviewer | reason=INVALID_DETAILS, SERVICE_UNAVAILABLE hoặc OTHER; message không rỗng |
| SUBMITTED hoặc IN_REVIEW | CANCELLED / owner | Đúng revision, chưa được phép gửi |
| CANCELLED | CANCELLED / owner | Đúng revision hiện tại, changed=false |

REJECTED và CANCELLED kết thúc hồ sơ đăng ký. READY_TO_SEND chuyển tiếp sang luồng kho ở GRADING_RECEIPTS; review/cancel đăng ký không được ghi nhận thay cho kho. Không nhận chuyển trạng thái tùy ý, mở lại, sửa thẻ/gói hoặc sửa quyết định cũ. Khi cần sửa hồ sơ đã gửi, owner hủy nếu còn được phép, hoặc reviewer từ chối kèm giải thích; người dùng đọc lại gói/điều khoản rồi gửi hồ sơ mới với UUID mới.

Trước READY_TO_SEND, reviewer phải kiểm tra gói vẫn public/hiệu lực và revision bằng snapshot; nếu khác trả GRADING_PACKAGE_CHANGED. Nếu điều khoản/địa chỉ/hướng dẫn/trách nhiệm hiện tại khác snapshot trả GRADING_INTAKE_POLICY_CHANGED. Không tự áp giá/địa chỉ mới cho hồ sơ cũ. Reviewer có thể từ chối và yêu cầu đăng ký mới sau khi người dùng xác nhận lại. Thao tác review không ghi nhận bàn giao vật lý; operator phải dùng GRADING_RECEIPTS và không dùng trạng thái duyệt gửi làm bằng chứng kho đã nhận hàng.

## Ví dụ luồng gọi

Đọc guide/publicConfig, hiển thị gói, phí chưa bao gồm, điểm tiếp nhận, trách nhiệm và mốc không được hủy. Người dùng chủ động đồng ý rồi app tạo một UUID và gọi:

```graphql
mutation {
  submitMyGradingSubmission(
    clientReference: "3b95b39c-4c97-4f5c-8531-b63c5b7284c2"
    packageCode: "example-standard"
    expectedPackageRevision: 1
    termsVersion: "intake-v1"
    acceptedTerms: true
    cards: [{
      reference: "card-001"
      name: "English card"
      declaredValue: "80.00"
      language: "English"
      notes: "One physical card; condition declared by sender."
    }]
  ) {
    ok changed
    submission { id status revision canCancel cards { reference name declaredValue } feeTotal { amount currency } policySnapshot }
    errors { code field message params }
  }
}
```

Code, revision và số tiền trên là minh họa; gói phải được operator tạo và đang hiệu lực. Chưa gửi thẻ chỉ vì đã nhận SUBMITTED. Nếu request mất response, gửi lại **cùng UUID và payload** để đọc kết quả hiện tại, không tạo UUID mới tự động.

```graphql
query {
  myGradingSubmissions(first: 10) {
    items { id packageCode cardCount status revision }
    hasNextPage endId
  }
  myGradingSubmission(id: "12") {
    id status revision canCancel cards { reference name notes }
    packageSnapshot policySnapshot feeTotal { amount currency }
  }
  myGradingSubmissionHistory(id: "12", first: 10) {
    items { status reason message revision createdAt }
    hasNextPage endId
  }
}
```

Thay ID bằng hồ sơ thực của owner. Reviewer đăng nhập bằng account có permission riêng:

```graphql
query {
  adminGradingSubmissions(status: "SUBMITTED", first: 10) {
    items { id ownerId packageCode cardCount status revision }
    hasNextPage endId
  }
  adminGradingSubmission(id: "12") {
    id ownerId cards { reference name declaredValue }
    packageSnapshot policySnapshot feeTotal { amount currency }
  }
}
```

```graphql
mutation {
  reviewGradingSubmission(
    id: "12", expectedRevision: 1,
    status: "READY_TO_SEND", reason: "INTAKE_APPROVED",
    message: "Approved for shipment under the recorded intake instructions. This is not physical receipt."
  ) {
    ok changed submission { id status revision canCancel }
    errors { code field message }
  }
}
```

Nếu còn SUBMITTED/IN_REVIEW, owner có thể hủy bằng revision mới nhất; ví dụ sau chỉ áp dụng khi hồ sơ vẫn revision=1 và chưa được duyệt gửi:

```graphql
mutation {
  cancelMyGradingSubmission(id: "12", expectedRevision: 1) {
    ok changed submission { id status revision }
    errors { code field message }
  }
}
```

Từ chối dùng reviewGradingSubmission với status=REJECTED, reason phù hợp và message hướng dẫn chỉnh sửa. Không tự hủy/đổi consent activity, không thay account verification hoặc seller status.

## Retry, quota và transaction

Owner/clientReference unique trong database. Digest payload gồm packageCode, expectedPackageRevision, cards đã normalize theo **đúng thứ tự**, và termsVersion. Decimal tương đương như 80/80.0/80.00 được canonicalize. Payload khác cùng reference trả CONFLICT. Retry hợp lệ trả bản hiện tại (kể cả CANCELLED/READY_TO_SEND/REJECTED), changed=false, không tạo event hoặc tiêu quota. Module/account vẫn phải bật/hoạt động, acceptedTerms vẫn phải true, và payload vẫn phải đáp ứng giới hạn đầu vào hiện tại.

Replay dùng currency gốc và tìm hồ sơ trước khi kiểm tra gói/phiên bản điều khoản hiện tại, nên gói đổi giá/hết hạn/ẩn hoặc điều khoản mới không làm tạo hồ sơ trùng. Khi guide tắt, hồ sơ cũ vẫn đọc, hủy và xét duyệt theo cổng submissions; tạo hồ sơ mới cần guide bật và gói hợp lệ.

Hủy/xét duyệt cần revision hiện tại. Sau mất response, đọc lại trạng thái và history; không tự thay revision để ghi đè quyết định mới. Hủy lại CANCELLED với revision mới nhất là no-op, nhưng replay revision cũ vẫn CONFLICT. Review không sửa/ghi lại quyết định terminal; đọc history để xác nhận kết quả.

Write khóa actor, submission rồi package khi cần; thao tác tạo mới khóa package khi lấy snapshot. Quota và event cùng transaction với hồ sơ; lỗi ghi audit rollback thay đổi. Review/cancel tuần tự hóa trên row hồ sơ ở PostgreSQL, unique constraints bảo vệ retry/event revision.

Quota giới hạn số hồ sơ mới theo owner/window, không giới hạn query HTTP. Replay không tiêu quota; lỗi không commit quota. maxOpenSubmissions đếm SUBMITTED/IN_REVIEW/READY_TO_SEND và các trạng thái RECEIPT_REVIEW/RECEIPT_DISPUTED/RECEIPT_CONFIRMED/BATCHED/SENT_TO_GRADER/AT_GRADER. Các hồ sơ đó vẫn đang chờ hoàn tất vòng đời grading; không tự xóa hồ sơ để giải phóng hạn mức. Quản lý vòng đời sau gửi thuộc luồng tiếp nhận kho, không được giả lập bằng đổi trạng thái trực tiếp trong database.

## Cấu hình, lưu dữ liệu và giới hạn

Manifest duy nhất: `backend/config/modules/grading_submissions.toml`; mọi giá trị lấy từ `.env`.

| Biến POLICY_GRADING_SUBMISSIONS_* | Mặc định | Giới hạn |
|---|---|---|
| ENABLED | false | true/false; tắt chặn đọc/ghi module, không xóa dữ liệu |
| TERMS_VERSION | intake-v1 | 1–64 ký tự ASCII chữ/số/._- |
| INTAKE_INSTRUCTIONS | Rỗng | Tối đa 3000 ký tự; khi bật phải có nội dung thực |
| RESPONSIBILITY_NOTICE | Rỗng | Tối đa 3000 ký tự; khi bật phải có nội dung thực |
| MAX_CARDS | 30 | 1–100 |
| MAX_OPEN_SUBMISSIONS | 5 | 1–100 |
| SUBMISSIONS_PER_WINDOW | 5 | 1–100 |
| WINDOW_SECONDS | 3600 | 1–86400 |
| PAGE_SIZE | 20 | 1–100; mặc định và tối đa một trang |
| MESSAGE_MAX_LENGTH | 1000 | 1–2000 |

publicConfig.gradingSubmissions trả các giá trị trên dưới tên camelCase tương ứng. Giá trị từng card có giới hạn schema/validation ổn định như bảng input. Operator không đặt PII hoặc credential vào cấu hình công khai.

Submission và history dùng database nghiệp vụ fuzzy-pancake, không SQLite activity hoặc Saleor; không có request outbound. Database backup chứa cả hồ sơ/cards/snapshot/event. Luồng đăng ký không sao chép email/địa chỉ cá nhân. Ảnh/chứng từ kho dùng cơ chế riêng ở GRADING_RECEIPTS. Dữ liệu giữ đến khi quy trình vận hành được phê duyệt xóa vật lý; không có public delete hay tác vụ retention tự động trong module này. Owner/actor/package FK PROTECT giữ được liên kết hồ sơ/audit. Phải tính cả bản sao backup khi xây dựng chính sách lưu/xóa. Không ghi activity ngầm; consent đăng ký dịch vụ độc lập hoàn toàn với consent activity.

## Lỗi

| Code | Ý nghĩa / xử lý |
|---|---|
| AUTH_REQUIRED / AUTH_FORBIDDEN | Xác thực account hoạt động; reviewer cần ADMIN + permission và không tự duyệt |
| FEATURE_DISABLED | Cổng submissions tắt, hoặc guide tắt khi tạo mới |
| NOT_FOUND | Hồ sơ ngoài ownership hoặc package không public/hiệu lực; không dò hồ sơ khác |
| VALIDATION_INVALID | Sửa field, ID, danh sách thẻ, Decimal, reason/message hoặc revision |
| GRADING_TERMS_REQUIRED | Phải chấp nhận phiên bản điều khoản hiện tại khi gửi hồ sơ mới |
| GRADING_INTAKE_POLICY_CHANGED | Không duyệt gửi với hướng dẫn/điều khoản đã đổi; cần hồ sơ mới có xác nhận |
| GRADING_PACKAGE_CHANGED | Gói/revision thay đổi hoặc không còn hợp lệ lúc duyệt gửi |
| GRADING_PACKAGE_INELIGIBLE | Số thẻ không đủ hoặc giá trị từng thẻ vượt ngưỡng; params.reason nêu loại |
| GRADING_SUBMISSION_LIMIT | Vượt số hồ sơ đang mở |
| GRADING_SUBMISSION_STATE | Không được hủy sau mốc duyệt gửi hoặc chuyển trạng thái ngoài state machine |
| RATE_LIMITED | Chờ cửa sổ quota; không đổi UUID để vượt giới hạn |
| CONFLICT | UUID khác payload hoặc revision cũ; đọc lại trước retry |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa hợp đồng GraphQL |
| INTERNAL_ERROR | Không biết request có commit nếu response thất lạc; đối chiếu bằng retry đúng reference hoặc đọc history |

Mutation dùng ok/changed/submission/errors; query lỗi có top-level errors với extensions.code. HTTP 200 không đủ kết luận thành công. Mất mạng giữa API/client không bảo đảm có JSON lỗi trả về; giữ reference/payload tới khi xác nhận kết quả. Không có warning thành công riêng; registry chung ở [ERRORS](../ERRORS.md).

## Return progress after results

Sau RESULT_CONFIRMED và quyết định RETURN_DOMESTIC, owner có thể tạo yêu cầu trả với địa chỉ xác nhận và theo dõi admin demo qua [GRADING_RETURNS](GRADING_RETURNS.md). Workflow này có revision/status riêng; Submission vẫn RESULT_CONFIRMED, không biến demo thành custody/shipment thật.

## Tổng quan các workflow liên quan

[GRADING_PROGRESS](GRADING_PROGRESS.md) bổ sung myGradingSubmissionProgress cho đúng owner, gồm receipts, outbound, international return, results, domestic return, storage, listing và support. Status root vẫn là Submission status, không kết luận mọi nhánh hoàn tất; source gates/retention và DEMO/MANUAL được giữ riêng.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

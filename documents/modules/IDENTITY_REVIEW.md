[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Manual identity review

Hồ sơ định danh riêng tư cho customer/seller và hàng đợi kiểm duyệt thủ công của admin (F099).
`source=MANUAL_REFERENCE_REVIEW`, `officialIdentityVerified=false` ở mọi trạng thái, kể cả APPROVED.
APPROVED có nghĩa nhân sự đã ghi quyết định sau khi kiểm tra bằng chứng trong hệ thống hoặc qua kênh riêng;
không phải chứng thực của cơ quan nhà nước hoặc kết quả eKYC tự động.

API submit/resubmit nhận tên khai báo, mã quốc gia và UUID tham chiếu bằng chứng. Ảnh FRONT/BACK tùy chọn được tải riêng qua [IDENTITY_EVIDENCE](IDENTITY_EVIDENCE.md), có revision, consent, permission và retention của hồ sơ. Không nhận trường số giấy tờ, selfie, đường dẫn file hoặc URL; không tải nội dung từ UUID và không tích hợp nhà cung cấp định danh.
Operator phải có quy trình đối chiếu đúng bằng chứng với chủ hồ sơ trước khi duyệt; ảnh định dạng hợp lệ không tự chứng minh danh tính.
Một UUID hợp lệ về cú pháp không chứng minh danh tính hay quyền truy cập bằng chứng bên ngoài.
Không dùng kết quả thủ công này làm bảo đảm định danh chính thức.

Không sửa `emailVerified`, `phoneVerified`, password, role, session hoặc hồ sơ seller.
Hồ sơ xin quyền bán hàng vẫn theo [SELLER_ONBOARDING](SELLER_ONBOARDING.md).
Không phát activity event, gửi email/SMS, gọi Saleor hoặc nhắn bên ngoài.

## Quyền và phạm vi

| Actor | Quyền |
|---|---|
| Customer/seller đang hoạt động | Gửi, xem danh sách/chi tiết, bổ sung và rút hồ sơ của mình |
| ADMIN + `accounts.view_identity_submissions` | Xem danh sách/chi tiết mọi hồ sơ còn hạn |
| ADMIN + `accounts.review_identity_submissions` | Ghi quyết định, nhận kết quả thao tác; không tự cấp quyền tra cứu chung |
| Staff hoặc role ADMIN thiếu permission | Không được xem/duyệt hàng đợi |

Quyền tra cứu tài khoản và xem contacts không cấp quyền xem hồ sơ định danh, và ngược lại.
Không cho admin gửi hồ sơ mới qua luồng owner. Nếu owner đã được đổi thành admin sau khi gửi,
người đó vẫn không được tự kiểm duyệt hồ sơ, kể cả superuser. Không duyệt tài khoản đang bị khóa.
Owner endpoint luôn lọc theo session; UUID của hồ sơ khác trả NOT_FOUND, không có admin bypass.

List chỉ trả summary: id, status, revision, createdAt, expiresAt, source, officialIdentityVerified;
admin có thêm ownerId. `legalName`, `country`, `evidenceReference`, `events`, `evidenceImages` đều null trên list.
Chi tiết trả các trường khai báo và lịch sử đầy đủ trong thời hạn lưu; actorId chỉ có ở projection admin.
Owner không thấy ID nhân sự hoặc ownerId; không có internal notes. Message của reviewer được owner đọc,
vì vậy chỉ nhập hướng dẫn/kết quả được phép chia sẻ, không nhập thông tin mật hoặc dữ liệu giấy tờ.

## Trạng thái và lịch sử

| Trạng thái hiện tại | Thao tác | Kết quả |
|---|---|---|
| Chưa có hồ sơ còn hạn đang mở/đã duyệt | submitMyIdentity | PENDING, revision 0, event SUBMITTED |
| PENDING | Reviewer NEEDS_INFO | NEEDS_INFO |
| PENDING | Reviewer APPROVED/REJECTED | Trạng thái quyết định tương ứng |
| NEEDS_INFO | resubmitMyIdentity | PENDING, thay snapshot hiện tại, giữ phiên bản cũ |
| PENDING/NEEDS_INFO | withdrawMyIdentity | WITHDRAWN |
| APPROVED/REJECTED/WITHDRAWN | Thay đổi trạng thái | Từ chối, terminal |
| Bất kỳ trạng thái, đã hết expiresAt | Đọc chi tiết/thay đổi/retry | IDENTITY_EXPIRED |

Upload ảnh bổ sung khi PENDING tăng revision và tạo EVIDENCE_ADDED; reference đã qua quyết định không nhận thêm ảnh, xem IDENTITY_EVIDENCE.

Mỗi thay đổi tăng revision và tạo event bất biến với snapshot tên/quốc gia/evidenceReference,
action, status, message, actor và thời gian. Không ghi đè quyết định/phiên bản lịch sử.
Tối đa một PENDING/NEEDS_INFO/APPROVED còn hạn theo owner ở tầng service; conditional unique
chặn trùng hồ sơ PENDING/NEEDS_INFO trong database. Hồ sơ REJECTED/WITHDRAWN cho phép nộp hồ sơ mới
trong quota. Không có thao tác thu hồi APPROVED; APPROVED chỉ là quyết định lịch sử có thời hạn truy cập.

Khóa các User liên quan theo thứ tự PK, rồi khóa hồ sơ; kiểm lại actor/permission và revision
trong transaction. Snapshot, trạng thái và event commit chung. Không hứa kiểm thử locking PostgreSQL
chỉ từ kiểm thử logic SQLite.

## Input và output

`req` bắt buộc và không null; không có mặc định cho trường req. Chuỗi rỗng bị từ chối trừ nơi ghi rõ.
Trường không được khai báo bị GraphQL từ chối; client không gửi ownerId/actorId, role hoặc verification flags.

| Field | Kiểu | req/opt/def | Giới hạn/quy tắc | Ví dụ |
|---|---|---|---|---|
| clientReference | UUID! | req | Retry key, mỗi thao tác một UUID mới | `22222222-2222-4222-8222-222222222222` |
| legalName | String! | req trên submit/resubmit | Trim; 1–150 ký tự sau trim; không control chars | `Example Owner` |
| country | String! | req trên submit/resubmit | Đúng hai chữ A–Z; kiểm cú pháp, không xác minh quốc tịch | `VN` |
| evidenceReference | UUID! | req trên submit/resubmit | UUID của bản ghi bằng chứng ở kênh riêng, không URL/file | `33333333-3333-4333-8333-333333333333` |
| consent | Boolean! | req trên submit | Phải true; SUBMITTED ghi nhận yêu cầu lưu hồ sơ theo thời hạn cấu hình | true |
| id | UUID! | req trên chi tiết/transition | Hồ sơ thuộc owner hoặc được permission cho phép | UUID trả từ submit |
| expectedRevision | Int! | req trên transition | Số nguyên >=0, khớp phiên bản đang xem | 0 |
| decision | String! | req trên review | APPROVED, REJECTED hoặc NEEDS_INFO | `NEEDS_INFO` |
| message | String! | req trên review | Trim; 1..messageMaxLength; owner đọc được | `Please correct the declared name.` |
| evidenceChecked | Boolean! | req trên review | APPROVED yêu cầu true, các quyết định khác chấp nhận false | true |
| beforeId | UUID | opt trên list | Bỏ qua/null: trang đầu; UUID order giảm dần, không phải thứ tự thời gian | endId trang trước |
| status | String | opt trên list | Bỏ qua/null: mọi trạng thái còn hạn; hoặc PENDING/NEEDS_INFO/APPROVED/REJECTED/WITHDRAWN | `PENDING` |

Bổ sung hồ sơ là thay toàn bộ bộ ba legalName/country/evidenceReference, không phải patch từng trường.
Không kéo dài expiresAt. Owner resubmit không nhận message hoặc consent mới.
Mỗi mutation trả `ok`, `changed`, `submission` (null khi lỗi), `errors[{code,severity,field,message,params}]`.
Chi tiết có `events` theo revision tăng dần. List có `submissions`, `hasNextPage`, `endId` nullable khi rỗng;
page size do server quyết định. UUID cursor không tạo snapshot isolation qua nhiều trang.

## Retry và xung đột

Submit giữ clientReference riêng theo owner. Payload sau chuẩn hóa phải trùng; replay trả hồ sơ hiện tại,
changed=false, không tạo event hoặc gia hạn. Nonce trùng payload khác trả CONFLICT.
Các transition giữ clientReference duy nhất theo hồ sơ: fingerprint bao gồm actor, action,
expectedRevision, message sau chuẩn hóa, fields và evidenceChecked. Retry đúng được nhận trước stale
revision check; thao tác mới phải dùng nonce mới và revision hiện tại. Không dùng nonce tạo hồ sơ cho transition.
Replay trả trạng thái hiện tại, không phát lại snapshot ở thời điểm command đầu tiên.

Fingerprint dùng HMAC theo SECRET_KEY; không trả digest qua API. Xoay key có thể khiến retry cũ CONFLICT;
đọc hồ sơ để đối chiếu, không tự ghi lại quyết định. Không hứa retry sau khi hồ sơ đã hết hạn/bị dọn.

## Cấu hình, retention và dọn dữ liệu

Tất cả giá trị đi qua `.env.template` → `config/modules/identity_review.toml` → validated policy.
`publicConfig.identityReview` cung cấp hướng dẫn client, không cho client sửa policy.

| Biến môi trường | Mặc định | Giới hạn |
|---|---|---|
| POLICY_IDENTITY_REVIEW_ENABLED | false | true/false, độc lập account_admin |
| POLICY_IDENTITY_REVIEW_PAGE_SIZE | 20 | 1–100 |
| POLICY_IDENTITY_REVIEW_MAX_SUBMISSIONS_PER_USER | 10 | 1–100 bản ghi đang giữ, kể cả terminal/expired chưa dọn |
| POLICY_IDENTITY_REVIEW_MAX_UPDATES | 20 | 1–100 lần thay đổi sau SUBMITTED |
| POLICY_IDENTITY_REVIEW_RETENTION_DAYS | 90 | 1–365 ngày tính từ tạo |
| POLICY_IDENTITY_REVIEW_CLEANUP_BATCH_SIZE | 100 | 1–1000 hồ sơ/lệnh |
| POLICY_IDENTITY_REVIEW_MESSAGE_MAX_LENGTH | 1000 | 1–1000 ký tự |

Đến update cap, owner vẫn được rút hồ sơ đang mở một lần cuối; terminal chặn mọi thay đổi tiếp theo.
Quota hồ sơ retained là giới hạn chống nộp liên tục; cleanup giải phóng quota khi đến hạn, không tự chạy
khi đọc hoặc submit. Một hồ sơ APPROVED hết hạn không còn chặn nộp mới; không suy ra danh tính bị phủ nhận.

expiresAt snapshot tại tạo, đổi retention policy không sửa hạn bản ghi cũ. Mọi trạng thái, kể cả pending
chưa xử lý, đều hết quyền truy cập khi tới hạn và bị loại khỏi list. Đọc không ghi thêm event hoặc đổi trạng thái.
Submit mới có thể đánh dấu open record cũ EXPIRED để giải phóng unique slot; đây là housekeeping,
không phải quyết định reviewer và không thay đổi event lịch sử.

Operator chạy định kỳ lệnh sau trong container API (tên service theo compose đang dùng):

```bash
python manage.py prune_identity_submissions
```

Một lệnh chỉ dọn một batch theo expiresAt; gọi lại cho đến khi hết dữ liệu đủ hạn. Lệnh hoạt động cả khi
feature disabled để vẫn thực hiện retention; không tự cài scheduler. Xóa hồ sơ và toàn bộ event/snapshot/digest
liên quan, giữ User và dữ liệu seller/contact khác. Ảnh local cùng metadata/bytes được xóa theo cascade; không xóa bằng chứng ở kênh ngoài vì module không quản lý nội dung đó. Dữ liệu ở DB là private nhưng không được mã hóa riêng theo field; quy trình backup/restore,
quyền truy cập DB và retention kênh bằng chứng phải do operator quản lý. API hết hạn không có nghĩa các
bản sao backup tự bị xóa hoặc bản client đã tải được thu hồi.

## Ví dụ API

```graphql
mutation SubmitIdentity($nonce: UUID!, $evidence: UUID!) {
  submitMyIdentity(
    clientReference: $nonce
    legalName: "Example Owner"
    country: "VN"
    evidenceReference: $evidence
    consent: true
  ) {
    ok changed
    submission { id status revision expiresAt source officialIdentityVerified }
    errors { code field message }
  }
}
```

Sau khi được cấp permission riêng và kiểm tra bằng chứng, nhân sự dùng revision từ chi tiết:

```graphql
mutation ReviewIdentity($id: UUID!, $nonce: UUID!, $revision: Int!) {
  reviewIdentitySubmission(
    id: $id
    clientReference: $nonce
    expectedRevision: $revision
    decision: "APPROVED"
    message: "Evidence checked through the private operator channel."
    evidenceChecked: true
  ) {
    ok changed
    submission { id status revision officialIdentityVerified }
    errors { code field message }
  }
}
```

```graphql
query MyIdentity($id: UUID!) {
  myIdentitySubmission(id: $id) {
    id status revision legalName country evidenceReference
    events { revision action status message createdAt }
  }
}
```

`myIdentitySubmissions` và `adminIdentitySubmissions` trả list; `adminIdentitySubmission(id)` trả chi tiết.
`resubmitMyIdentity(id, clientReference, expectedRevision, legalName, country, evidenceReference)` chỉ ở NEEDS_INFO;
`withdrawMyIdentity(id, clientReference, expectedRevision)` chỉ ở PENDING/NEEDS_INFO. Mọi mutation cần session/CSRF.

## Lỗi

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED/AUTH_FORBIDDEN | Chưa đăng nhập, inactive, thiếu role/permission hoặc tự duyệt |
| FEATURE_DISABLED | Cổng identity review chưa bật |
| NOT_FOUND | Không tồn tại hoặc không thuộc owner |
| VALIDATION_REQUIRED/VALIDATION_INVALID | Thiếu consent/assertion, UUID, tên, country, quyết định hoặc message sai |
| IDENTITY_STATE | Đã có hồ sơ mở/approved hoặc transition không phù hợp |
| IDENTITY_LIMIT | Quota retained/update đã đạt |
| IDENTITY_EXPIRED | Hồ sơ đã hết thời hạn truy cập |
| CONFLICT | Stale revision hoặc nonce khác actor/payload/action |

Mutation lỗi không ghi trạng thái/event một phần. Query lỗi dùng GraphQL error extensions.code.
Hướng dẫn kiểm thử ở [TESTING](../../TESTING.md); các kiểm thử local không xác nhận nhà cung cấp định danh,
kênh chứng cứ bên ngoài, Docker hoặc cạnh tranh khóa trên PostgreSQL.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

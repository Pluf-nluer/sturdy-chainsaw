[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Hồ sơ người bán theo phiên bản và lịch sử riêng tư

Luồng [SELLER_ONBOARDING](SELLER_ONBOARDING.md) có API gửi/duyệt theo revision và lịch sử xử lý riêng tư.
Reviewer phải duyệt đúng revision đã đọc; hồ sơ gửi lại không nhận quyết định dựa trên revision cũ.
Approval là quyết định thủ công về hồ sơ người bán, không phải official KYC, xác thực contact hay
cấp quyền staff Saleor. Không fetch evidenceReference, tự gửi thông báo hoặc phát activity.

## Hai bộ đếm

| Thuộc tính | Kiểu / mức / default | Quy tắc |
|---|---|---|
| revision | Int! / server / 1 | Tăng mỗi lần submit lại hoặc quyết định review thành công |
| submissionVersion | Int! / server / 1 | Chỉ tăng khi gửi lại sau NEEDS_INFO/REJECTED |
| status | String! / server / PENDING | PENDING, NEEDS_INFO, REJECTED, APPROVED |
| updatedAt | DateTime! / server | Thời điểm thay đổi record hiện tại |

Ví dụ: submit mới revision=1/version=1; NEEDS_INFO revision=2/version=1; gửi lại revision=3/version=2.
APPROVED hoặc PENDING không nhận lần submit mới. Optional declaration bỏ qua giữ dữ liệu trước đó,
chuỗi rỗng xóa optional value, null bị từ chối. Gửi lại reset quyết định hiện tại nhưng giữ audit còn hạn.

Migration thêm hai bộ đếm 1 cho record cũ, giữ nguyên declaration, status, reviewedBy/reviewedAt,
decisionReason và store hiện có. Không suy số lần gửi trước migration, không tạo event giả cho quyết
định cũ và không tự đổi role hoặc tạo Store bổ sung.

## API có revision và nonce

| Mutation / input | Kiểu / mức | Null/default/giới hạn |
|---|---|---|
| submitSellerApplicationVersion.input | SellerInput! / req | Như submit cũ, không có owner/status/revision writable |
| submitSellerApplicationVersion.expectedRevision | Int! / req | 0 khi chưa có hồ sơ; revision hiện tại khi gửi lại |
| submitSellerApplicationVersion.clientReference | UUID! / req | Client sinh và giữ nguyên khi retry |
| reviewSellerApplicationVersion.id | ID! / req | Application ID local, positive signed-64-bit |
| reviewSellerApplicationVersion.decision | String! / req | APPROVED, REJECTED hoặc NEEDS_INFO |
| reviewSellerApplicationVersion.reason | String! / req | APPROVED có thể ""; REJECTED/NEEDS_INFO phải có nội dung |
| reviewSellerApplicationVersion.expectedRevision | Int! / req | ≥1, đúng revision reviewer đã đọc |
| reviewSellerApplicationVersion.clientReference | UUID! / req | Client sinh và giữ nguyên khi retry |

Tất cả input trong bảng không có default/null. ID chỉ ASCII digits, tối đa 19 chữ số và
9223372036854775807. Không nhận account ID làm chủ hồ sơ, role, Store ID, actor, policy override hoặc
status do client tự chọn ngoài decision allowlist.

SellerInput bắt buộc storeName/legalName, tối đa 150 code point. Optional businessRegistration tối đa
100, country tối đa 2, evidenceReference tối đa 255 và description tối đa PROFILE_TEXT_MAX_LENGTH.
Reason cũng tối đa PROFILE_TEXT_MAX_LENGTH. Chuẩn hóa NFC, CRLF/CR thành LF và trim; từ chối
control/surrogate ngoài LF/tab. Required text không được rỗng; optional text cho phép chuỗi rỗng.
Không có preset client chọn. Evidence reference là opaque text; URL trong đó không được tải tự động.

```graphql
mutation SubmitApplication($reference: UUID!) {
  submitSellerApplicationVersion(
    input: {storeName: "Collector Cards", legalName: "Collector Name"}
    expectedRevision: 0
    clientReference: $reference
  ) {
    ok
    changed
    application { id status revision submissionVersion updatedAt }
    errors { code field message }
  }
}
```

```graphql
mutation ReviewApplication($id: ID!, $revision: Int!, $reference: UUID!) {
  reviewSellerApplicationVersion(
    id: $id
    expectedRevision: $revision
    clientReference: $reference
    decision: "NEEDS_INFO"
    reason: "Please clarify the supplied information."
  ) {
    ok
    application { id status revision submissionVersion }
    errors { code field message }
  }
}
```

Kết quả có ok:Boolean!, changed:Boolean!, application nullable và errors:[Issue!]!. Projection mutation
chỉ chứa state ở bảng đầu, không lặp declaration/legal data. Owner đọc đầy đủ qua mySellerApplication;
reviewer đọc qua sellerApplicationForReview(id:ID!). Hai projection đầy đủ thêm revision/submissionVersion.

Submit mới cần CUSTOMER active. Replay đúng submit đã lưu vẫn được trả current state sau khi owner đã
trở thành SELLER, không hạ role hoặc phục hồi declaration cũ. Review giữ hợp đồng permission hiện có:
stores.review_sellerapplication, session active và cấm self-review; role ADMIN/isStaff đơn lẻ không đủ.
Nhân sự được cấp permission hợp lệ có thể review theo quy định triển khai, không tự cấp permission
cho tài khoản mới. Mọi quyết định mới còn cần applicant CUSTOMER active và hồ sơ PENDING.

## Hàng đợi và tra cứu

sellerApplicationQueue(status:String opt,first:Int opt,beforeId:ID opt) trả items là state summaries,
hasNextPage và endId nullable. Omit status dùng PENDING; truyền null/unknown status bị từ chối.
First bỏ qua/null dùng catalog default, 1..catalog max ≤100. beforeId bỏ qua/null là trang đầu, nếu có
phải positive signed-64-bit. Queue theo ID giảm dần, lọc status/self trước phân trang; không có total
count hoặc cam kết snapshot giữa các request khi trạng thái thay đổi.

sellerApplicationForReview(id:ID!) chỉ reviewer có permission, không cho self-admin projection.
Hỗ trợ record ở mọi status, gồm hồ sơ cần kiểm tra ngoài trang đầu hoặc đã xử lý. Query không thay
trạng thái, grant role hoặc đánh dấu bằng chứng đã xác minh. Không có API public dò declaration.

sellerApplications(first?) cũ giữ danh sách PENDING theo thời điểm tạo/id với giới hạn cũ; dùng queue
mới để đi qua các trang. mySellerApplication tiếp tục null khi chưa có hồ sơ và luôn giới hạn owner.

## Lịch sử

mySellerApplicationHistory(first?,beforeId?) chỉ own application, không có selector user/application.
adminSellerApplicationHistory(applicationId:ID!,first?,beforeId?) dùng review permission và cấm self;
đây là tên projection cho reviewer có quyền, không tự suy quyền từ role ADMIN.

History trả application state, events, hasNextPage/endId theo ID giảm dần. First/beforeId theo giới hạn
queue; lọc application và retention trước phân trang. Owner không có field actorId; reviewer projection
có actorId. Event không trả nonce, digest, declaration fields, evidence reference hoặc contact.

| Event field | Kiểu / nguồn |
|---|---|
| id | ID! / server |
| action | String! / SUBMITTED, RESUBMITTED, APPROVED, REJECTED, NEEDS_INFO |
| previousStatus / status | String! / trước và sau thao tác; previousStatus="" khi tạo mới |
| message | String! / rỗng cho submit, reason owner-visible của quyết định review |
| revision / submissionVersion | Int! / đúng phiên bản khi event được commit |
| createdAt | DateTime! / thời gian local ghi event |
| actorId | ID! / chỉ reviewer projection |

Audit không sao chép tự động legalName, businessRegistration, description hoặc evidenceReference.
Reason do reviewer nhập sẽ được owner đọc; tránh đưa secret hoặc dữ liệu cá nhân không cần thiết vào
message. Lịch sử không phải snapshot bất biến của declaration cũ; canonical revision bảo vệ thao tác
trên record hiện tại, không tái dựng nội dung đã bị thay khi gửi lại.

## Transaction, retry và legacy

Submit khóa actor rồi application. Review xác định applicant, khóa hai User theo PK tăng dần rồi
application, recheck quyền/active và state. Thứ tự này tránh đảo khóa khi hai tài khoản có quyền review
hồ sơ của nhau. State/declaration/counters, audit, ngân sách và grant SELLER/Store commit chung.
Store có sẵn của cùng owner không bị đổi tên/profile/flags; approval không làm mất pause/suspension.
SQLite/mock không chứng minh row locking trên PostgreSQL.

Canonical nonce unique theo actor, dùng chung submit/review. HMAC bind operation, target/payload,
expected revision và decision/reason, không lưu thêm declaration trong audit. Retry đúng payload còn
hạn trả changed=false và **state hiện tại**; không áp lại NEEDS_INFO cũ sau resubmit hoặc phục hồi
declaration cũ sau approval. Replay vẫn kiểm tra scope và current reviewer permission. Payload khác,
nonce hết hạn hoặc revision stale trả CONFLICT. Không hứa replay digest qua thay đổi SECRET_KEY.

submitSellerApplication/reviewSellerApplication cũ đi qua cùng service, locks, counters và audit nhưng
không có revision/nonce input. Review legacy áp dụng record PENDING hiện tại dưới khóa; không có bảo
đảm reviewer đang xem đúng phiên bản cũ. Client mới dùng versioned APIs. Không gọi API legacy để
vượt CONFLICT của canonical request hoặc tự đổi nonce khi mất response.

## Cấu hình và dọn dữ liệu

| Config | Kiểu / mức / default | Giới hạn / tác dụng |
|---|---|---|
| POLICY_STORES_ONBOARDING_RETENTION_DAYS | Int / def / 180 | 1..3650 ngày, audit và nonce theo createdAt/policy |
| POLICY_STORES_ONBOARDING_REVIEWS_PER_WINDOW | Int / def / 100 | 1..1000 quyết định mới đã commit/reviewer, chung legacy/canonical |
| POLICY_STORES_ONBOARDING_WINDOW_SECONDS | Int / def / 3600 | 1..86400 giây, fixed review window |
| PROFILE_TEXT_MAX_LENGTH | Int / server | Giới hạn description và decision reason của môi trường |
| AUTH_RATE_LIMIT / AUTH_RATE_WINDOW | Int / server | Budget submit dùng namespace seller-submit, chung legacy/canonical |

publicConfig.sellerOnboarding trả retentionDays/reviewsPerWindow/windowSeconds, không cấp quyền hoặc
cho client override. Submit throttle chạy cùng transaction; retry canonical đã lưu không tiêu hao quota.
Review budget chỉ tính quyết định mới commit, audit/store lỗi rollback budget và grant/status.

prune_seller_application_history xóa audit/nonce hết hạn theo batch 500, không xóa application hiện tại,
legal declaration/latest decision, Store hoặc role đã được cấp. Event cascade khi application được xóa
hợp lệ. Sau cleanup không hứa dedup theo UUID; stale expectedRevision tiếp tục chặn áp lại thao tác.
Thời hạn của audit không phải thời hạn lưu declaration hiện tại; operator áp dụng chính sách quản lý
dữ liệu hồ sơ riêng và lập lịch cleanup theo môi trường.

## Lỗi

AUTH_REQUIRED/AUTH_FORBIDDEN giữ session, review permission và self-review; NOT_FOUND giữ owner/reviewer
scope. VALIDATION_REQUIRED/VALIDATION_INVALID cho input/reason/type/ID/UUID/cursor; CONFLICT cho stale
revision, nonce khác payload/hết hạn hoặc trạng thái/role không cho thao tác. RATE_LIMITED yêu cầu chờ
window, không đổi nonce. GraphQL giữ PARAMETER_UNKNOWN/PARAMETER_TYPE/VALIDATION_REQUIRED; INTERNAL_ERROR
có thể khiến kết quả chưa rõ ở client. Đọc lại hoặc retry đúng payload/reference; không có warning
thành công riêng hoặc thông báo bên ngoài ngầm.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

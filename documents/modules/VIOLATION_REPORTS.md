[🧭 Điều hướng](../../NAVIGATION.md)

# Private violation reports

Module `moderation` tiếp nhận phản ánh do người dùng chủ động gửi về sản phẩm, bình luận công khai hoặc hành vi của gian hàng/người bán. Báo cáo là lời phản ánh riêng tư, không phải kết luận đã xác minh. Chỉ người gửi và admin có permission riêng được đọc nội dung. Bổ sung [CONTEXT_REPORTS](CONTEXT_REPORTS.md) cho USER từ public comment/store và certificate từ own MANUAL grading result có consent/quyền riêng. Xem thêm [BUYING_MESSAGE_REPORTS](BUYING_MESSAGE_REPORTS.md) cho bài tìm mua và đề nghị do người nhận chia sẻ. Không cung cấp danh sách báo cáo công khai, chat riêng, user selector tùy ý hoặc chặn người dùng trong module này.

## Cấu hình và khởi tạo

Sau khi cập nhật source, chạy `devctl init` để bổ sung biến mới vào `.env` mà giữ giá trị cũ, rồi `devctl up` để build, migration và nhận lại cấu hình. Local admin do bootstrap tạo có quyền superuser theo Django. Không seed các cáo buộc giả vào dữ liệu mẫu.

`backend/config/modules/moderation.toml` ánh xạ các biến dưới đây. Tất cả là server policy; caller không thể override qua GraphQL. Biến phải có trong env; template cung cấp default để `init` điền khi thiếu.

| Biến | Kiểu / mức | Default | Giới hạn và tác dụng |
|---|---|---|---|
| POLICY_MODERATION_ENABLED | Boolean / def | true | Cho phép tạo báo cáo mới; tắt không khóa quyền đọc/xét duyệt hồ sơ còn hạn hoặc retry hồ sơ đã lưu |
| POLICY_MODERATION_DETAILS_MAX_LENGTH | Int / def | 2000 | 1..5000 Unicode code point, áp dụng input thô và sau chuẩn hóa |
| POLICY_MODERATION_REPORTS_PER_WINDOW | Int / def | 5 | 1..100 báo cáo mới đã commit/user/window; mọi target dùng chung ngân sách |
| POLICY_MODERATION_WINDOW_SECONDS | Int / def | 3600 | 1..86400 giây; cửa sổ cố định theo từng user, không phải rolling window |
| POLICY_MODERATION_RETENTION_DAYS | Int / def | 180 | 1..3650 ngày, mọi trạng thái/history; CERTIFICATE/SELLER_PROPOSAL chụp deadline cố định lúc intake, các kind khác theo createdAt/policy |
| POLICY_MODERATION_PROPOSAL_REPORTS_ENABLED | Boolean / def | false | Nhận private proposal do recipient đồng ý chia sẻ, cần moderation và buying_requests bật |
| POLICY_MODERATION_CERTIFICATE_REPORTS_ENABLED | Boolean / def | false | Mở private certificate intake khi global moderation và grading results cũng bật; không cấp quyền reviewer |

Phân trang dùng POLICY_CATALOG_DEFAULT_PAGE_SIZE và POLICY_CATALOG_MAX_PAGE_SIZE, tối đa 100. `publicConfig.reporting` công khai enabled, detailsMaxLength, reportsPerWindow, windowSeconds, retentionDays để client hướng dẫn người dùng. Cờ này không bật collector activity và không tạo tracking.

## Đối tượng và tham số

### submitViolationReport

| Field | Kiểu / mức | Default / null / giới hạn | Ví dụ |
|---|---|---|---|
| targetKind | String / req | Không null; PRODUCT, COMMENT, STORE, USER hoặc BUYING_REQUEST; CERTIFICATE/SELLER_PROPOSAL qua dedicated consent API | PRODUCT |
| targetReference | ID / req | Không null/rỗng; tối đa 255 ký tự; xem mapping phía dưới | Saleor product ID lấy từ catalog |
| reason | String / req | Không null; allowlist theo targetKind | COUNTERFEIT |
| details | String / req | Không null/rỗng sau trim; giới hạn detailsMaxLength | Printed markings differ from the listing. |
| clientReference | UUID / req | Không null; do client sinh, giữ nguyên khi retry cùng nội dung | 44dfb6ef-b5cb-4363-b347-81fb14c973fd |

Details chuẩn hóa CRLF/CR thành LF, Unicode NFC và trim. Từ chối control character ngoài LF/tab. Nội dung luôn là plain text; client phải escape khi hiển thị, không gán vào HTML thực thi. Không có attachment, chứng cứ upload hoặc fetch URL trong details. Không gửi mật khẩu, token, giấy tờ định danh hoặc thông tin cá nhân không cần thiết. Module không sao chép body bình luận, ảnh sản phẩm, contact hoặc lịch sử duyệt thành chứng cứ. Dedicated certificate API chỉ chụp đúng một certificate context theo owner consent, xem CONTEXT_REPORTS.

| targetKind | targetReference | reason hợp lệ | Điều kiện tạo mới |
|---|---|---|---|
| PRODUCT | Opaque Saleor product ID; không phải UUID ManagedProduct | COUNTERFEIT, MISLEADING, PROHIBITED, OTHER | Product hiển thị qua anonymous Saleor query trong SALEOR_CHANNEL; hỗ trợ cả native product chưa map local |
| COMMENT | ProductComment.id dạng số nguyên dương | SPAM, ABUSE, PERSONAL_DATA, OTHER | Comments đang bật; comment PUBLISHED, author active; sản phẩm và store visible; nếu là reply, root cũng phải public |
| STORE | Store.id dạng số nguyên dương từ stores/store | FRAUD, IMPERSONATION, ABUSE, OTHER | Store active, không suspended, owner active; báo cáo hành vi seller gắn với storefront này |

COMMENT/STORE nhận ID tối đa signed 64-bit, chuẩn hóa số về dạng thập phân không có số 0 đứng đầu. Không nhận username, email hoặc account ID để dò tìm tài khoản. Khi biết subject local, server lưu subject ID lúc tiếp nhận: owner của ManagedProduct/Store hoặc author của comment. USER cũng bind từ các nguồn public này; CERTIFICATE có subject=null và source actor riêng cho conflict. Native product chưa map local có subject=null; không suy ra owner từ metadata. ID này chỉ nằm trong projection admin, không trả cho reporter hoặc công khai. Chuyển ownership sau đó không thay subject đã lưu.

Caller phải có session active; không truyền reporterId hoặc subjectId. Báo cáo sản phẩm/comment mới cần public Saleor hoạt động; lỗi kết nối được giữ là lỗi, không tạo case hoặc tiêu hao quota đã commit. Report STORE không cần gọi Saleor. Tài nguyên không public không được báo cáo mới qua API này; API cũng không cho lấy nội dung private bằng cách gửi báo cáo. Quyền truy cập và trạng thái public được kiểm tra tại thời điểm tiếp nhận, không phải snapshot chứng cứ bất biến.

Unique(reporter, clientReference) chống tạo trùng trong thời hạn lưu. Retry cùng target/reason/details sau chuẩn hóa trả cùng case với changed=false, không tốn quota hoặc gọi lại Saleor, kể cả target đã bị ẩn hoặc intake bị tắt. Dùng lại reference cho payload khác trả CONFLICT. Gửi reference mới được xem là báo cáo mới và vẫn chịu quota. Chỉ chạy retry có chủ đích; không dùng ID mới tự động khi mất response.

### Payload

Mutation trả `ok`, `changed`, `report` nullable và `errors` không null. ok=true xác nhận case đã lưu hoặc quyết định đã commit; không có nghĩa cáo buộc đúng, target đã bị khóa hoặc đã có thông báo gửi đi.

| Report field | Kiểu / mức | Default / null / quyền |
|---|---|---|
| id | ID / server | Không null; case ID local |
| sourceContext / privateExpiresAt | JSON / DateTime | {} / null cho legacy; certificate/proposal chia sẻ có context chọn lọc và fixed deadline |
| targetKind, targetReference, reason, details | String/ID / server | Không null; immutable sau tiếp nhận; chỉ reporter/reviewer |
| status | String / server | OPEN khi tạo; OPEN, IN_REVIEW, CONFIRMED, DISMISSED |
| revision | Int / server | 1 khi tạo; tăng mỗi lần đổi trạng thái |
| decisionReason | String / server | Chuỗi rỗng khi OPEN; latest reason sau quyết định |
| createdAt, updatedAt | DateTime / server | Không null, timestamp có timezone |
| reporterId | ID / admin only | Không null; không có trong type dành cho người gửi |
| subjectId | ID / admin only | Nullable nếu không có identity local; không bao giờ lấy từ client |

Không trả clientReference, email/phone, credential, contact, legal onboarding evidence hoặc body của target. Certificate sourceContext là dữ liệu riêng đã được owner đồng ý chia sẻ, chỉ own reporter/reviewer có private scope đọc. Reporter không được xem reviewer identity, queue admin hoặc hồ sơ của người gửi khác. Seller/author bị báo cáo cũng không tự có quyền đọc cáo buộc hoặc danh tính reporter.

## Đọc và xét duyệt

| Operation | Input | Quyền / kết quả |
|---|---|---|
| myViolationReports | first?, beforeId? | Chỉ case của session hiện tại; trang newest first |
| myViolationReport | id! | Chỉ case của session; ngoài scope hoặc hết hạn trả NOT_FOUND |
| adminViolationReports | first?, beforeId?, status?, targetKind? | ADMIN + moderation.review_violation_reports; filter bỏ qua khi không gửi; filter null coi như bỏ qua |
| adminViolationReport | id! | Cùng quyền reviewer; đọc hồ sơ còn hạn không cần Saleor |
| violationReportHistory | reportId!, first?, beforeId? | Chỉ reviewer; history newest first, cùng hạn với case |
| reviewViolationReport | id!, expectedRevision!, status!, reason! | Chỉ reviewer; không tự xét case do chính mình gửi hoặc case có subjectId là mình |

first bỏ qua/null dùng default, phải 1..max_page_size. beforeId bỏ qua/null bắt đầu trang đầu; khi có phải số nguyên dương signed 64-bit, exclusive id < beforeId. Trang trả reports/events, hasNextPage và endId nullable khi rỗng. Các ID bắt buộc không được null; id/reportId không tồn tại hoặc ngoài scope trả NOT_FOUND. Filter rỗng/không đúng enum trả VALIDATION_INVALID. History trả id, actorId, previousStatus, status, reason, revision, createdAt; không sao chép details.

expectedRevision bắt buộc Int dương, phải bằng revision hiện tại. status/reason bắt buộc String không null với mapping:

| status mới | reason hợp lệ | Chuyển trạng thái |
|---|---|---|
| IN_REVIEW | TRIAGE | OPEN → IN_REVIEW |
| CONFIRMED | VERIFIED, OTHER | OPEN hoặc IN_REVIEW → CONFIRMED |
| DISMISSED | NO_VIOLATION, INSUFFICIENT_EVIDENCE, DUPLICATE, OTHER | OPEN hoặc IN_REVIEW → DISMISSED |

CONFIRMED/DISMISSED là terminal, không reopen qua API. Retry cùng status/reason với revision hiện tại trả changed=false, không tạo event. Revision cũ luôn CONFLICT; đọc lại trước retry, không tự ghi đè. Không sửa reason của trạng thái terminal. Case update và event được commit trong một transaction; lỗi ghi history rollback cả quyết định.

CONFIRMED là kết quả reviewer xác nhận phản ánh, **không tự thực thi chế tài**. Các action khóa account, đình chỉ store, ẩn/xóa comment hoặc unpublish product phải gọi API chuyên trách với permission riêng. Quyền review report không cấp quyền đó. Không tạo notification/email, điểm uy tín hoặc blacklist khi gửi/xét duyệt. Chặn self-review bảo vệ reporter và subject đã biết local; native product chưa map local không có subject để áp dụng kiểm tra đó.

Operator cấp quyền cho nhân sự bằng ORM/group; role ADMIN riêng lẻ hoặc staff flag không đủ:

```python
from django.contrib.auth.models import Permission
from apps.accounts.models import User
reviewer = User.objects.get(username="report_reviewer")
assert reviewer.role == "ADMIN" and reviewer.is_active
reviewer.user_permissions.add(Permission.objects.get(
    content_type__app_label="moderation", codename="review_violation_reports"
))
```

## Ví dụ

Lấy product ID thực từ catalog; ví dụ dùng GraphQL variables để tránh thay bằng ID minh họa không tồn tại:

```graphql
mutation ReportProduct($product: ID!, $reference: UUID!, $details: String!) {
  submitViolationReport(
    targetKind: "PRODUCT", targetReference: $product,
    reason: "COUNTERFEIT", details: $details, clientReference: $reference
  ) {
    ok changed
    report { id status revision }
    errors { code field message }
  }
}
```

```graphql
query MyCases {
  myViolationReports(first: 20) {
    reports { id targetKind targetReference status revision decisionReason }
    hasNextPage endId
  }
}
```

```graphql
mutation Review($id: ID!, $revision: Int!) {
  reviewViolationReport(
    id: $id, expectedRevision: $revision,
    status: "IN_REVIEW", reason: "TRIAGE"
  ) {
    ok changed
    report { id status revision }
    errors { code field }
  }
}
```

Dùng session cookie và CSRF theo [API_GUIDE](../API_GUIDE.md), không đưa app/staff token Saleor vào browser.

## Retention, vận hành và lỗi

Tuổi case tính từ createdAt, không kéo dài khi xét duyệt. **Mọi case, kể cả OPEN/IN_REVIEW, hết hạn sau retentionDays**; operator phải triage trong thời hạn này. Query/decision loại case hết hạn ngay, trước physical cleanup. Daily task `apps.core.tasks.prune_violation_reports` chạy 03:30 theo timezone Celery mặc định UTC, queue cxtra, xóa case và tất cả ReportDecision liên quan theo batch 500; vẫn chạy khi intake bị tắt. Không xóa target hoặc account.

Có thể dọn đồng bộ:

```bash
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py prune_violation_reports
```

Worker/beat phải hoạt động để xóa vật lý; task bị dừng không có nghĩa bytes đã bị xóa. Backup/log do operator vận hành có vòng đời riêng cần cấu hình phù hợp; module không tự xóa bản backup. Không ghi details vào log ứng dụng hoặc task result; operator cần tránh bật proxy/body logging chứa payload riêng tư.

Retry reference còn tồn tại nhưng đã hết hạn trả REPORT_EXPIRED, không trả thành công giả và không nên tự gửi lại. Sau physical deletion, uniqueness/reference cũng bị xóa; bảo đảm idempotency chỉ trong thời hạn lưu, không vĩnh viễn. Một submission có chủ đích sau thời hạn được xử lý như case mới. API không cấp một policy consent tracking, không ghi IP, user agent, hành vi xem/tìm kiếm hoặc activity events.

| Code | Ý nghĩa / xử lý |
|---|---|
| AUTH_REQUIRED | Cần session active |
| AUTH_FORBIDDEN | Thiếu role/permission hoặc self-review bị từ chối |
| FEATURE_DISABLED | Intake tắt; không tạo báo cáo mới |
| VALIDATION_INVALID / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa enum, ID, UUID, null, details hoặc phân trang theo schema/policy |
| NOT_FOUND | Target không public, case ngoài scope/hết hạn hoặc không tồn tại |
| COMMENT_PRODUCT_UNAVAILABLE | Comment target không còn thỏa điều kiện public product/store |
| CONFLICT | Reference khác payload, stale revision hoặc chuyển terminal không hợp lệ |
| RATE_LIMITED | Chờ hết window; không đổi UUID để né quota |
| REPORT_EXPIRED | Case reference đã hết hạn; dừng retry tự động |
| UPSTREAM_NETWORK / PROVIDER_UNAVAILABLE | Saleor không đáp ứng hoặc dữ liệu không hợp lệ; không giả đã lưu case |
| INTERNAL_ERROR | Lỗi ngoài dự kiến; tra request ID, không có raw exception trong response |

## Hành động trên nguồn tìm mua

Case finding độc lập thao tác source. [BUYING_MESSAGE_MODERATION](BUYING_MESSAGE_MODERATION.md) mô tả dedicated source permission, explicit hide/restore, audit và retained private-report scope. Báo cáo CONFIRMED không tự ẩn bài/đề nghị hoặc cấp quyền moderation.

## Đánh giá sản phẩm sau mua

targetKind PRODUCT_REVIEW và PRODUCT_REPLY nhận ID nội dung đang công khai, với reason SPAM/ABUSE/PERSONAL_DATA/MISLEADING/OTHER. Không sao chép body/order/receipt/contact vào source_context. Quyết định hồ sơ không tự ẩn đánh giá; [PRODUCT_REVIEWS](PRODUCT_REVIEWS.md) mô tả thao tác quản trị riêng. Actor/session/profile được kiểm lại sau public source read trước commit hồ sơ.

[🧭 Điều hướng](../../NAVIGATION.md)

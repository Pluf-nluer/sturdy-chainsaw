[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Hỗ trợ grading theo chặng vận chuyển

Chủ hồ sơ có thể mở yêu cầu hỗ trợ chậm/thất lạc cho đúng chặng vận chuyển của mình. Case dùng
quy trình review, trao đổi, rút yêu cầu và retention của [GRADING_CASES](GRADING_CASES.md); không tạo
shipment, đổi tracking/status, kết quả grading, custody, payment hoặc kết luận thẻ đã mất/tìm thấy.

## Chặng và nguồn hợp lệ

| shipmentLeg | shipmentId | Điều kiện |
|---|---|---|
| OUTBOUND_TO_GRADER | GradingBatch.id | Active BatchMember gắn đúng submission của caller |
| RETURN_TO_PLATFORM | GradingReturnBatch.id | Ledger còn hạn/chưa redacted, đúng outbound member và frozen owner/submission binding |
| RETURN_TO_OWNER | GradingReturnRequest.id | Đúng owner/submission, mode MANUAL, còn hạn/chưa redacted; không CANCELLED/OWNER_CONFIRMED |

Shipment ID chỉ có ý nghĩa trong chặng được chọn. Không nhận ID từ request khác, hồ sơ khác hoặc
user selector. Submission vẫn phải thuộc caller và ở một stage ELIGIBLE của grading cases. Mọi case
đang hoạt động dùng chung giới hạn **một active inquiry/submission**, kể cả case GENERAL cũ.

Một international parcel có nhiều member: owner chỉ mở case cho submission của mình, không chọn
hồ sơ của member khác. Context không sao chép manifest, card references, global count hoặc danh tính
khách khác. Domestic source DEMO không được đưa vào API actual-shipment này. API general cũ vẫn
được giữ theo hợp đồng trước đó; không chuyển dữ liệu cũ thành manual.

RETURN_TO_PLATFORM có thể đã RECEIVED vì đây là kiện về nền tảng, chưa phải owner đã nhận đủ thẻ.
Case vẫn là phản ánh cần điều tra, không tự phủ nhận parcel receipt. Domestic CANCELLED/OWNER_CONFIRMED
không mở inquiry vận chuyển mới qua chặng này; vấn đề về kết quả/thông tin thẻ dùng workflow phù hợp.
REQUESTED/PACKED vẫn có thể báo chậm xử lý; context ghi đúng stage, không giả kiện đã được dispatch.

## API mở case

openGradingShipmentCase trả GradingCaseResult: ok:Boolean!, changed:Boolean!, case nullable và
errors:[Issue!]!. Các tham số dưới đây đều req/không null, không có default.

| Input | Kiểu | Quy tắc / ví dụ |
|---|---|---|
| submissionId | ID! | Positive signed-64-bit của hồ sơ thuộc caller |
| shipmentLeg | String! | Một trong ba giá trị ở bảng nguồn |
| shipmentId | ID! | Positive signed-64-bit của đúng loại shipment |
| kind | String! | DELAYED hoặc MISSING, là cáo báo của owner chứ không phải kết luận |
| details | String! | Không rỗng, tối đa publicConfig.gradingCases.detailsMaxLength |
| shareShipmentDetails | Boolean! | Phải true, kể cả retry; đồng ý chia sẻ tracking context với support reviewers |
| clientReference | UUID! | Client sinh và giữ nguyên khi retry cùng payload |

ID chỉ ASCII digits, tối đa 19 chữ số và 9223372036854775807; không nhận URL, email hoặc username.
Details chuẩn hóa NFC, CRLF/CR thành LF và trim; từ chối control/surrogate ngoài LF/tab theo grading
text rules. Không có preset client chọn, upload evidence, URL fetch hoặc input context tùy ý.
Không đưa secret hoặc PII không cần thiết vào details.

```graphql
mutation OpenReturnParcelInquiry($submission: ID!, $parcel: ID!, $reference: UUID!) {
  openGradingShipmentCase(
    submissionId: $submission
    shipmentLeg: "RETURN_TO_PLATFORM"
    shipmentId: $parcel
    kind: "DELAYED"
    details: "Please investigate the selected return parcel."
    shareShipmentDetails: true
    clientReference: $reference
  ) {
    ok
    changed
    case { id shipmentLeg kind status revision context }
    errors { code field message }
  }
}
```

Server kiểm tra active identity/ownership và đồng ý chia sẻ, không mở quyền admin giả caller. Reviewers
cần role ADMIN + grading.review_grading_cases như trước; không cần quyền quản lý shipment để xem
ngữ cảnh owner chủ động chia sẻ. Quyền support không cấp quyền đọc địa chỉ, chứng từ hoặc ghi tracking.
Case owner chỉ xem case của mình; staff note và actor IDs vẫn theo projection riêng.

## Context được lưu

Context giữ own submission_status/submission_revision, package_code/organization và receipt_id như
general grading case; thêm shipment_leg, sharing_consent=true và **một** shipment snapshot.

| shipment context | Ý nghĩa |
|---|---|
| id / status / revision | Nguồn được chọn tại thời điểm đọc, không tự refresh sau này |
| carrier / tracking_number | Facts mà owner có quyền dùng để phản ánh; có thể rỗng ở domestic REQUESTED |
| source / is_demo | OPERATOR, OPERATOR_MANUAL hoặc GRADING_RETURN_MANUAL; actual source is_demo=false |
| last_observed_at | ISO timestamp hoặc null khi chưa có quan sát |
| outbound_batch_id | Chỉ hai chặng quốc tế; không chứa full shared manifest |

Không tự copy shipping address/phone, ảnh, evidence UUID, nội dung grader report, certificate, internal
note, member IDs hoặc card descriptions. Không gọi carrier hoặc đồng bộ kết quả grading khi tạo/đọc
case. Context là snapshot để hỗ trợ đối soát, không chứng minh carrier đã xác nhận hoặc hàng thực tế
đang ở đúng vị trí đó.

## Đọc, lọc và compatibility

Case summary/detail thêm shipmentLeg:String! cho cả owner/admin. Case cũ có GENERAL, giữ nguyên
context và digest trong DB; không backfill source hoặc diễn giải toàn bộ case cũ là một chặng cụ thể.
myGradingCases/adminGradingCases thêm shipmentLeg:String optional. Bỏ qua/null không lọc; chỉ nhận
GENERAL hoặc ba leg trên. Filter áp trước keyset pagination và không đổi các giới hạn first/beforeId.
GENERAL chọn record cũ chưa có shipment_leg trong context.

openMyGradingCase cũ vẫn tạo general inquiry, có thể giữ context outbound theo hợp đồng cũ; không
tự chọn return parcel hoặc copy domestic address. Nonce của general và shipment-specific case dùng
chung namespace owner; không dùng API cũ để bỏ qua CONFLICT hoặc mở active inquiry thứ hai.

## Retry, quota, snapshot và retention

Digest mới bind submission, leg, shipment ID, kind và normalized details. Retry đúng payload còn hạn
trả original case/context với changed=false, không đọc nguồn hoặc tiêu hao quota mới, kể cả nguồn
đã đổi tracking/status, hết hạn hoặc redacted. shareShipmentDetails=true vẫn phải có trên retry.
Đổi leg/ID/details hoặc dùng lại nonce giữa general/new API trả CONFLICT.

Open mới kiểm tra nguồn hiện tại. Case/budget/audit dùng chung transaction và actor/submission locks;
source không hợp lệ hoặc audit lỗi rollback cả quota. Không khóa source theo thứ tự ngược với shipment
writers: snapshot là dữ liệu tại lần đọc, không phải global repeatable-read hoặc reservation. Owner không
được mở case mới từ nguồn đã bị redacted/hết hạn để phục hồi private tracking.

Case access/intake độc lập write gates của shipment modules, như grading support hiện có; cần
grading_cases.enabled. Source lookup vẫn giới hạn own record và source retention, không bypass
private-proof permission. Rút/resolve case chỉ đổi case và audit, không tự gọi transition nguồn.

**Đồng ý chia sẻ còn bao gồm vòng đời hỗ trợ riêng:** context có thể tồn tại sau khi private tracking
ở shipment đã hết hạn. Active case không tự expire; sau RESOLVED/DISMISSED/WITHDRAWN dùng
grading_cases.closed_retention_days và cleanup của case, không dùng deadline của shipment. Owner
có thể withdraw theo revision hiện tại; withdraw đóng inquiry, không xóa ngay dữ liệu trong thời hạn
closed retention. Client cần nêu phạm vi/thời hạn này trước khi gửi consent.

Không thêm env/model/migration hoặc retention job riêng. Dùng limits, quotas và command
prune_grading_cases theo [GRADING_CASES](GRADING_CASES.md). Không gửi thông báo bên ngoài hoặc
ghi activity khi tạo/đọc/đóng inquiry.

## Mã lỗi

GRADING_CASE_CONTEXT_CONSENT_REQUIRED yêu cầu shareShipmentDetails=true. NOT_FOUND giữ scope của
submission/shipment và nguồn hết hạn/redacted/DEMO domestic. GRADING_CASE_INELIGIBLE cho stage
submission hoặc domestic terminal; GRADING_CASE_ACTIVE/LIMIT cho giới hạn active inquiries;
RATE_LIMITED dùng budget chung. CONFLICT/GRADING_CASE_EXPIRED giữ retry contract, VALIDATION_INVALID
cho leg/ID/kind/details; AUTH_REQUIRED/AUTH_FORBIDDEN và lỗi GraphQL giữ envelope hiện có. Không có
warning thành công riêng; nếu mất response, đọc lại hoặc retry đúng payload/reference.

Kiểm thử SQLite/mock không thay kiểm chứng row locking/concurrency PostgreSQL hoặc tracking thật.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

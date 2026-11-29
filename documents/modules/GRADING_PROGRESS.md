[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Tổng quan tiến độ grading của chủ hồ sơ

myGradingSubmissionProgress(submissionId:ID!) tổng hợp metadata trạng thái của chính chủ hồ sơ trong
một query. API chỉ đọc local data, không refresh Saleor/carrier, tạo event, đồng bộ hồ sơ, xác nhận nhận
hàng hoặc thực hiện lựa chọn sau grading. Không trả phần trăm hoàn thành suy đoán từ các nhánh khác nhau.

## Quyền và dữ liệu gốc

Caller cần session active, grading_submissions.enabled và ownership đúng Submission. Không có userId,
role, mode, channel, policy override hoặc admin bypass. Admin/superuser chỉ đọc được hồ sơ thuộc chính
account qua query này; các query admin theo module vẫn cần quyền riêng. ID là positive signed-64-bit,
ASCII digits, tối đa 19 chữ số và 9223372036854775807; không nhận URL/email/username.

Các query nguồn được scope đúng submission/owner. Summary chỉ trả định danh điều hướng, status,
revision/version, nguồn và timestamp. Không trả card description, địa chỉ/contact, tracking code,
grade/certificate, giá/phí, ảnh, proof UUID, staff actor hoặc internal note. Case details và listing title
cũng không nằm trong overview; dùng API module có quyền phù hợp khi cần xem chi tiết.

## Query

```graphql
query MyGradingProgress($submission: ID!) {
  myGradingSubmissionProgress(submissionId: $submission) {
    submissionId
    status
    revision
    createdAt
    updatedAt
    observedAt
    components {
      key
      availability
      coverage
      totalCount
      latest { id status revision version source isDemo updatedAt requestedAction }
      statusCounts { status count }
    }
  }
}
```

submissionId là req/không null, không có default. Response root không null khi thành công; lỗi query
theo GraphQL error envelope hiện có, không giả trả object rỗng. Không có mutation hoặc warning riêng.

| Root field | Kiểu / nguồn |
|---|---|
| submissionId | ID! / đúng hồ sơ của caller |
| status / revision | String! / Int! / trạng thái và revision của Submission, không phải kết luận mọi nhánh đã xong |
| createdAt / updatedAt | DateTime! / thời gian của Submission |
| observedAt | DateTime! / lúc server tổng hợp xong query, không phải timestamp xác nhận carrier |
| components | List<Component!>! / tám phần cố định, theo thứ tự bảng dưới |

## Các phần tiến độ

| key | Nguồn / quy tắc |
|---|---|
| INTAKE_RECEIPT | Latest IntakeReceipt; status RECORDED hoặc ISSUES_REPORTED khi còn unresolved issues; không tự suy owner đã xác nhận |
| OUTBOUND_TO_GRADER | Các outbound batch gắn hồ sơ qua BatchMember, kể cả draft đã hủy; count là số batch của hồ sơ, không phải tổng khách/thẻ |
| RETURN_TO_PLATFORM | Actual international return parcel, còn private retention và khớp frozen owner/submission |
| GRADING_RESULT | Latest report theo version; status CONFIRM/DISPUTE từ own decision, nếu chưa có thì ISSUES_REPORTED hoặc AWAITING_OWNER_REVIEW |
| RETURN_TO_OWNER | Các domestic return requests thuộc owner, có nhãn DEMO/MANUAL riêng và còn retention |
| STORAGE | Actual own holdings còn retention; không tính phí hoặc tự gia hạn khi đọc |
| LISTING | Các own post-grading listing requests còn retention; latest theo createdAt rồi UUID, không lấy UUID lớn làm mới nhất |
| SUPPORT | Own grading cases còn hạn theo case policy, gồm active/general/shipment-specific |

Các nhánh sau grading không phải chuỗi tuyến tính. CONFIRM/HOLD trong requestedAction chỉ là lựa chọn
của owner; STORAGE có thể NOT_STARTED nếu chưa có holding thực tế. LISTING=APPROVED là quyết định
tạo draft theo [GRADING_LISTINGS](GRADING_LISTINGS.md), không xác nhận product đã sync/publish native.
RECEIVED của parcel không phải xác nhận đủ từng thẻ; xem [GRADING_RETURN_BATCHES](GRADING_RETURN_BATCHES.md).

## Availability, coverage và số lượng

| availability | totalCount / latest | Ý nghĩa |
|---|---|---|
| AVAILABLE | Count đã biết / latest record visible | Nguồn bật và có ít nhất một record trong phạm vi đọc |
| NOT_STARTED | 0 / null | Nguồn bật, thực sự chưa có record tương ứng |
| FEATURE_DISABLED | null / null | Cổng đọc của module tắt; không query nguồn hoặc giả count=0 |
| EXPIRED | null / null | Có nguồn nhưng không còn record visible do retention/redaction; không trả lại IDs/payload đã hết hạn |

coverage=ALL_RECORDS cho receipts/outbound/results; RETAINED_RECORDS cho international/domestic returns,
storage/listing/support. Khi có cả expired và retained records, totalCount/statusCounts chỉ tính retained
records, không phải lifetime totals. latest cũng là latest trong cùng phạm vi; không phục hồi record
expired để hiển thị một trạng thái gần đây hơn.

statusCounts nullable: AVAILABLE trên nguồn có status native trả danh sách status/count cho **toàn bộ**
phạm vi visible, không chỉ latest hoặc một trang bị cắt. Receipt/result dùng trạng thái suy từ điều kiện
nghiệp vụ nên statusCounts=null; source unavailable/not started cũng null. Không diễn giải latest hoàn
tất là toàn bộ listing cards hoặc support cases đã hoàn tất.

Các source gates được giữ như module gốc: grading_receipts, grading_batches, grading_results,
grading_returns, warehouse, grading_listings và grading_cases điều khiển phần đọc tương ứng. International
return parcel cho đọc historical retained records ngay cả khi grading_return_batches.enabled tắt intake,
đúng hợp đồng module. Manual write gates không tự ẩn các record MANUAL đã được phép đọc.

## Latest record và provenance

| Field | Kiểu / quy tắc |
|---|---|
| id | ID! / local record reference; listing dùng UUID, không phải native product/checkout capability |
| status | String! / trạng thái nguồn hoặc receipt/result status mô tả ở trên |
| revision | Int nullable / revision của entity có lifecycle; receipt/result immutable để null |
| version | Int nullable / chỉ GradingResult.version; không dùng thay Submission.revision khi ghi |
| source | String! / OPERATOR_RECEIPT, OPERATOR, OPERATOR_MANUAL, OPERATOR_DEMO, GRADING_RETURN_MANUAL/DEMO, MANUAL_WAREHOUSE, MANUAL_GRADING_LISTING_REQUEST hoặc OWNER_SUPPORT_CASE |
| isDemo | Boolean nullable / từ provenance của report/return; false cho actual ledger, null cho support case không phải operation simulator |
| updatedAt | DateTime nullable / thời gian source/quan sát/decision liên quan, không tự đồng bộ source khác |
| requestedAction | String nullable / chỉ latest result decision, RETURN_DOMESTIC/LIST_FOR_SALE/HOLD; là intention, không phải execution |

Record reference chỉ để chuyển tới API chi tiết tương ứng; không cấp quyền ghi hoặc thay cho expected
revision của mutation. Grade report DEMO vẫn có isDemo=true; query không nâng dữ liệu demo thành
manual chỉ vì các chặng khác là actual operator records.

## Tính nhất quán và vận hành

Các nguồn được đọc độc lập, không khóa hoặc tạo global repeatable-read snapshot. Status có thể thay
đổi giữa query và thao tác kế tiếp. Trước mutation, client đọc detail/revision đúng module và để API
nghiệp vụ kiểm tra state, consent, proof và quyền hiện tại. observedAt không là cache/stock reservation
hoặc cam kết SLA xử lý thực tế.

Counts/metadata được tổng hợp bằng ORM, không load blob địa chỉ, report payload, staff note hoặc proof
chỉ để trả overview. Một source disabled không được truy vấn chỉ để xác định có record hay không.
Query không bật tracking activity hoặc tự tạo hồ sơ nguồn. Policy, retention và cleanup tuân theo module sở hữu từng nguồn dữ liệu.

Lỗi AUTH_REQUIRED cho session/account không active, FEATURE_DISABLED khi root grading submissions
tắt, NOT_FOUND cho hồ sơ ngoài ownership hoặc source binding không phù hợp, VALIDATION_INVALID cho
submissionId. Lỗi hạ tầng vẫn là lỗi, không đổi thành NOT_STARTED. Progress chỉ tổng hợp nguồn đã có, không tạo xác nhận giao nhận hoặc thay quyết định của operator.

## Timeline GradeSubmit

Root có thêm `journey: GradeSubmitJourney` nullable. Khi grading_journey.enabled bật, field dùng projection GradeSubmit của đúng owner; khi tắt trả null. Query GradeSubmit riêng vẫn cho đọc lịch sử đã có khi tắt creation gate. `journey` có declared reference, milestone/currentMilestone/checkRequired, completion và trạng thái bàn giao listing; không chứa grade, certificate, địa chỉ hoặc internal note. Tám component nguồn và root Submission.status giữ ý nghĩa riêng; xem [GRADESUBMIT](GRADESUBMIT.md).

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

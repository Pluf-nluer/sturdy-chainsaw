[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Lô thẻ grading vận chuyển trở về

Admin ghi nhận kiện hàng từ tổ chức grading trở về nền tảng và cập nhật hành trình thực tế bằng
chứng từ nội bộ. Đây là ledger OPERATOR_MANUAL/isDemo=false, không gọi carrier, mua nhãn, tra tracking
tự động hoặc xác minh chứng chỉ. Không thay thế kết quả grading, kiểm đếm từng thẻ hoặc trả thẻ nội địa.

## Phạm vi và nguồn

Một outbound GradingBatch được gắn tối đa một return parcel cho **toàn bộ manifest**. Nguồn phải
DELIVERED, mọi member active, tổng card references khớp cardCount. Nhánh nhận kết quả sau hồi hương cần mọi submission
AT_GRADER và chưa có GradingResult bất kỳ mode. Nhánh gửi về sau khi nhập kết quả cần mọi member có
latest MANUAL result đã owner CONFIRM, không sai lệch và có GradeSubmitJourney; lựa chọn RETURN_DOMESTIC,
HOLD hoặc LIST_FOR_SALE có thể khác nhau. Không nhận manifest trộn hồ sơ thiếu xác nhận/DEMO. Self scope
chỉ có ngoại lệ fuzcake được cấp quyền theo [GradeSubmit](GRADESUBMIT.md). Source count/submission
caps lấy grading_batches policy. Không chia lẻ, gộp nhiều outbound batch hoặc nhập manifest từ client.

Server đóng băng member/submission/owner IDs và physical card references; không copy tên thẻ,
declaration, địa chỉ hoặc grading certificate. Manifest này là danh sách **dự kiến** có trong kiện,
không phải biên bản từng thẻ đã được nhận/đối soát. Model mới không đổi nhãn dữ liệu demo cũ.

DISPATCHED là admin ghi nhận kiện đã bàn giao từ grader cho carrier, có operationsConfirmed=true
và evidenceReference:UUID riêng tư. Carrier/tracking bất biến sau dispatch. Một outbound binding
không được giải phóng sau receipt/redaction, tránh ghi lại một lần vận chuyển toàn manifest khác.
API không tạo draft/cancel cho kiện đã được khai báo bàn giao thực tế.

## Trạng thái và kết quả grading

DISPATCHED nhận IN_TRANSIT/DELAYED/RECEIVED; IN_TRANSIT và DELAYED nhận IN_TRANSIT/DELAYED/RECEIVED.
RECEIVED terminal: kiện được operator ghi nhận đã về nền tảng. Không đồng nghĩa mọi thẻ đều có
trong kiện, đúng identity, đã grading hoặc được owner xác nhận. Ngày quan sát không được lùi hoặc ở
tương lai; ngày dispatch không trước lần outbound đến grader hoặc vượt lookback của grading_batches.

Tracking giữ revision riêng, không sửa Submission/status/revision, outbound batch, custody, listing,
stock, payment hoặc certificateVerified. Admin tiếp nhận kết quả/thẻ bằng [GRADING_RESULTS](GRADING_RESULTS.md).
Nếu có return ledger này, report mới phải MANUAL và chỉ được ghi khi return status=RECEIVED;
receivedAt của result không trước thời điểm nhận kiện. DEMO result bị chặn bằng GRADING_RESULT_MODE.
Những nguồn cũ chưa có ledger tiếp tục workflow grading result trước đó; không tự tạo tracking từ report.

## Quyền và projection

Write và admin read cần session active, role ADMIN và grading.manage_grading_return_batches,
độc lập manage_grading_batches/record_grading_results. Admin không xử lý lô chứa submission của chính
mình ngoài ngoại lệ fuzcake/Persona/grant ở GradeSubmit. Không tự cấp quyền cho staff có sẵn. Dispatch/progress mới cần manual_operations.enabled và
grading_return_batches.enabled; retained history/read và replay đã hoàn tất vẫn được đọc khi intake tắt.

Owner chỉ đọc các parcel có hồ sơ của mình. Detail members chỉ chứa submission_id/card_references
của caller. cardCount/submissionCount ở owner projection cũng chỉ đếm phần của caller, không lộ quy
mô khách khác. Admin detail có thêm owner_id trong manifest. Snapshot internal member_id không trả API.

Parcel facts và publicMessage/location là dữ liệu chung của kiện, được chia sẻ cho các thành viên.
Admin phải tránh đưa tên/contact/thông tin khách khác vào thông điệp công khai. Owner history không
có actorId/internalNote/evidenceReference; admin history có các field này. Evidence là UUID nội bộ,
không phải upload, đường dẫn file hoặc URL được server fetch.

## API ghi

| Input | Kiểu / mức | Quy tắc / default |
|---|---|---|
| outboundBatchId | ID! / req | Chỉ recordGradingReturnDispatch; positive signed-64-bit |
| carrier / trackingNumber | String! / req | Chỉ dispatch; 1..100 code point, plain text |
| dispatchedAt | DateTime! / req | Chỉ dispatch; có timezone, trong source chronology/lookback |
| id | ID! / req | Chỉ reportGradingReturnBatchProgress; return parcel local ID |
| expectedRevision | Int! / req | Chỉ progress; ≥1, đúng revision đang đọc |
| status | String! / req | Chỉ progress; IN_TRANSIT, DELAYED hoặc RECEIVED |
| observedAt | DateTime! / req | Chỉ progress; timezone-aware, ≥lastObservedAt và ≤server now |
| clientReference | UUID! / req | Cả hai; giữ nguyên payload khi retry |
| operationsConfirmed | Boolean! / req | Cả hai; phải true trên mọi lần gửi/retry |
| evidenceReference | UUID! / req | Cả hai; reference chứng từ operator đã kiểm tra, giữ private |
| publicMessage | String! / req | Cả hai; không rỗng, tối đa messageMaxLength |
| internalNote | String / opt | Cả hai; omit dùng "", explicit null bị từ chối; tối đa messageMaxLength |
| location | String / opt | Chỉ progress; omit dùng "", null bị từ chối; tối đa 200 |

Req không có default và không nhận null. ID ASCII digits, tối đa 19 chữ số và
9223372036854775807. Text chuẩn hóa NFC/trim, từ chối control ngoài LF/tab và surrogate theo grading
text rules. Không nhận policy override, owner IDs, member IDs, price, grade hoặc certificate input.
Không có preset client tùy chọn.

```graphql
mutation RecordReturnDispatch($outbound: ID!, $nonce: UUID!, $proof: UUID!, $date: DateTime!) {
  recordGradingReturnDispatch(
    outboundBatchId: $outbound
    clientReference: $nonce
    carrier: "Return Carrier"
    trackingNumber: "RETURN-001"
    dispatchedAt: $date
    operationsConfirmed: true
    evidenceReference: $proof
    publicMessage: "The grader handed over the return parcel."
  ) {
    ok
    changed
    batch { id outboundBatchId source isDemo status revision }
    errors { code field message }
  }
}
```

reportGradingReturnBatchProgress trả cùng result: ok:Boolean!, changed:Boolean!, batch nullable,
errors:[Issue!]!. Không có warning thành công riêng. RECEIVED không tự tạo grading report hoặc xác
nhận đủ cardCount; operator phải xử lý thiếu/sai thẻ trong grading result workflow riêng.

## API đọc

| Query | Input / default | Phạm vi |
|---|---|---|
| myGradingReturnBatches / adminGradingReturnBatches | status:String opt; first:Int opt; beforeId:ID opt | Summary, members=null; owner count là own slice |
| myGradingReturnBatch / adminGradingReturnBatch | id:ID! | Detail và members theo quyền |
| myGradingReturnBatchHistory / adminGradingReturnBatchHistory | id:ID!; first/beforeId opt | Progress events theo projection owner/admin |

Status bỏ qua/null không lọc; nếu truyền phải DISPATCHED/IN_TRANSIT/DELAYED/RECEIVED. First bỏ qua/null
dùng pageSize; 1..pageSize ≤100. beforeId bỏ qua/null là trang đầu, nếu có phải positive signed-64-bit.
Page có items, hasNextPage và endId nullable, ID giảm dần, scope/expiry lọc trước phân trang.
ID ngoài scope hoặc hết hạn trả NOT_FOUND; không cho admin quyền giả làm owner qua user selector.

Batch có id, outboundBatchId, status, revision, source, isDemo, carrier/trackingNumber,
dispatchedAt/lastObservedAt, privateExpiresAt nullable, cardCount/submissionCount, members nullable,
createdAt/updatedAt. Members dùng JSON scalar với các key server snake_case nêu ở projection.
Event có id/status/revision/observedAt/location/publicMessage/createdAt; admin thêm actorId,
internalNote và evidenceReference nullable sau cleanup. Không trả nonce/digest ở mọi projection.

## Transaction, cap và retry

Dispatch khóa actor → outbound → submissions theo PK rồi tạo ledger/event. Thứ tự tương thích ghi
grading results; nguồn có result demo/manual đã tồn tại không được tạo return dispatch. One-to-one
outbound binding và actor/clientReference unique ngăn tạo trùng dưới cạnh tranh. Progress khóa actor
→ return row; state/revision/deadline/event commit chung, audit lỗi rollback toàn bộ action.

Dispatch nonce bind đầy đủ payload/proof/date; progress nonce bind actor, expected revision và nội dung
event. Retry đúng payload còn hạn trả current batch/changed=false, không áp lại status cũ hoặc tạo
event mới. Payload hoặc actor khác trả CONFLICT. Shape/ack/proof/current permission vẫn được kiểm tra.
Ngày retry cũ không bị lookback mới loại bỏ nếu đúng original record còn hạn. Nonce dispatch scoped
actor, nonce progress scoped parcel; không tự đổi reference khi mất response.

maxEvents tính cả event DISPATCHED; nonterminal progress bị chặn ở cap. RECEIVED luôn được phép
để cap không ngăn ghi nhận kiện về, tổng tối đa maxEvents+1. Sau terminal không update lại; không
giảm attempt/history khi replay. Operation không có distributed rollback hoặc native carrier CAS.

## Cấu hình và retention

| Config | Kiểu / mức / default | Giới hạn |
|---|---|---|
| POLICY_GRADING_RETURN_BATCHES_ENABLED | Boolean / def / true | Intake/write gate; không mở tracking tích hợp ngoài |
| POLICY_GRADING_RETURN_BATCHES_PAGE_SIZE | Int / def / 20 | 1..100 |
| POLICY_GRADING_RETURN_BATCHES_MAX_EVENTS | Int / def / 100 | 1..200 nonterminal cap, thêm một slot terminal |
| POLICY_GRADING_RETURN_BATCHES_CLOSED_RETENTION_DAYS | Int / def / 90 | 1..3650 ngày, fixed deadline lúc RECEIVED được ghi |
| POLICY_GRADING_RETURN_BATCHES_MESSAGE_MAX_LENGTH | Int / def / 2000 | 1..3000 code point |

publicConfig.gradingReturnBatches trả enabled/pageSize/maxEvents/closedRetentionDays/messageMaxLength.
Sau khi cập nhật source, chạy devctl init để bổ sung key mới mà giữ giá trị env cũ, rồi devctl up để build/migrate theo hướng dẫn dự án.
Manual operation gate còn phải bật cho write mới. Source maxCards/maxSubmissions/lookbackDays lấy
grading_batches policy. Mọi giá trị do server cấu hình, không có client override.

Parcel đang vận chuyển không tự expire. Khi RECEIVED, server chụp privateExpiresAt cố định; đổi policy
không kéo dài deadline cũ hoặc hồi sinh dữ liệu hết hạn. Query loại dữ liệu hết hạn trước cleanup.
prune_grading_return_batch_private_data redacts theo batch 500, xóa carrier/tracking/digest, card
references trong snapshot và text/location/evidence của events. Giữ tối thiểu source/member/owner
bindings, timestamps, trạng thái/revision và opaque audit/retry identifiers để đối soát/chặn lặp;
đây là tombstone có hạn chế quyền, không phải xóa toàn bộ record vật lý.

Cleanup không đổi outbound, Submission, GradingResult, custody hoặc nguồn ảnh. Không biến return
parcel cũ thành eligible để dispatch lại. Source tombstone RECEIVED vẫn đủ cho guard nhập result MANUAL
mới mà không cần đọc private tracking/evidence đã hết hạn. Operator lập lịch cleanup theo môi trường.
Migration không tạo return parcel từ dữ liệu cũ hoặc đổi mode của legacy demo result.

## Lỗi

GRADING_RETURN_BATCH_INELIGIBLE cho nguồn/manifest không phù hợp; GRADING_RETURN_BATCH_STATE cho
transition không được phép hoặc nhập MANUAL result trước receipt. GRADING_RETURN_BATCH_LIMIT cho
nonterminal cap. GRADING_RESULT_MODE chặn demo result sau actual return dispatch. OPERATION_ACK_REQUIRED
yêu cầu operationsConfirmed=true. AUTH_REQUIRED/AUTH_FORBIDDEN, NOT_FOUND, VALIDATION_INVALID,
CONFLICT và lỗi parse/type GraphQL giữ envelope hiện có. Lỗi mạng có thể sau commit; đọc lại hoặc retry
đúng payload/reference, không giả định chưa lưu chỉ vì client mất response.

## Báo chậm/thất lạc theo parcel

Owner dùng [GRADING_SHIPMENT_CASES](GRADING_SHIPMENT_CASES.md) với RETURN_TO_PLATFORM để chia sẻ minimum context của own submission/parcel cho support. Case không đổi parcel status hoặc copy shared manifest/evidence; owner đồng ý case retention riêng có thể dài hơn private parcel deadline.

## Kết quả trước hồi hương và timeline

Nhánh dispatch sau kết quả đã xác nhận vẫn chuyển toàn manifest, không đổi owner choice. dispatchedAt không trước report.receivedAt và decision.createdAt của bất kỳ member. Quan sát GradeSubmit 16B–19 chỉ áp dụng các owner chọn RETURN_DOMESTIC; HOLD/LIST giữ timeline riêng. Ngược lại, nếu kiện đã được tạo trước report thì report mới vẫn phải chờ RECEIVED như hợp đồng nguồn. Không tự tạo chuyến vận chuyển từ một lựa chọn owner. [GRADESUBMIT](GRADESUBMIT.md) quy định scope, ngày giờ, preview và quyền self-processing có giới hạn.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

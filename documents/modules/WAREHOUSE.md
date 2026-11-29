[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Lưu kho thẻ, gia hạn và rút thẻ

`apps.warehouse` ghi nhận lưu kho **chính thức** do admin vận hành, từ kết quả grading MANUAL mà chủ
hồ sơ đã CONFIRM và chọn HOLD. source=MANUAL_WAREHOUSE, isDemo=false. Đây là biên bản custody và
phí/thời hạn được owner chấp nhận; paymentCollected=false, automaticOverdueFee=false ở mọi trạng thái.
Không gọi ngân hàng/carrier, thu tiền, native inventory, tạo listing, gửi thông báo hoặc activity ngầm.

## Nguồn, đồng ý và đơn vị phí

Một Holding nhận toàn bộ manifest thẻ thực nhận của đúng latest confirmed report OPERATOR_MANUAL,
không nhận card list, owner ID, giá hoặc currency tự chọn từ client. Report phải không có issue thiếu thẻ/
sai định danh, BatchMember còn active và chọn HOLD. Demo report, RETURN_DOMESTIC/LIST_FOR_SALE,
report chưa xác nhận hoặc nguồn của người khác không đủ điều kiện. Source grading và quyết định owner
không bị sửa khi tạo/lưu kho/rút thẻ.

Owner đọc myStorageOffer(submissionId), xem terms, currency, rate, thời hạn và phí rồi echo termsDigest
cùng submissionRevision khi request. HMAC ràng buộc owner/submission/result/revision/toàn bộ điều khoản;
đổi giá/điều khoản trước khi đồng ý làm CONFLICT, không nhận giá báo từ client. Offer không lưu hoặc
nhận custody. Tạo Holding thành công vẫn REQUESTED, storedAt/endsAt=null và agreedFeeTotal="0.00"
(với USD/EUR); admin RECEIVE mới bắt đầu period và ghi phí ban đầu đã được owner đồng ý.

feeBasis=PER_HOLDING_DAY: dailyFee là phí cho **toàn bộ hồ sơ mỗi ngày 24 giờ**, không nhân số thẻ.
Thời hạn tính bằng timedelta ngày kể từ storedAt có timezone, không theo ngày lịch/đổi múi giờ. Không FX,
float, tính thuế hoặc freight. Công thức:

- initialFee = dailyFee × (initialDays − freeDays).
- Extension fee = dailyFee đã được xác nhận × số ngày xin thêm; freeDays chỉ dùng một lần ở kỳ ban đầu.
- agreedFeeTotal chỉ tăng initialFee khi admin RECEIVE, và tăng phí extension khi admin APPROVED.
- Phí không tự tăng theo thời gian, không tự cộng khi quá endsAt hoặc lặp lại mỗi lần đọc.

Ví dụ USD dailyFee="1.25", initialDays=30, freeDays=5: initialFee="31.25". Xin thêm 10 ngày phải echo
acceptedFee="12.50"; chấp thuận đưa agreedFeeTotal="43.75" và endsAt tăng đúng 10 ngày. Đây là tổng phí
thỏa thuận, không phải số tiền đã thanh toán, hóa đơn hoặc xác minh công nợ. Không chặn rút thẻ dựa vào
một số dư thanh toán giả. Hủy/reject trước RECEIVE không ghi phí; sau RECEIVE không tự hoàn hoặc tính
lại phí theo ngày đã dùng. Kho hết hạn vẫn giữ thẻ, không tự thanh lý, chuyển quyền sở hữu hoặc xóa custody.

## Quyền và dữ liệu riêng

| Actor | Quyền |
|---|---|
| Active owner | Offer, own holdings/history, đồng ý lưu kho, xin/hủy gia hạn, yêu cầu rút và xác nhận nhận lại |
| Active ADMIN + warehouse.view_storage | Đọc danh sách/chi tiết/audit riêng; self scope chỉ theo ngoại lệ fuzcake/grant ở mục GradeSubmit |
| Active ADMIN + warehouse.manage_storage | RECEIVE/REJECT_INTAKE/READY_FOR_RELEASE/HAND_OVER và duyệt/từ chối extension của người khác |

Role/staff/quyền grading hoặc shipment không thay hai permission kho. Migration không tự cấp quyền.
Server re-read identity/permission trên mỗi thao tác và retry. Owner GraphQL type không có ownerId,
internalLocation, actorId/internalNote/evidenceReference của staff audit. Các trường nhạy cảm không chỉ
ẩn ở giao diện. Admin phải dùng message dành cho owner và internalNote riêng, không chép nội dung
khách khác vào message. Cards snapshot chỉ gồm physical reference/name/outcome/grade/certificateNumber;
certificateVerified=false, không dùng dữ liệu lưu kho để tự xác thực chứng nhận.

## Vòng đời custody

| Hiện tại | Caller/action | Kết quả/điều kiện |
|---|---|---|
| Chưa có | Owner request | REQUESTED; accepted frozen offer, chưa nhận custody |
| REQUESTED | Admin RECEIVE | STORED; thẻ thực nhận được đối chiếu, bằng chứng/location, storedAt/endsAt và initialFee |
| REQUESTED | Owner CANCEL hoặc admin REJECT_INTAKE | CANCELLED; chưa từng nhận thẻ, không phí |
| STORED | Owner REQUEST_WITHDRAWAL | WITHDRAWAL_REQUESTED; không có extension PENDING |
| WITHDRAWAL_REQUESTED | Owner CANCEL_WITHDRAWAL | STORED; giữ period/phí cũ, chịu event cap |
| WITHDRAWAL_REQUESTED | Admin READY_FOR_RELEASE | RELEASE_READY; chuẩn bị bàn giao, chưa chuyển custody |
| RELEASE_READY | Admin HAND_OVER | HANDED_OVER; evidence và thời điểm bàn giao thực tế, chưa đóng hồ sơ |
| HANDED_OVER | Owner CONFIRM_RELEASE | RELEASED; owner xác nhận nhận lại, xác định thời hạn lưu dữ liệu riêng tư |
| RELEASED/CANCELLED | Thao tác mới | Từ chối; exact nonce retry không tạo thay đổi |

RECEIVE/ready/handover là báo cáo admin đã kiểm tra và thực hiện, không giả định có booking carrier.
Rút thẻ hiện dùng bàn giao trực tiếp có chứng từ; không tự gọi hành trình trả trong nước hay tạo vận đơn.
Owner không được nhập dữ liệu staff/time/location hoặc tự RECEIVE/HAND_OVER. Admin không được thay
owner xác nhận nhận lại. observedAt phải có timezone, không tương lai/không trước yêu cầu, không lùi so
với lần custody quan sát trước. RECEIVE còn phải không trước receivedAt của grading report và owner
vẫn active; người dùng không trả phí cho thời gian trước yêu cầu đồng ý.

Mỗi submission có tối đa một Holding không CANCELLED, kể cả sau RELEASED, để tránh nhận trùng cùng
thẻ từ một report cũ. Nếu hủy/reject trước RECEIVE, owner có thể tạo yêu cầu mới bằng nonce mới và
đồng ý offer hiện hành; lịch sử cũ không mở lại. Không nhận một phần manifest hoặc sửa tên/grade/thẻ
trực tiếp ở kho. Support grading/cancellation không tự thay đổi custody kho.

## Gia hạn

requestMyStorageExtension chỉ ở STORED trước endsAt, không có case PENDING. days là số nguyên trong
frozen maxExtensionDays và tổng ngày không vượt maxTotalDays đã chấp nhận. acceptedFee là **chuỗi
canonical** tính theo dailyFee đã được xác nhận, đúng scale currency (VND 0, USD/EUR 2); client phải echo đúng,
không dùng float hoặc tự tính discount. Rate/limits hợp đồng không tự đổi khi policy sau đó thay đổi.
Technical cap hiện hành có thể giảm số case/event mới được tạo, không đổi phí case đã gửi.

Case bắt đầu PENDING/revision 1, không thay endsAt/phí. Owner withdraw → WITHDRAWN; admin review →
APPROVED/REJECTED, revision 2/closedAt. Approve cần holding và case revision mới nhất, endsAt gốc khớp,
proposedEndsAt còn tương lai, owner active. Admin có thể duyệt muộn sau old endsAt nếu kỳ mới vẫn còn
hiệu lực và owner đã xin trước hạn; không hồi sinh một kỳ mới đã hết hạn. Reject/withdraw giữ phí/thời hạn
cũ. Terminal case không sửa lại; muốn xin lại phải nonce mới và còn điều kiện/quota.

Phải giải quyết/owner withdraw case PENDING trước khi REQUEST_WITHDRAWAL. Case bị reject/withdraw
vẫn tính quota. Event/case cap không ngăn đóng case đang chờ, REQUEST_WITHDRAWAL hoặc các bước
READY/HAND_OVER/CONFIRM_RELEASE. Khi event cap đạt, CANCEL_WITHDRAWAL bị chặn nên không tạo vòng
lặp vô hạn; lịch sử có thể vượt cap một số bước cuối để hoàn tất bàn giao. Tắt creation gate MANUAL vẫn
cho phép hoàn tất rút thẻ và xử lý reject/withdraw case, không nhận custody mới hoặc approve extension.

## API

Mutation cần session/CSRF. Dấu ! là req, không null/default. operationsConfirmed phải true. ID là local
positive integer; clientReference/extensionId/evidenceReference là UUID. Không có mode/demoAccepted
vì đây là luồng chính thức. Các input ngoài bảng bị từ chối.

| API | Input |
|---|---|
| myStorageOffer | submissionId:ID! |
| myStorageHolding / adminStorageHolding | id:ID! |
| myStorageHoldings / adminStorageHoldings | beforeId:ID opt, status:String opt; bỏ qua không filter, page size theo policy |
| requestMyStorageHolding | submissionId:ID!, clientReference:UUID!, expectedSubmissionRevision:Int!, termsDigest:String!, operationsConfirmed:Boolean! |
| changeMyStorageHolding | id:ID!, clientReference:UUID!, expectedRevision:Int!, action:String!, operationsConfirmed:Boolean!, message:String opt-def "" |
| adminProcessStorageHolding | id:ID!, clientReference:UUID!, expectedRevision:Int!, action:String!, observedAt:DateTime!, evidenceReference:UUID!, message:String!, operationsConfirmed:Boolean!, internalNote/internalLocation:String opt-def "" |
| requestMyStorageExtension | id:ID!, clientReference:UUID!, expectedRevision:Int!, days:Int!, acceptedFee:String!, operationsConfirmed:Boolean! |
| withdrawMyStorageExtension | id:ID!, extensionId:UUID!, clientReference:UUID!, expectedRevision:Int!, expectedExtensionRevision:Int!, operationsConfirmed:Boolean! |
| adminReviewStorageExtension | id:ID!, extensionId:UUID!, clientReference:UUID!, expectedRevision:Int!, expectedExtensionRevision:Int!, decision:String!, message:String!, evidenceReference:UUID!, operationsConfirmed:Boolean! |

Action chỉ theo bảng vòng đời, không nhận tên status thay action. decision review chỉ APPROVED/REJECTED;
owner withdraw có mutation riêng. internalLocation bắt buộc không rỗng ở RECEIVE, các action khác phải
bỏ qua/"". Internal/public text được trim/NFC, cấm null/control/surrogate, message admin không rỗng.
Max text/location theo policy. Evidence UUID là mã biên bản/bằng chứng do operator quản lý, không tải
URL/file hoặc xác minh tài liệu tự động. Owner không nhận UUID proof nội bộ.

Offer trả submissionId/resultId/submissionRevision, contract/termsDigest và flags. Holding summary gồm
IDs/status/revision/currency/agreedFeeTotal/totalDays/storedAt/endsAt/overdue/lastObservedAt/closedAt/
privateExpiresAt/createdAt và source flags. Detail thêm contract, cards, extensions và events; các trường
này null khi chỉ có summary. Contract có termsVersion/terms/feeBasis/dailyFee/initialFee/initialDays/
freeDays/maxExtensionDays/maxTotalDays/maxExtensions/maxEvents. Extensions trả id/days/fee/status/
revision/originalEndsAt/proposedEndsAt/message/createdAt/closedAt. Events trả action/status/revision,
extensionId nullable, endsAt nullable, agreedFeeTotal snapshot, occurredAt/createdAt/message; staff type
thêm actorId/internalNote/evidenceReference. Các list/detail được phân quyền, không public endpoint kho.

```graphql
query Offer($submission: ID!) {
  myStorageOffer(submissionId: $submission) {
    resultId submissionRevision termsDigest
    contract { termsVersion terms currency feeBasis dailyFee freeDays initialDays initialFee }
  }
}
```

```graphql
mutation RequestStorage($submission: ID!, $nonce: UUID!, $revision: Int!, $digest: String!) {
  requestMyStorageHolding(
    submissionId: $submission clientReference: $nonce expectedSubmissionRevision: $revision
    termsDigest: $digest operationsConfirmed: true
  ) {
    ok changed holding { id status revision agreedFeeTotal paymentCollected }
    errors { code field message }
  }
}
```

## Cấu hình và giới hạn

`.env.template` → `backend/config/modules/warehouse.toml` → strict core.policy. Áp dụng warehouse 0001,
dùng devctl init merge biến mới/giữ env/secrets/data và devctl up áp migration. Cần bật warehouse enabled;
tạo Holding/extension, RECEIVE và approve extension cần thêm POLICY_MANUAL_OPERATIONS_ENABLED=true.
Các query/owner release/ready/handover dựa vào cổng warehouse và quyền, không bị creation gate giữ thẻ.
publicConfig.warehouse cung cấp enabled/termsVersion/maxExtensionDays/pageSize; dùng offer cho phí cụ thể.

| Biến POLICY_WAREHOUSE_* | Mặc định | Giới hạn |
|---|---|---|
| ENABLED | false | true/false |
| TERMS_VERSION | storage-v1 | 1–64 ký tự ASCII chữ/số/._- |
| TERMS | English notice trong template | Không rỗng, <=2000 ký tự; giải thích đơn vị và phí được thỏa thuận |
| INITIAL_DAYS / FREE_DAYS | 30 / 30 | initial 1–365, free 0–initial; total initial <= maxTotalDays |
| DAILY_FEE_VND | 0 | Decimal string 0–1000000, VND scale 0 |
| DAILY_FEE_USD / DAILY_FEE_EUR | 0.00 / 0.00 | Decimal string 0–1000000, scale <=2; canonical output 2 decimal |
| MAX_EXTENSION_DAYS / MAX_TOTAL_DAYS | 365 / 3650 | 1–365 / 1–3650, extension <= total |
| MAX_EXTENSIONS | 10 | 1–20, mọi trạng thái retained/holding |
| MAX_EVENTS | 100 | 10–500; có ngoại lệ hoàn tất release/case đang chờ |
| MAX_HOLDINGS_PER_OWNER | 20 | 1–100, mọi holding chưa redacted, kể cả CANCELLED |
| MAX_CARDS | 100 | 1–1000, toàn manifest |
| PAGE_SIZE | 20 | 1–100 |
| MESSAGE_MAX_LENGTH / LOCATION_MAX_LENGTH | 1000 / 200 | 1–1000 / 1–200 |
| CLOSED_RETENTION_DAYS / CLEANUP_BATCH_SIZE | 365 / 50 | 1–3650 ngày / 1–1000 holdings mỗi lần chạy |

Không tự tính phí mới hoặc auto renew khi thay policy; kể cả rate=0 vẫn yêu cầu đồng ý và admin duyệt.
Không có cron tự thay trạng thái. Các giới hạn dương/fee scale/terms/bounds sai làm startup thất bại.

## Audit, retry và lưu trữ

Writer khóa actor User rồi Holding/Extension; tạo mới khóa Submission nguồn sau actor, không ghi vào
bảng Saleor. Unique live submission/pending extension/nonce/revision hỗ trợ concurrency. Case/fee/end/
state/audit commit atomic; lỗi audit rollback tất cả. Nonce theo actor trong warehouse event namespace,
ràng buộc action/entity/revision/payload/proof bằng HMAC. Exact retry trả changed=false và trạng thái
hiện tại, không khôi phục trạng thái cũ; thay payload/entity trả CONFLICT. Gate/auth/expiry vẫn áp dụng.

Custody timestamps và recorded createdAt có ý nghĩa khác nhau: admin báo observedAt thực tế, trong khi
request/review extension ghi thời gian thao tác server. Revision biểu diễn thứ tự ghi, không sửa lại lịch
sử vật lý. Source result, contract, cards và agreed fee không bị làm mới bởi query.

Holding STORED hoặc quá endsAt không tự hết hạn/xóa. Chỉ RELEASED/CANCELLED có privateExpiresAt.
`python manage.py prune_storage_private_data` redacts terminal hết hạn theo batch: cards snapshot,
shelf location, proof UUID, free text và retry digests; giữ tombstone IDs/status, days, currency, agreed
fee và lifecycle facts để chặn nhận trùng. Sau hết hạn detail/retry trả STORAGE_EXPIRED trước khi dọn.
Dữ liệu grading nguồn có quyền/vòng đời riêng, không bị xóa bởi cleanup kho. Redacted holding không
chiếm owner quota retained; RELEASED tombstone vẫn ngăn nhập lại cùng source report.

STORAGE_STATE chặn source/stage/case không hợp lệ; STORAGE_LIMIT cho card/holding/day/case/event cap;
STORAGE_EXPIRED cho private history hết hạn. AUTH_REQUIRED/FORBIDDEN, NOT_FOUND, FEATURE_DISABLED,
OPERATION_ACK_REQUIRED, VALIDATION_INVALID và CONFLICT giữ registry chung. Trạng thái custody/fee chỉ phản ánh nguồn và xác nhận được lưu; không tự chứng minh bàn giao vật lý hoặc thu tiền.

## Sử dụng trong builtin setup

Bootstrap đã xác nhận bật toàn bộ dependency grading/manual storage và tạo gói grading mẫu. Người dùng tạo grading submission, hoàn tất nhận/kết quả qua operator thực tế, chọn HOLD rồi request storage từ submission RESULT_CONFIRMED. Storage là safekeeping sau grading, theo dõi điều khoản/intake/custody/release; UI có mô tả và link đến Grading. Không tự tạo physical custody.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

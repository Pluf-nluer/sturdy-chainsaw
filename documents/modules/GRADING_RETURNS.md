[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

Luồng nghiệp vụ chính thức do admin/seller vận hành được mô tả ở [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md), có API canonical và nguồn MANUAL/isDemo=false riêng. Các API có tên/cờ demo trong tài liệu này là luồng thử tương thích, không nâng cấp dữ liệu cũ. Giới hạn, quyền sở hữu, state/revision và retention gốc tiếp tục áp dụng cho luồng chính thức.

# Grading return demonstration

F083 có quy trình yêu cầu trả trọn hồ sơ grading về địa chỉ do chủ hồ sơ xác nhận, cùng hành trình
admin mô phỏng. Nguồn luôn `GRADING_RETURN_DEMO`, `isDemo=true`, `realShipmentCreated=false`,
`physicalReceiptConfirmed=false`, kể cả khi owner xác nhận kết thúc demo. Không gọi carrier, tạo vận đơn
thật, gửi thông báo, thu phí/tiền, sửa Saleor, cập nhật custody hoặc tạo activity event.

Luồng này tách khỏi vận chuyển quốc tế/outbound và shipment đơn mua. Chỉ ghi yêu cầu/hành trình demo
chủ động; không tự chạy khi người dùng chọn RETURN_DOMESTIC. Certificate/grade vẫn là dữ liệu
operator-demo, không trở thành chứng nhận đã xác minh. Report OPERATOR_MANUAL được chặn tại luồng trả mô phỏng này; không chuyển dữ liệu thật thành demo. Không nhận URL tracking để tự fetch.

## Điều kiện và quyền

Chỉ chủ Submission đang hoạt động được yêu cầu và đọc dữ liệu của mình. Hồ sơ phải RESULT_CONFIRMED,
result mới nhất đã có quyết định CONFIRM + requestedAction RETURN_DOMESTIC của đúng owner; không còn
issue, không thiếu thẻ/sai định danh và BatchMember tương ứng còn active. Phải trả trọn bộ physical-card
references từ result đó; client không chọn subset, owner khác, result/decision khác hoặc shared batch.
Quyết định HOLD/LIST_FOR_SALE không đủ điều kiện. Luồng demo không sửa một quyết định đã ghi.

Admin cần role ADMIN đang hoạt động và permission riêng `grading.manage_grading_returns` để xem
địa chỉ riêng và cập nhật hành trình. Quyền review intake, receive, outbound batch hoặc record result
không cấp quyền này. Staff flag hoặc permission gán cho customer không đủ. Admin không được tự cập nhật
hành trình của hồ sơ mình ngoài ngoại lệ Persona fuzcake có grant ở mục GradeSubmit; owner endpoint không có admin bypass.

Cổng `grading_returns` độc lập với các cổng grading khác. Khi đã có dữ liệu đầu vào, có thể đọc/thao tác
return demo mà không bật lại module upstream. Owner bị khóa không được dùng owner API; operator được
phân quyền vẫn có thể theo dõi/cập nhật demo của hồ sơ đó. Module không tự đóng support case đang mở.

## API

| Operation | Actor | Input |
|---|---|---|
| requestMyDemoGradingReturn | Owner | submissionId, addressId, clientReference, expectedSubmissionRevision, demoAccepted, confirmAddress |
| myDemoGradingReturns | Owner | beforeId?, status? |
| myDemoGradingReturn | Owner | id |
| adminDemoGradingReturns | Admin có permission | beforeId?, status? |
| adminDemoGradingReturn | Admin có permission | id |
| adminProgressDemoGradingReturn | Admin có permission | id, clientReference, expectedRevision, status, observedAt, demoAccepted, message, location?, carrier?, trackingNumber? |
| cancelMyDemoGradingReturn | Owner | id, clientReference, expectedRevision, demoAccepted |
| confirmMyDemoGradingReturn | Owner | id, clientReference, expectedRevision, demoAccepted |

Tất cả input không có `?` là req, không null, không có mặc định. Mutation cần session/CSRF.
Trường input không được khai báo bị GraphQL từ chối. Client không ghi ownerId, actorId, source,
address snapshot, card references, phí hoặc các cờ physical/real.

| Field | Kiểu | req/opt/def | Quy tắc/mặc định |
|---|---|---|---|
| submissionId/addressId/id | ID! | req theo operation | Số nguyên dương signed-64-bit; địa chỉ/hồ sơ phải thuộc session owner |
| clientReference | UUID! | req | Mỗi thao tác mới một UUID, dùng lại khi retry đúng payload |
| expectedSubmissionRevision | Int! | req khi tạo | >=1; phiên bản Submission hiện tại từ chi tiết grading |
| expectedRevision | Int! | req khi chuyển bước | >=1; phiên bản ReturnRequest, không phải Submission |
| demoAccepted | Boolean! | req | Phải true trên mọi mutation kể cả retry |
| confirmAddress | Boolean! | req khi tạo | Phải true, xác nhận sao chép địa chỉ đã chọn vào yêu cầu riêng |
| status | String! | req trên admin progress | PACKED/IN_TRANSIT/DELAYED/DELIVERED/CANCELLED theo bảng trạng thái |
| observedAt | DateTime! | req trên admin progress | Có timezone, không tương lai, không trước lastObservedAt |
| message | String! | req trên admin progress | Plain text, trim, 1..messageMaxLength; owner đọc được |
| location | String | opt-def trên admin progress | Bỏ qua `""`, null sai; tối đa 200 ký tự |
| carrier/trackingNumber | String | opt-def trên admin progress | Bỏ qua `""`, null sai; tối đa 100 ký tự; chỉ điền khi PACKED → IN_TRANSIT |
| beforeId | ID | opt trên list | Bỏ qua/null trang đầu; ID dương, cursor ID giảm dần |
| status | String | opt trên list | Bỏ qua/null không lọc; chỉ trạng thái ở bảng bên dưới |

## Địa chỉ và manifest

Client đọc sổ địa chỉ, kiểm tra dữ liệu, rồi gửi addressId với confirmAddress=true. Server chỉ đọc địa chỉ
của owner và sao chép recipient, phoneNumber, company, streetLine1/2, city, district, region, postalCode,
country, deliveryNote. Tên người nhận, dòng địa chỉ đầu, city, country và phone không được rỗng; phone
đúng cú pháp E.164, country đúng hai chữ A–Z. Các trường còn lại chấp nhận chuỗi rỗng; mọi trường có
maxlength tương ứng [ADDRESS_BOOK](ADDRESS_BOOK.md), không control chars. Không xác minh địa chỉ
ngoài đời, số điện thoại hoặc phạm vi dịch vụ carrier trong demo.

Server kiểm lại chính dữ liệu Address đã lưu khi tạo snapshot, kể cả dữ liệu legacy; có addressId hợp lệ không thay validation nội dung. Hàm kiểm snapshot không ghi database; create vẫn kiểm owner và khóa hàng trước khi gọi, rồi lưu snapshot cùng request/event trong transaction. Những giá trị PostgreSQL không thể lưu như NUL hoặc chuỗi vượt cột không được đưa vào database chỉ để kiểm validator.

Snapshot riêng không đổi khi sửa/xóa Address; không có thao tác sửa địa chỉ trong một yêu cầu đã tạo.
Nếu cần sửa, owner hủy trước dispatch demo rồi tạo yêu cầu mới với nonce mới, trong quota. Retry nonce
cũ sau khi xóa Address vẫn trả snapshot ban đầu; không lấy lại dữ liệu hiện tại để ghi đè.

Chỉ lưu physical card references đã bind tới immutable result/decision của đúng submission. Không
sao chép danh sách thẻ của member khác, ảnh/chứng từ shared batch, hoặc nhận manifest từ client.
Mọi chuyển bước ngoài CANCELLED kiểm lại result/decision/member vẫn đủ điều kiện. Hủy trước dispatch
vẫn được phép khi điều kiện upstream không còn đúng. Không giải phóng active outbound allocation
và không tạo cam kết thẻ thật đang ở địa chỉ nào.

## Trạng thái demo

| Hiện tại | Actor/thao tác | Tiếp theo |
|---|---|---|
| Chưa có request không CANCELLED | Owner request | REQUESTED, revision 1, một event |
| REQUESTED | Admin đóng gói demo | PACKED |
| REQUESTED/PACKED | Owner hoặc admin hủy demo | CANCELLED |
| PACKED | Admin ghi carrier + tracking demo | IN_TRANSIT |
| IN_TRANSIT | Admin báo chậm/đến nơi demo | DELAYED/DELIVERED |
| DELAYED | Admin báo hành trình demo | IN_TRANSIT/DELAYED/DELIVERED |
| DELIVERED | Owner xác nhận kết thúc demo | OWNER_CONFIRMED |
| OWNER_CONFIRMED/CANCELLED | Thao tác mới | Từ chối, terminal |

Không cho nhảy REQUESTED → DELIVERED hoặc hủy sau IN_TRANSIT. Admin không xác nhận thay owner.
Carrier/tracking chỉ được đặt ở PACKED → IN_TRANSIT và không đổi về sau; các cập nhật khác phải bỏ qua
hoặc gửi chuỗi rỗng cho hai trường này. DELAYED → IN_TRANSIT giữ tracking đã có.

Mỗi thay đổi tăng ReturnRequest.revision và append event trong cùng transaction. observedAt là timestamp
admin báo cho demo, createdAt là thời gian server ghi; owner action dùng giờ server. Không backdate trước
lần quan sát trước, không đảo lại timeline. Owner không gửi location/message cho cancel/confirm.

DELIVERED là admin mô phỏng giao đến, chưa phải owner xác nhận. OWNER_CONFIRMED chỉ đặt
ownerConfirmedDemo=true; physicalReceiptConfirmed và realShipmentCreated vẫn false. Không sửa trạng thái,
revision, event hoặc tiền trên Submission; Submission vẫn RESULT_CONFIRMED. Đọc tiến trình trả riêng qua
API này. [GRADING_RESULTS](GRADING_RESULTS.md) vẫn trả actionExecuted=false, vì quyết định không tự
thực thi chuyển phát thật. Kết quả grading, chứng nhận, seller listing và hợp đồng kho không thay đổi.

## Projection và lỗi

Mutation trả `ok`, `changed`, `request` nullable khi lỗi và `errors[{code,severity,field,message,params}]`.
Request summary gồm id, submissionId, resultId, decisionId, status, revision, source/isDemo,
realShipmentCreated, physicalReceiptConfirmed, ownerConfirmedDemo, cardCount, createdAt,
lastObservedAt, closedAt nullable và privateExpiresAt nullable. Admin summary thêm ownerId; ownerId
trên owner projection là null. List trả `items`, `hasNextPage`, `endId` nullable khi rỗng; page size server,
ID giảm dần, không hứa snapshot isolation khi chuyển trang.

List không trả address, cardReferences, events, carrier hoặc trackingNumber; chọn các trường này trả null.
Chi tiết mới có snapshot địa chỉ, cardReferences, carrier/tracking (có thể chuỗi rỗng trước dispatch) và
các event theo revision tăng dần. Event có status, revision, observedAt, location/message (có thể rỗng),
createdAt và actorId (chỉ admin, owner nhận null). Không có internal notes hoặc public endpoint.
Message/location là thông tin được phép cho owner xem; operator không nhập thông tin mật/bên thứ ba.

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED/AUTH_FORBIDDEN | Session/active/role/permission sai hoặc tự xử lý hành trình |
| FEATURE_DISABLED | Cổng riêng chưa bật |
| NOT_FOUND | Không tồn tại hoặc không thuộc owner; gồm addressId |
| GRADING_RETURN_ACK_REQUIRED | Chưa chấp nhận demo hoặc chưa xác nhận sao chép địa chỉ |
| GRADING_RETURN_INELIGIBLE | Result/decision/member/thẻ không đủ điều kiện |
| GRADING_RETURN_STATE | Đã có request không CANCELLED hoặc chuyển bước sai |
| GRADING_RETURN_LIMIT | Hết quota request hoặc event |
| GRADING_RETURN_EXPIRED | Request đã hết hạn truy cập riêng tư/đã redacted |
| CONFLICT | Nonce khác payload/actor hoặc revision cũ |
| VALIDATION_INVALID | ID/UUID/text/null/date/tracking/address sai |

Query dùng GraphQL error extensions.code; mutation lỗi không commit riêng status hoặc audit.

## Retry, khóa và giới hạn

Nonce tạo duy nhất theo owner; fingerprint bao gồm Submission, addressId và expectedSubmissionRevision.
Nonce chuyển bước duy nhất theo request; fingerprint gồm actor, stage, expectedRevision, observedAt và
text/tracking đã chuẩn hóa. Retry đúng payload được xét trước stale revision check và trả trạng thái hiện tại,
changed=false. Payload hoặc actor khác với nonce cũ trả CONFLICT; không tái tạo request đã hủy và không
khôi phục dữ liệu đã redacted. Dùng nonce mới cho mọi thao tác mới, kể cả sau hủy hoặc đổi địa chỉ.
HMAC dùng SECRET_KEY; xoay key có thể khiến nonce cũ CONFLICT, cần đọc lại trạng thái để đối chiếu.

Tạo khóa actor → Submission → Address; chuyển bước khóa actor → Submission → ReturnRequest,
không lấy thêm owner lock sau Submission. Sổ địa chỉ khóa cùng owner trước khi sửa/xóa. Cleanup khóa
Submission → ReturnRequest và không lấy actor lock. Unique constraints chặn request không CANCELLED
thứ hai trên một submission và chặn event/nonce/revision trùng. SQLite không xác nhận row-lock races
trên PostgreSQL; không hứa exactly-once hoặc transaction xuyên carrier.

## Policy và thời hạn dữ liệu

Các biến đi qua `.env.template` → `config/modules/grading_returns.toml` → validated policy.
`publicConfig.gradingReturns` trả hướng dẫn client cùng isDemo=true.

| Biến | Mặc định | Giới hạn |
|---|---|---|
| POLICY_GRADING_RETURNS_ENABLED | false | true/false |
| POLICY_GRADING_RETURNS_PAGE_SIZE | 20 | 1–100 |
| POLICY_GRADING_RETURNS_MAX_REQUESTS_PER_SUBMISSION | 10 | 1–50, tổng lifetime gồm cancelled/redacted tombstones |
| POLICY_GRADING_RETURNS_MAX_EVENTS | 30 | 5–100, gồm event tạo |
| POLICY_GRADING_RETURNS_MESSAGE_MAX_LENGTH | 1000 | 1–1000 |
| POLICY_GRADING_RETURNS_CLOSED_RETENTION_DAYS | 90 | 1–365 |
| POLICY_GRADING_RETURNS_CLEANUP_BATCH_SIZE | 100 | 1–1000 |

Khi đạt event cap, vẫn cho một DELIVERED và một OWNER_CONFIRMED để kết thúc hành trình, hoặc CANCELLED
nếu còn trước dispatch. Tổng tối đa maxEvents+2, không mở lại sau terminal. Quota lifetime không được giải
phóng bởi redaction, nhằm giữ giới hạn số tombstone/audit trên mỗi submission.

Request chưa terminal, kể cả DELIVERED chưa được owner xác nhận, không tự hết hạn. Terminal snapshot
privateExpiresAt = closedAt + policy retention tại thời điểm đóng; thay policy không sửa deadline cũ.
Đến hạn, list loại record, detail/mutation/retry trả GRADING_RETURN_EXPIRED, kể cả trước cleanup vật lý.
Không tự ghi/cleanup khi đọc. Operator chủ động chạy định kỳ trong container API:

```bash
python manage.py prune_grading_return_private_data
```

Mỗi lần chỉ xử lý một batch; không tự cài scheduler. Cleanup chạy cả khi feature disabled. Trong một giao dịch,
xóa address snapshot/address ID, carrier/tracking, request digest và mọi event message/location/digest,
đánh dấu redactedAt. Giữ tombstone gồm owner/submission/result/decision, nonce/revision/stage/timestamp,
physical references và actor IDs để chặn gửi trùng và giữ provenance. Những dữ liệu còn giữ vẫn private,
không hiện trong API sau hạn; không dùng tombstone làm bằng chứng giao hàng thật. Giữ User, Address gốc,
Submission, result/decision và các nghiệp vụ khác. Không xóa bản backup hoặc bản client từng tải.

## Ví dụ

```graphql
mutation RequestReturn($submission: ID!, $address: ID!, $nonce: UUID!, $revision: Int!) {
  requestMyDemoGradingReturn(
    submissionId: $submission addressId: $address clientReference: $nonce
    expectedSubmissionRevision: $revision demoAccepted: true confirmAddress: true
  ) {
    ok changed
    request { id status revision source isDemo realShipmentCreated address { recipient country } }
    errors { code field message }
  }
}
```

Admin dùng request revision hiện tại và timestamp có timezone. Trước tiên chuyển PACKED, sau đó:

```graphql
mutation DemoDispatch($id: ID!, $nonce: UUID!, $revision: Int!, $observed: DateTime!) {
  adminProgressDemoGradingReturn(
    id: $id clientReference: $nonce expectedRevision: $revision status: "IN_TRANSIT"
    observedAt: $observed demoAccepted: true message: "Demo parcel entered transit."
    carrier: "Demo Carrier" trackingNumber: "DEMO-GRADING-RETURN-1"
  ) {
    ok changed
    request { id status revision physicalReceiptConfirmed }
    errors { code field message }
  }
}
```

Owner dùng `myDemoGradingReturn(id)` để đọc hành trình và sau DELIVERED gọi
`confirmMyDemoGradingReturn(id, clientReference, expectedRevision, demoAccepted: true)`.
Đây là kết thúc demo, không phải biên bản nhận thẻ thật.

## Hỗ trợ theo chặng trả owner

[GRADING_SHIPMENT_CASES](GRADING_SHIPMENT_CASES.md) hỗ trợ RETURN_TO_OWNER từ request MANUAL còn hạn của chính owner. Không copy địa chỉ/phone/evidence, không dùng DEMO hoặc request CANCELLED/OWNER_CONFIRMED cho inquiry vận chuyển mới. Quyết định case không đổi carrier/status hoặc owner receipt.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

## Liên kết hành trình quốc tế

Với hồ sơ đã theo dõi GradeSubmit, chuyển kiện MANUAL sang IN_TRANSIT cần actual international-return parcel RECEIVED của đúng active outbound batch. PACKED hoặc owner chọn RETURN_DOMESTIC chưa đủ căn cứ bàn giao nội địa. Timeline bước 20/21 không tự cập nhật kiện hoặc xác nhận owner; bước 22 cần OWNER_CONFIRMED. Tombstone terminal sau private redaction giữ căn cứ xác nhận mà không trả lại địa chỉ.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

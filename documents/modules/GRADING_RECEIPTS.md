[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Grading physical receipts and owner confirmation

Module `apps.grading.receipts` nối tiếp [GRADING_SUBMISSIONS](GRADING_SUBMISSIONS.md): kho nhận thẻ vật lý, ghi nhận kiện hàng/chứng từ, đối chiếu từng thẻ và gửi bản ghi cho người gửi xác nhận. Có đường bàn giao qua vận chuyển và trực tiếp. Người gửi xem ảnh/thông tin thực nhận, xác nhận hoặc phản đối; kho sửa bằng một phiên bản mới, không ghi đè chứng cứ cũ.

`READY_TO_SEND` vẫn chỉ là duyệt gửi. `RECEIPT_REVIEW` mới thể hiện nhân viên đã ghi nhận tiếp nhận. `RECEIPT_CONFIRMED` yêu cầu chính owner xác nhận bản ghi mới nhất, có ít nhất một thẻ và không còn sai lệch chưa giải quyết. Đây không phải xác nhận điểm grading, thanh toán, quyền sở hữu pháp lý hoặc việc đã gửi tổ chức grading. Gom lô/bàn giao outbound được xử lý riêng ở [GRADING_BATCHES](GRADING_BATCHES.md); luồng tiếp nhận không thực hiện trả hàng hay thu tiền.

## Bật và cấp quyền

Giữ env/dữ liệu, cập nhật source, chạy init/up để thêm biến và migration:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

Luồng đăng ký phải được cấu hình đúng như GRADING_SUBMISSIONS. Cổng tiếp nhận vật lý độc lập, mặc định tắt:

```dotenv
POLICY_GRADING_RECEIPTS_ENABLED=true
```

Sau khi sửa env, chạy up để service nhận cấu hình. Chỉ bật khi nhân viên có thể thực hiện tiếp nhận thực và hướng dẫn người gửi xem/xác nhận qua API; không seed biên bản hoặc ảnh thật giả lập.

Nhân viên kho cần account đang hoạt động, role ADMIN và permission **`grading.receive_grading_cards`**. Quyền reviewer hồ sơ hoặc quản lý gói không thay thế quyền này. Ngoài ngoại lệ Persona/grant ở mục GradeSubmit, nhân viên không được tự ghi nhận hồ sơ của chính mình. Operator cấp qua group hoặc Django shell, không qua public API:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py shell
```

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
operator = User.objects.get(username="warehouse_operator")
assert operator.is_active and operator.role == "ADMIN"
operator.user_permissions.add(Permission.objects.get(
    content_type__app_label="grading", codename="receive_grading_cards"
))
```

Tên account là ví dụ; thay bằng nhân viên được phê duyệt. Xác thực session và CSRF theo [ACCOUNTS](ACCOUNTS.md).

## Luồng và trạng thái

1. Kho đọc hồ sơ đã READY_TO_SEND, kiểm tra người gửi/kiện hàng thực tế và ghi thời điểm nhận có timezone.
2. Kho chụp ảnh mới kiện hàng/cảnh bàn giao, nhãn gửi/phiếu kê khi có và hai mặt mỗi thẻ. Tải từng ảnh qua GraphQL, chưa tạo biên bản; ảnh nháp chỉ nhân viên có quyền kho đọc được.
3. Gửi biên bản đầy đủ: cách bàn giao, tình trạng kiện, ghi chú nhãn/phiếu kê, danh sách thực nhận, mã đối chiếu và ID ảnh. Hồ sơ chuyển RECEIPT_REVIEW, có lịch sử và phiên bản bất biến.
4. Owner xem bản mới nhất. CONFIRM chỉ thành công khi bản ghi đã đủ điều kiện; DISPUTE cần giải thích và chuyển RECEIPT_DISPUTED.
5. Kho ghi phiên bản mới sau khi kiểm tra/giải quyết. Mỗi phiên bản tiếp theo phải có resolutionNote. Các sai lệch vẫn được giữ trong observedIssues; những sai lệch đã giải quyết phải được liệt kê rõ kèm giải thích.
6. Owner xác nhận phiên bản mới bằng receiptId và revision hiện tại. Khi RECEIPT_CONFIRMED, API không cho tải thêm ảnh mới/sửa biên bản hoặc đổi quyết định. Không có tự xác nhận theo thời gian.

| Trạng thái | Thao tác được phép |
|---|---|
| READY_TO_SEND | Nhân viên kho tải ảnh, ghi biên bản đầu tiên |
| RECEIPT_REVIEW | Owner CONFIRM/DISPUTE; kho có thể ghi phiên bản sửa với giải thích |
| RECEIPT_DISPUTED | Kho kiểm tra và ghi phiên bản mới; owner chưa thể bỏ qua phản đối để xác nhận bản cũ |
| RECEIPT_CONFIRMED | Đọc hồ sơ/ảnh/lịch sử; không mở lại/sửa hoặc tự gom lô |

Review/cancel trước gửi không cho đổi các trạng thái tiếp nhận. Hồ sơ tiếp nhận vẫn tính vào maxOpenSubmissions cho đến khi vòng đời nghiệp vụ về sau kết thúc; không tự xóa/xuất kho để giải phóng hạn mức. Các luồng gom lô phải kiểm tra trạng thái xác nhận và liên kết đúng biên bản; module này chưa thực hiện gom lô.

## API

Các operation GraphQL dùng `POST /graphql/`:

| Operation | Quyền / ý nghĩa |
|---|---|
| uploadGradingIntakeImage | Kho; tải một ảnh gắn với hồ sơ, vai trò ảnh và mã thẻ |
| recordGradingReceipt | Kho; ghi phiên bản biên bản đầy đủ, giữ nguyên bản trước |
| myGradingReceipt(id) | Owner; bản mới nhất hoặc null nếu chưa có |
| myGradingReceiptHistory(id, first, beforeId) | Owner; lịch sử các phiên bản biên bản |
| adminGradingReceipt(id) | Kho; bản mới nhất, không cấp bằng quyền reviewer |
| adminGradingReceiptHistory(id, first, beforeId) | Kho; lịch sử các phiên bản |
| decideMyGradingReceipt | Owner; xác nhận hoặc phản đối bản mới nhất |
| myGradingSubmissionHistory | Owner; sự kiện vòng đời, thêm receiptId nullable để đối chiếu đúng phiên bản |

Trong các operation trên, `id` luôn là **ID hồ sơ Submission**, không phải ID biên bản. `receiptId` là ID biên bản cần owner xác nhận. `expectedRevision` là revision hiện tại của hồ sơ; ảnh tải lên không tự tăng revision, ghi biên bản/xác nhận/phản đối có tăng revision. Trang history theo ID giảm dần, first mặc định/tối đa theo POLICY_GRADING_SUBMISSIONS_PAGE_SIZE; beforeId lấy từ endId. Response trang có items, hasNextPage, endId.

Receipt output: id, submissionId, payload, observedIssues, unresolvedIssues, images, recordedRevision, submissionRevision, submissionStatus, createdAt. recordedRevision là revision khi biên bản được ghi; submissionRevision/status là trạng thái hồ sơ hiện tại, kể cả khi đọc một biên bản cũ. payload JSON dùng key snake_case; URL ảnh là relative URL có kiểm tra quyền, không phải static URL hay capability công khai. Snapshot không có ID/credential của nhân viên. Actor vẫn được lưu trong audit nội bộ.

## Input và validation

`req`: bắt buộc, không null. `def`: server mặc định khi bỏ qua. `opt`: có thể bỏ qua hoặc null nếu bảng cho phép. Text def bỏ qua dùng chuỗi rỗng; null tường minh bị từ chối. Không nhận actor/owner, filesystem path hoặc URL để backend tải ảnh.

| uploadGradingIntakeImage | Kiểu / chế độ | Giới hạn / ví dụ |
|---|---|---|
| id, expectedRevision | ID/Int / req | Hồ sơ đang được ghi nhận, revision khớp |
| clientReference | UUID / req | Một UUID/ảnh, giữ nguyên khi retry |
| kind | String / req | PACKAGE, LABEL, PACKING_LIST, FRONT, BACK |
| cardReference | String / def | `""`; FRONT/BACK phải là mã thẻ thực nhận 1–64 ký tự, các kind khác phải rỗng |
| imageBase64 | String / req | Raw base64 JPEG/PNG một frame; không có tiền tố data URL |

Ảnh giới hạn byte/pixel, giải mã đầy đủ, áp EXIF orientation, thu nhỏ, bỏ EXIF/ICC/text metadata, xuất JPEG RGB. Alpha chuyển nền trắng. Ảnh hỏng, animation/format khác hoặc vượt hạn mức bị từ chối. Ảnh này là bản chuẩn hóa phục vụ đối soát, không giữ bản gốc hoặc chứng minh tính xác thực bằng EXIF. Nhân viên phải chụp ảnh mới đúng quy trình; server chỉ kiểm tra **thời gian upload** không trước receivedAt, không chứng minh thời điểm camera chụp hay danh tính thẻ bằng AI/OCR.

| recordGradingReceipt | Kiểu / chế độ | Quy tắc |
|---|---|---|
| id, clientReference, expectedRevision | ID/UUID/Int / req | UUID riêng cho một phiên bản biên bản; revision hồ sơ khớp |
| input | IntakeReceiptInput / req | Full replacement cho một phiên bản mới, không patch bản cũ |
| handoverMethod | String / req | COURIER hoặc DIRECT |
| receivedAt | DateTime / req | Có timezone, không tương lai; trong receiptLookbackDays trước thời điểm gọi |
| packageCondition | String / req | INTACT, DAMAGED, OPENED |
| packageImageId | ID / req | Ảnh PACKAGE cùng hồ sơ; DIRECT có thể là ảnh cảnh bàn giao |
| labelNote | String / def | `""`; COURIER bắt buộc mô tả thông tin đối chiếu nhãn gửi |
| labelImageId | ID / opt | Null/bỏ qua được với DIRECT; COURIER phải có ảnh LABEL |
| packingListPresent | Boolean / req | Có phiếu kê trong kiện/bàn giao hay không |
| packingListImageId | ID / opt | Phải có ảnh PACKING_LIST khi present=true; phải null khi false |
| documentNotes | String / def | `""`; COURIER thiếu phiếu kê phải giải thích |
| cards | List<ReceivedCardInput> / req | 0–maxCards; cho phép ghi kiện rỗng nhưng không cho xác nhận biên bản không có thẻ |
| resolvedIssues | List<String> / def | `[]`; tập con không trùng của observedIssues, không tự xóa sai lệch đã quan sát |
| resolutionNote | String / def | `""`; bắt buộc khi có resolvedIssues hoặc khi ghi phiên bản tiếp theo |

Các đoạn text trên và message owner dùng textMaxLength. Chỉ ghi thông tin nhãn/phiếu kê cần để đối chiếu; không sao chép dữ liệu liên hệ sang danh sách công khai. DIRECT có thể bỏ chứng từ vận chuyển nhưng vẫn cần ảnh bàn giao và hai mặt từng thẻ, cùng xác nhận owner.

| ReceivedCardInput | Kiểu / chế độ | Quy tắc |
|---|---|---|
| reference | String / req | Mã nhận dạng do kho đặt, 1–64, unique trong biên bản; phải khớp cardReference của ảnh |
| declaredReference | String / opt | Nhãn thẻ đã khai báo hoặc null cho thẻ ngoài khai báo; một nhãn khai báo không ghép hai thẻ thực nhận |
| name | String / req | 1–150 ký tự; tên thẻ thực nhận |
| setName / number / language / notes | String / def | `""`; tối đa lần lượt 120/80/40/500 ký tự |
| condition | String / req | AS_DECLARED, DIFFERENT, DAMAGED; không phải điểm grading |
| identityMatches | Boolean / req | Kết luận đối chiếu của nhân viên; server vẫn kiểm tra khác biệt text nhận dạng đã khai báo |
| frontImageId / backImageId | ID / req | Ảnh FRONT/BACK đúng hồ sơ và reference |

Ảnh không được dùng lại cho hai vị trí trong cùng biên bản, không lấy ảnh hồ sơ khác hoặc ảnh có role/reference khác. Có thể dùng lại ảnh đã kiểm tra của phiên bản trước nếu vẫn đúng thẻ/cách đối chiếu; nếu chụp lại phải upload ảnh mới. Bản cũ giữ ảnh gốc của phiên bản đó.

Text normalize NFC, trim, CRLF/CR thành LF, từ chối control ngoài newline/tab và surrogate. Đếm ký tự Python trước/sau normalize, không đếm grapheme. Client render plain text và escape HTML. ID phải là số nguyên dương signed 64-bit.

## Sai lệch và xác nhận

Server tự tổng hợp các loại sau, không nhận danh sách observedIssues tùy ý từ client:

| Issue | Khi phát sinh |
|---|---|
| MISSING_CARDS | Có reference khai báo chưa được ghép thẻ thực nhận |
| UNEXPECTED_CARDS | Thẻ thực nhận không có declaredReference |
| IDENTITY_MISMATCH | identityMatches=false hoặc thông tin nhận dạng đã khai báo khác thực nhận |
| CARD_CONDITION | condition khác AS_DECLARED |
| PACKAGE_CONDITION | packageCondition khác INTACT |
| PACKING_LIST_MISSING | COURIER thiếu phiếu kê |

Nhân viên ghi nhận cách giải quyết bằng resolvedIssues + resolutionNote, ví dụ kiện ngoài hỏng nhưng thẻ được kiểm tra và người gửi được thông báo. Đây là kết luận nghiệp vụ của nhân viên, không tự động chứng minh đã khắc phục. Owner vẫn xem toàn bộ observedIssues, lời giải thích và ảnh rồi quyết định. unresolvedIssues = observedIssues trừ resolvedIssues. CONFIRM không được phép khi unresolvedIssues còn hoặc cards rỗng.

`decideMyGradingReceipt` nhận id, receiptId, expectedRevision, decision=CONFIRM/DISPUTE và message def="". DISPUTE cần message không rỗng; CONFIRM là thao tác chủ động với đúng receiptId mới nhất. Kho không được gọi thay owner. Nếu kho đã ghi phiên bản mới hoặc revision đã đổi, thao tác cũ trả CONFLICT. Sự kiện OWNER_CONFIRMED/OWNER_DISPUTED liên kết FK tới đúng biên bản, giữ được lịch sử xác nhận.

## Ví dụ gọi

Trước tiên nhân viên nhận thẻ thực, chụp và upload ba ảnh cho một thẻ bàn giao trực tiếp. Dùng UUID khác cho mỗi ảnh; package và hai mặt dưới đây là biến base64 do client gửi, không phải URL:

```graphql
mutation Upload($data: String!, $ref: UUID!) {
  uploadGradingIntakeImage(
    id: "12", expectedRevision: 2, clientReference: $ref,
    kind: "FRONT", cardReference: "warehouse-001", imageBase64: $data
  ) {
    ok changed image { id kind cardReference url } errors { code field }
  }
}
```

Lặp cho BACK cùng reference và PACKAGE với cardReference rỗng. Nếu hồ sơ đổi revision, đọc lại trước khi tiếp tục. Ghi biên bản bằng các ID ảnh thực đã trả về:

```graphql
mutation Record($ref: UUID!, $receivedAt: DateTime!) {
  recordGradingReceipt(id: "12", clientReference: $ref, expectedRevision: 2, input: {
    handoverMethod: "DIRECT", receivedAt: $receivedAt,
    packageCondition: "INTACT", packageImageId: "41", packingListPresent: false,
    cards: [{
      reference: "warehouse-001", declaredReference: "card-001",
      name: "English card", language: "English",
      condition: "AS_DECLARED", identityMatches: true,
      frontImageId: "42", backImageId: "43"
    }]
  }) {
    ok changed
    receipt { id recordedRevision submissionRevision submissionStatus payload observedIssues unresolvedIssues images { id url } }
    errors { code field message }
  }
}
```

Các ID/revision là minh họa, phải thay bằng dữ liệu thực. receivedAt phải là lúc kho nhận thực tế có timezone; các ảnh phải được upload sau mốc đó. Người gửi đăng nhập bằng account của mình:

```graphql
query {
  myGradingReceipt(id: "12") {
    id payload observedIssues unresolvedIssues submissionRevision submissionStatus
    images { id kind cardReference url }
  }
  myGradingSubmissionHistory(id: "12") {
    items { status reason message receiptId revision createdAt }
    hasNextPage endId
  }
}
```

Client tải từng URL ảnh bằng session cùng origin. Sau khi xem và đối chiếu, owner xác nhận:

```graphql
mutation {
  decideMyGradingReceipt(id: "12", receiptId: "7", expectedRevision: 3, decision: "CONFIRM") {
    ok changed receipt { id submissionRevision submissionStatus }
    errors { code field message }
  }
}
```

Nếu không khớp, dùng DISPUTE và message rõ nội dung cần kiểm tra. Kho đọc trạng thái mới, ghi phiên bản tiếp theo bằng UUID mới, revision mới nhất và resolutionNote. Không sửa snapshot khai báo ban đầu hoặc ghi đè phiên bản cũ. Owner đọc lại biên bản mới trước khi xác nhận.

## Đọc ảnh riêng tư và lưu trữ

`GET/HEAD /api/grading/intake-images/<image_id>/` chỉ trả ảnh khi account đang hoạt động và hai cổng submissions/receipts đều bật. Chủ hồ sơ đọc được ảnh đã gắn vào ít nhất một phiên bản biên bản của mình; ảnh nháp chưa gắn chỉ nhân viên kho có quyền đọc. Reviewer/guide manager không có quyền kho không được đọc ảnh của người khác. Không có bearer capability hoặc static path; biết ID/URL không cấp quyền. ID không tồn tại, quá lớn hoặc ngoài quyền cùng trả 404; method khác trả 405. Response có private/no-store, nosniff, không trả 304 bỏ qua kiểm tra quyền. Không thể thu hồi bản sao ảnh đã tải về.

Metadata ảnh và blob JPEG ở hai bảng riêng trong database nghiệp vụ fuzzy-pancake; list/biên bản không tải blob. Blob/metadata commit chung; biên bản/event/quan hệ ảnh cũng commit chung. Không ghi file media công khai, không fetch URL hoặc gọi Saleor/activity. Ảnh, biên bản cũ, ảnh nháp và lịch sử đều nằm trong backup DB; không tự dọn/xóa chứng cứ. Mỗi hồ sơ có giới hạn tổng byte, số ảnh và số phiên bản; khi chạm hạn mức phải liên hệ operator, không ghi đè ảnh để vượt giới hạn. FK audit bảo vệ biên bản đã dùng; xóa dữ liệu phải theo quy trình vận hành riêng, tính cả backup.

## Cấu hình và retry

Manifest: `backend/config/modules/grading_receipts.toml`. Client đọc giới hạn qua publicConfig.gradingReceipts, không được thay giới hạn server.

| POLICY_GRADING_RECEIPTS_* | Mặc định | Giới hạn |
|---|---:|---|
| ENABLED | false | true/false; cần submissions enabled để truy cập |
| MAX_CARDS | 30 | 1–100, số thẻ thực nhận một biên bản |
| MAX_IMAGES | 96 | 1–250, cả ảnh nháp và ảnh các phiên bản cũ |
| MAX_VERSIONS | 10 | 1–25 |
| TEXT_MAX_LENGTH | 1000 | 1–2000 |
| RECEIPT_LOOKBACK_DAYS | 30 | 1–365, giới hạn receivedAt |
| IMAGE_INPUT_MAX_BYTES | 1048576 | 1–1048576, trước base64; client có thể phải nén/resize ảnh máy ảnh trước upload |
| IMAGE_MAX_PIXELS | 16000000 | 1–16000000 |
| IMAGE_MAX_SIDE | 1200 | 64–1600 |
| IMAGE_MAX_BYTES | 262144 | 1–524288, JPEG chuẩn hóa; không lớn hơn tổng byte hồ sơ |
| SUBMISSION_MAX_BYTES | 16777216 | 1–33554432, tổng ảnh chuẩn hóa một hồ sơ |

Mỗi thẻ cần hai ảnh riêng, cộng ảnh kiện/chứng từ; quota ảnh có thể giới hạn thực tế thấp hơn maxCards khi giữ nhiều phiên bản. HTTP body limit của API/proxy vẫn áp dụng; upload từng ảnh trong giới hạn, không gửi toàn bộ album trong một request.

UUID upload unique theo hồ sơ; replay cùng nội dung JPEG đã normalize/kind/reference trả changed=false, không tiêu quota. UUID biên bản unique theo hồ sơ; cùng payload đã normalize trả phiên bản đó với trạng thái hồ sơ hiện tại, không reset quyết định owner. Payload khác cùng UUID trả CONFLICT. Replay vẫn cần quyền/cổng và payload đáp ứng giới hạn hiện tại, gồm lookback receivedAt; không hứa chống trùng sau khi dữ liệu bị xóa theo quy trình vận hành.

Sau mất response, retry cùng UUID/payload hoặc đọc lại bản mới nhất/history. Không tự tăng revision để ghi đè hành động vừa xảy ra. CONFIRM lại RECEIPT_CONFIRMED với receiptId và revision hiện tại trả changed=false; revision cũ vẫn CONFLICT. DISPUTE sau phản đối phải chờ bản sửa mới, không tạo nhiều event trùng. Các write khóa actor rồi hồ sơ; đọc biên bản khóa hồ sơ trong transaction ngắn để trạng thái/revision không trộn với phiên bản mới. SQLite tests không chứng minh concurrency PostgreSQL hoặc exactly-once trên mạng.

## Lỗi

| Code | Xử lý |
|---|---|
| AUTH_REQUIRED / AUTH_FORBIDDEN | Đăng nhập đúng owner/nhân viên có quyền kho; cấm self-receipt ngoài phạm vi fuzcake được cấp quyền |
| FEATURE_DISABLED | Bật cổng receipts/submissions theo cấu hình vận hành |
| NOT_FOUND | Hồ sơ/ảnh ngoài quyền hoặc không tồn tại; không dò ID của người khác |
| VALIDATION_INVALID | Sửa ngày, role/reference ảnh, mapping thẻ, resolution hoặc input theo bảng |
| CONFLICT | UUID khác payload, revision cũ hoặc receiptId không phải bản mới nhất |
| GRADING_RECEIPT_LIMIT | Vượt giới hạn ảnh/byte/phiên bản; không ghi đè chứng cứ |
| GRADING_RECEIPT_UNRESOLVED | Chưa giải quyết sai lệch hoặc không có thẻ thực nhận; không cho xác nhận |
| GRADING_SUBMISSION_STATE | Không được tải/ghi sau xác nhận, hoặc quyết định sai trạng thái |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa hợp đồng GraphQL |
| INTERNAL_ERROR | Đối chiếu kết quả bằng UUID/history trước retry; không trả thành công giả |

Mutation trả ok/changed/receipt hoặc image/errors; query dùng top-level errors với extensions.code. HTTP 200 không đủ kết luận thành công. Lỗi mạng có thể xảy ra sau commit và không thể bảo đảm trả JSON tới client. Xem [ERRORS](../ERRORS.md).

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

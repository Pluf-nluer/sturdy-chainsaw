[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Outbound grading batches

`apps.grading.batches` lập danh sách gửi tổ chức grading từ các hồ sơ đã được người gửi xác nhận ở [GRADING_RECEIPTS](GRADING_RECEIPTS.md). Kho gom **trọn hồ sơ** vào lô, lưu danh sách thẻ thực nhận, chứng từ bàn giao và mã vận chuyển. Người gửi tra cứu lô chứa thẻ của mình và các cập nhật tiến độ được nhân viên công bố.

Bản API này ghi nhận việc bàn giao thực tế do nhân viên xác nhận, không đặt dịch vụ vận chuyển, mua nhãn hoặc tự gửi thông tin tới hãng. Mọi trạng thái vận chuyển có `source=OPERATOR`; không phải dữ liệu lấy tự động từ carrier. DELIVERED nghĩa nhân viên báo kiện đã đến điểm nhận grading, không phải đã chấm điểm hoặc đã nhận thẻ trả về. Hồ sơ hỗ trợ chậm/thất lạc riêng ở [GRADING_CASES](GRADING_CASES.md), không tự suy ra từ status DELAYED. Luồng outbound chưa có kết quả grading, nhận lại, tính phí vận chuyển, thanh toán hoặc hoàn tiền.

## Điều kiện gom lô

- Mỗi hồ sơ phải ở RECEIPT_CONFIRMED, có bản tiếp nhận mới nhất đã giải quyết hết sai lệch, có thẻ và có sự kiện OWNER_CONFIRMED liên kết đúng biên bản.
- Owner còn hoạt động; nhân viên không tự lập/gửi lô chứa hồ sơ của chính mình ngoài ngoại lệ fuzcake được cấp quyền ở mục GradeSubmit.
- Các hồ sơ cùng package ID, package snapshot revision và currency. Không trộn tổ chức/cấp dịch vụ qua gói khác hoặc tự đổi gói.
- Lấy toàn bộ thẻ của biên bản đã xác nhận, không lấy số lượng khai báo ban đầu. Không tách một hồ sơ qua nhiều lô trong API này.
- Tổng thẻ phải đạt max(minimumCards cấu hình, minimumCards trong snapshot gói), không vượt maxCards; số hồ sơ không vượt maxSubmissions.
- Một hồ sơ chỉ có một phân bổ đang active. Hủy lô nháp giải phóng phân bổ; bản manifest cũ vẫn giữ để đối chiếu.

Danh mục gói là thông tin tham khảo có hiệu lực khi đăng ký, không phải giá được giữ chỗ. Lô giữ snapshot dịch vụ người gửi đã chọn; thay đổi guide về sau không tự đổi manifest, phí hoặc consent. Trước bàn giao, nhân viên phải đối soát với nơi nhận rằng tổ chức/cấp dịch vụ vẫn phù hợp và gửi serviceConfirmed=true. Không dùng thao tác này để tự áp phí/điều khoản mới; điều kiện phát sinh cần được xử lý với người gửi theo quy trình riêng.

## Bật và cấp quyền

Giữ env/dữ liệu, cập nhật source rồi chạy:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

Cổng lô mặc định tắt; để truy cập cần cả GRADING_SUBMISSIONS_ENABLED và cổng lô bật:

```dotenv
POLICY_GRADING_BATCHES_ENABLED=true
```

Chạy up sau khi sửa env. Hồ sơ phải được tiếp nhận và owner xác nhận theo quy trình trước đó. Các lô đã lập không cần cổng receipt/guide tiếp tục bật để đọc hoặc cập nhật shipment; dữ liệu tiếp nhận cũ vẫn được kiểm tra bằng snapshot và audit đã lưu.

Nhân viên vận hành cần account ADMIN đang hoạt động và permission riêng **`grading.manage_grading_batches`**. Quyền review hồ sơ, receive thẻ hoặc quản lý gói không mặc nhiên cấp quyền lập/gửi lô. Cấp qua group hoặc Django shell:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py shell
```

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
operator = User.objects.get(username="grading_dispatcher")
assert operator.is_active and operator.role == "ADMIN"
operator.user_permissions.add(Permission.objects.get(
    content_type__app_label="grading", codename="manage_grading_batches"
))
```

Thay username bằng account đã phê duyệt. Nhân viên cần xem ảnh tiếp nhận riêng thì phải có thêm quyền receive tương ứng; quyền batch không cấp quyền đọc tất cả dữ liệu tài khoản hoặc ảnh kho qua API khác. Session/CSRF theo [ACCOUNTS](ACCOUNTS.md).

## Trạng thái và tác động

| Từ | Tới / thao tác | Tác động hồ sơ thành viên |
|---|---|---|
| Chưa có | DRAFT / create | RECEIPT_CONFIRMED → BATCHED; giữ receipt ID và từng thẻ thực nhận |
| DRAFT | CANCELLED / cancel | BATCHED → RECEIPT_CONFIRMED, active=false; không xóa manifest/history |
| DRAFT | DISPATCHED / dispatch | BATCHED → SENT_TO_GRADER; lưu carrier/tracking/proof/time |
| DISPATCHED | IN_TRANSIT / DELAYED / DELIVERED | Cập nhật do nhân viên báo cáo |
| IN_TRANSIT | IN_TRANSIT / DELAYED / DELIVERED | Cho phép nhiều cập nhật trong hành trình |
| DELAYED | DELAYED / IN_TRANSIT / DELIVERED | Thông báo chậm không tự tạo hồ sơ thất lạc/hoàn tiền |
| DELIVERED | Không mở lại qua API này | SENT_TO_GRADER → AT_GRADER; chưa phải grading hoàn tất |

CANCELLED và DELIVERED kết thúc phần outbound của lô. Không hủy sau bàn giao qua cancel API và không tự thu hồi kiện đã gửi. Không sửa thành phần lô nháp: nếu cần gom lại, hủy rồi tạo code mới. Shipment facts carrier/tracking/destination/proof không được sửa sau DISPATCHED trong API này; nhân viên phải đối soát trước khi ghi nhận.

Các cập nhật hồ sơ tạo SubmissionEvent cùng transaction, liên kết batchId và receiptId. Giao dịch này không tạo activity, order, charge hoặc kết quả grading. Các trạng thái BATCHED/SENT_TO_GRADER/AT_GRADER vẫn tính vào maxOpenSubmissions vì chưa kết thúc vòng đời dịch vụ.

## API và quyền xem

GraphQL dùng `POST /graphql/`:

| Operation | Quyền / kết quả |
|---|---|
| gradingBatchCandidates(packageCode, first, beforeId) | Nhân viên batch; các hồ sơ xác nhận còn đủ điều kiện, loại hồ sơ của chính nhân viên |
| createGradingBatch(code, submissionIds) | Nhân viên batch; tạo manifest cố định và phân bổ active |
| cancelGradingBatch | Nhân viên batch; chỉ lô nháp, cần message giải thích |
| uploadGradingBatchProof | Nhân viên batch; tải ảnh chứng từ bàn giao, mặc định private |
| dispatchGradingBatch | Nhân viên batch; ghi nhận bàn giao thực, bắt buộc proof và xác nhận dịch vụ |
| reportGradingBatchProgress | Nhân viên batch; cập nhật có thời điểm quan sát và publicMessage |
| adminGradingBatches / adminGradingBatch / adminGradingBatchHistory | Nhân viên batch; danh sách, manifest đầy đủ, ghi chú/audit nội bộ |
| myGradingBatches / myGradingBatch / myGradingBatchHistory | Owner; chỉ lô đã/đang có hồ sơ mình, không chọn ownerId |

Candidate gồm id hồ sơ, ownerId, receiptId, cardCount, packageCode, packageRevision, organization, currency. Đây là kết quả đọc, không giữ chỗ; create phải kiểm tra lại dưới row lock. Summary lô gồm id/code/status/revision/organization/serviceName/createdAt/updatedAt.

Owner detail chỉ trả members của owner đó, gồm submissionId, receiptId, cards (mã thực nhận/khai báo, tên, set, số, ngôn ngữ, tình trạng) và active. Không có hồ sơ/owner ID của khách khác, tổng cardCount toàn lô, destination, handoverNote hoặc packageSnapshot admin. Thông tin shipment chung có carrier, trackingNumber, dispatchedAt, lastObservedAt, source và proofUrl nếu chứng từ được phép chia sẻ. Lô đã hủy vẫn đọc được trong lịch sử thành viên.

History owner gồm id/status/observedAt/publicMessage/revision/source/createdAt; admin có thêm actorId và internalNote. publicMessage phải là nội dung phù hợp cho **tất cả owner trong lô**; không ghi dữ liệu riêng khách hàng, địa chỉ liên hệ hay mã chứng từ nội bộ vào đó. Không đưa PII vào batch code.

## Hợp đồng input

`req`: bắt buộc, không null; `def`: server áp dụng mặc định khi bỏ qua; `opt`: bỏ qua/null theo bảng. Không có owner/role/actor ID hoặc policy override từ client. ID là số nguyên dương signed 64-bit.

| Trường | Kiểu / chế độ | Quy tắc |
|---|---|---|
| code | String / req khi create | Global unique, `[a-z0-9][a-z0-9-]{0,63}`; giữ nguyên để retry create, ví dụ `outbound-example-001` |
| submissionIds | List<ID> / req khi create | 1–maxSubmissions, không trùng; thứ tự không có nghĩa |
| id | ID / req khi đọc/write lô | ID GradingBatch, không phải submission hoặc receipt ID |
| expectedRevision | Int / req khi thay đổi lô/upload | Revision lô hiện tại, từ 1; upload không tăng revision |
| clientReference | UUID / req cho cancel/upload/dispatch/progress | UUID riêng cho một thao tác; giữ nguyên khi retry |
| message | String / req cho cancel | Không rỗng, tối đa textMaxLength; hiển thị trong history owner |
| carrier / trackingNumber | String / req cho dispatch | 1–100 ký tự, không mặc định; không nhận URL để backend fetch |
| destination | String / req cho dispatch | 1–textMaxLength, nơi nhận grading thực; chỉ admin xem |
| handoverNote | String / req cho dispatch | 1–textMaxLength, ghi chú đối soát nội bộ |
| publicMessage | String / req cho dispatch/progress | 1–textMaxLength, nội dung công khai cho thành viên lô |
| proofId | ID / req cho dispatch | BatchProof cùng lô, đã upload sau thời điểm bàn giao được khai |
| dispatchedAt | DateTime / req cho dispatch | Có timezone, từ lúc tạo lô tới hiện tại, trong lookbackDays |
| serviceConfirmed | Boolean / req cho dispatch | Phải true sau khi nhân viên đối soát dịch vụ/nơi nhận, không phải xác thực tự động với grader |
| status | String / req cho progress | IN_TRANSIT, DELAYED hoặc DELIVERED theo state machine |
| observedAt | DateTime / req cho progress | Có timezone, không tương lai, không trước báo cáo shipment gần nhất và trong lookbackDays |
| internalNote | String / def cho progress | `""`, tối đa textMaxLength, null bị từ chối |
| imageBase64 | String / req cho upload | Raw base64 JPEG/PNG một frame, không data URL/PDF/URL tải ngoài |
| ownerVisible | Boolean / def cho upload | false; chỉ true sau khi nhân viên kiểm tra và che dữ liệu không được chia sẻ |
| first | Int / def cho danh sách/history | Bỏ qua/null dùng pageSize; gửi trong 1–pageSize |
| beforeId | ID / opt cho phân trang | Bỏ qua/null là trang đầu; dùng endId làm cursor trang sau |
| status | String / opt lọc danh sách lô | Bỏ qua/null không lọc; enum trạng thái lô hợp lệ |
| packageCode | String / opt lọc candidates | Bỏ qua/null không lọc; code hợp lệ, so khớp chính xác |

Trang theo ID giảm dần, có items/hasNextPage/endId; không phải snapshot cố định nhiều trang. Văn bản normalize NFC, trim, CRLF/CR thành LF, chặn control ngoài newline/tab và surrogate; đếm ký tự Python trước/sau normalize. Client render plain text/escape HTML. Carrier/tracking là định danh văn bản do nhân viên nhập; API không tạo link tự động tới địa chỉ tùy ý.

## Chứng từ bàn giao và quyền đọc

BatchProof là ảnh JPEG chuẩn hóa từ JPEG/PNG một frame. Backend giải mã, giới hạn pixel/byte, áp orientation, resize và bỏ metadata bằng cùng image normalizer với intake, nhưng dùng giới hạn của batch. Không lưu bản gốc/PDF. Đây không phải chữ ký số/chứng minh carrier đã xác nhận; nhân viên phải ghi nhận đúng thực tế.

Upload trong DRAFT, cùng lô và đúng revision. Có thể tải nhiều ảnh trước khi chọn proofId cho dispatch. Proof được chọn không thể đổi sau dispatch qua API này. **ownerVisible mặc định false**; normalization chỉ xóa metadata, không tự che tên/địa chỉ/dữ liệu nhìn thấy trong ảnh. Nếu muốn owner xem, nhân viên phải chuẩn bị chứng từ đã kiểm tra/che dữ liệu khách khác, chọn ownerVisible=true và dùng ảnh đó làm proof. Không bật true cho manifest chứa nhiều người hoặc ghi chú nội bộ. Không có thao tác chỉnh ảnh/đổi visibility sau dispatch trong API này.

`GET/HEAD /api/grading/batch-proofs/<proof_id>/` kiểm tra session đang hoạt động và cổng submissions/batches ở mỗi lần đọc. Nhân viên batch đọc được ảnh nháp/private. Owner chỉ đọc được ảnh ownerVisible=true **đã được chọn cho lô có hồ sơ của mình**; chỉ biết ID hoặc URL không cấp quyền. Draft chưa bàn giao, ảnh không được chọn, khách khác, account inactive, oversized ID cùng trả 404; method khác 405. Response private/no-store/nosniff, không trả 304 bỏ qua access. Không thể thu hồi bản sao đã tải.

## Ví dụ workflow

Nhân viên batch đăng nhập bằng quyền riêng, tìm nhóm cùng code/revision/currency và kiểm tra cardCount:

```graphql
query {
  gradingBatchCandidates(packageCode: "example-standard", first: 10) {
    items { id ownerId receiptId cardCount packageCode packageRevision currency }
    hasNextPage endId
  }
}
```

Tạo lô với các ID thực của hồ sơ; code là retry identity, không tự đổi khi mất response:

```graphql
mutation {
  createGradingBatch(code: "outbound-example-001", submissionIds: ["12", "15"]) {
    ok changed
    batch { id status revision cardCount members { submissionId receiptId cards } }
    errors { code field message }
  }
}
```

Sau khi chuẩn bị manifest/đối soát và bàn giao kiện thực tế, chụp chứng từ bàn giao. Upload bằng biến raw base64; mặc định private, không truyền dữ liệu cá nhân trong ví dụ:

```graphql
mutation Proof($id: ID!, $ref: UUID!, $data: String!) {
  uploadGradingBatchProof(id: $id, clientReference: $ref, expectedRevision: 1, imageBase64: $data) {
    ok changed proof { id url ownerVisible } errors { code field }
  }
}
```

Ghi nhận handover với ID lô/proof và thời điểm thực tế. dispatchedAt phải không trước lúc tạo lô, không sau thời điểm upload proof. Các giá trị dưới đây chỉ minh họa; phải thay bằng carrier/tracking/địa chỉ có thật:

```graphql
mutation Dispatch($at: DateTime!, $ref: UUID!) {
  dispatchGradingBatch(
    id: "3", clientReference: $ref, expectedRevision: 1,
    carrier: "Example Carrier", trackingNumber: "TRACK-EXAMPLE",
    destination: "Actual grading receiving location verified by the operator",
    handoverNote: "Manifest and carrier handover document checked.",
    publicMessage: "The parcel was handed over to the carrier.",
    proofId: "8", dispatchedAt: $at, serviceConfirmed: true
  ) {
    ok changed batch { id status revision carrier trackingNumber }
    errors { code field message }
  }
}
```

Owner đăng nhập bằng account của mình, đọc phần manifest riêng và shipment chung:

```graphql
query {
  myGradingBatches(first: 10) {
    items { id code status revision organization serviceName }
    hasNextPage endId
  }
  myGradingBatch(id: "3") {
    status carrier trackingNumber dispatchedAt lastObservedAt source proofUrl
    members { submissionId receiptId cards active }
  }
  myGradingBatchHistory(id: "3", first: 10) {
    items { status observedAt publicMessage source revision }
    hasNextPage endId
  }
}
```

Nhân viên nhận thông tin vận chuyển từ quy trình vận hành rồi báo lại, không có carrier polling ngầm:

```graphql
mutation Progress($at: DateTime!, $ref: UUID!) {
  reportGradingBatchProgress(
    id: "3", clientReference: $ref, expectedRevision: 2,
    status: "IN_TRANSIT", observedAt: $at,
    publicMessage: "The operator confirmed an in-transit carrier update.",
    internalNote: "Internal verification reference, visible to staff only."
  ) {
    ok changed batch { status revision lastObservedAt source }
    errors { code field message }
  }
}
```

Dùng DELAYED khi có báo cáo chậm; DELIVERED khi nhân viên đã kiểm tra thông tin kiện đến điểm nhận. DELIVERED cập nhật AT_GRADER cho hồ sơ, không tạo điểm/chứng chỉ hay cho phép tự động bán thẻ. Nếu còn DRAFT và cần gom lại:

```graphql
mutation Cancel($ref: UUID!) {
  cancelGradingBatch(id: "3", clientReference: $ref, expectedRevision: 1, message: "Regrouping before carrier handover.") {
    ok changed batch { status revision } errors { code field }
  }
}
```

Cancel ví dụ chỉ hợp lệ trước khi dispatch, không phải yêu cầu thu hồi bưu kiện.

## Cấu hình và lưu trữ

Manifest duy nhất `backend/config/modules/grading_batches.toml`, giá trị `.env`; publicConfig.gradingBatches trả giới hạn client cần biết.

| POLICY_GRADING_BATCHES_* | Mặc định | Giới hạn |
|---|---:|---|
| ENABLED | false | true/false; cần submissions bật để truy cập |
| MINIMUM_CARDS | 1 | 1–maxCards, vẫn áp thêm minimumCards snapshot gói |
| MAX_CARDS | 200 | 1–1000 |
| MAX_SUBMISSIONS | 20 | 1–100 |
| PAGE_SIZE | 20 | 1–100 |
| TEXT_MAX_LENGTH | 2000 | 1–3000 |
| LOOKBACK_DAYS | 30 | 1–365 |
| MAX_PROOFS | 10 | 1–25 |
| PROOF_TOTAL_MAX_BYTES | 8388608 | 1–16777216, tổng JPEG chuẩn hóa của lô |
| IMAGE_INPUT_MAX_BYTES | 1048576 | 1–1048576 trước base64; vẫn áp HTTP body limit/proxy |
| IMAGE_MAX_PIXELS | 16000000 | 1–16000000 |
| IMAGE_MAX_SIDE | 1200 | 64–1600 |
| IMAGE_MAX_BYTES | 262144 | 1–524288 và không vượt tổng byte lô |

Không chỉnh giá trị cấu hình qua input. Tất cả batch/member/event/proof/blob nằm trong database nghiệp vụ fuzzy-pancake, không SQLite activity hoặc Saleor. Metadata và blob riêng bảng, commit chung; ordinary query không tải bytes. Giữ manifest cũ, phân bổ inactive, event và cả ảnh nháp trong backup, không có API delete hay tác vụ retention tự động. FK audit bảo vệ liên kết lịch sử; chính sách lưu/xóa phải tính cả bản backup. Không đưa credential vào proof, public message hoặc dữ liệu ví dụ.

## Retry và concurrency

Create có global code unique; cùng code + cùng tập submissionIds trả lô hiện tại changed=false, kể cả sau cancel/dispatch. Khác tập ID trả CONFLICT. Không dùng code mới tự động khi chưa rõ create cũ đã commit chưa. Concurrent create cùng hồ sơ có thể báo GRADING_BATCH_INELIGIBLE/CONFLICT; đọc lại hoặc retry đúng code để đối chiếu kết quả, không tạo phân bổ thứ hai.

Các thao tác khác dùng UUID riêng theo lô và digest payload/operation. Replay giống trả trạng thái hiện tại changed=false, không phục hồi lô đã hủy hoặc lặp sự kiện. Payload khác cùng UUID trả CONFLICT. Upload retry giữ cả bytes đã normalize và ownerVisible; quota không tiêu thêm. Các cổng/quyền/giới hạn input hiện tại vẫn áp dụng khi retry, gồm lookback của timestamps. Idempotency không còn bảo đảm sau khi dữ liệu bị xóa theo quy trình vận hành.

expectedRevision là revision lô, không phải hồ sơ. Sau mất response phải đọc lại trạng thái/history; không tự tăng revision để ghi đè sự kiện khác. Write khóa actor, lô rồi các hồ sơ theo ID; tạo lô mới khóa hồ sơ theo ID trước khi tạo batch. Constraint phân bổ active ngăn hai lô cùng giữ một hồ sơ. Manifest, trạng thái hồ sơ, batch event và SubmissionEvent commit chung; lỗi audit rollback toàn bộ. Không có transaction phân tán với hãng vận chuyển; API ghi nhận sau bàn giao, không thực hiện bàn giao thay nhân viên. SQLite tests không chứng minh row locking PostgreSQL hay exactly-once qua mạng.

## Lỗi

| Code | Ý nghĩa / xử lý |
|---|---|
| AUTH_REQUIRED / AUTH_FORBIDDEN | Account hoạt động, ADMIN + permission riêng; không tự xử lý lô chứa hồ sơ mình |
| FEATURE_DISABLED | Bật đúng cổng submissions/batches |
| NOT_FOUND | ID không tồn tại/ngoài membership hoặc proof không thuộc lô |
| VALIDATION_INVALID | Sửa ID, số lượng, timestamp, text hoặc serviceConfirmed |
| CONFLICT | Code/UUID khác payload, unique allocation/code race hoặc revision cũ |
| GRADING_BATCH_INELIGIBLE | Hồ sơ chưa xác nhận, đã phân bổ, owner inactive, khác dịch vụ/revision/currency hoặc sai ngưỡng |
| GRADING_BATCH_STATE | Không thể hủy/upload sau dispatch hoặc chuyển trạng thái ngoài state machine |
| GRADING_BATCH_LIMIT | Vượt số ảnh/byte chứng từ |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa hợp đồng GraphQL |
| INTERNAL_ERROR | Đối chiếu kết quả bằng code/UUID/history trước khi retry |

Mutation có ok/changed/batch hoặc proof/errors; query lỗi dùng top-level errors và extensions.code. HTTP 200 không đủ xác nhận thành công. Lỗi mạng có thể xảy ra sau commit mà không có JSON trả về; giữ nguyên code/UUID/payload để đối chiếu. Xem [ERRORS](../ERRORS.md).

## Result reports after outbound delivery

[GRADING_RESULTS](GRADING_RESULTS.md) cung cấp bước admin ghi nhận kết quả/thẻ thực nhận theo từng member qua nguồn OPERATOR_MANUAL và luồng demo OPERATOR_DEMO riêng. Batch DELIVERED không tự sinh kết quả; member allocation và shared outbound proof không bị đổi/chia sẻ khi ghi report. Owner xác nhận/ý định xử lý chỉ tác động submission của mình.

## Hành trình từ grader trở về

[GRADING_RETURN_BATCHES](GRADING_RETURN_BATCHES.md) ghi actual whole-manifest return dispatch, progress và parcel receipt, có permission/evidence riêng. Ledger outbound cũ không bị đổi hoặc tự nhận kết quả grading; owner chỉ xem own manifest slice.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

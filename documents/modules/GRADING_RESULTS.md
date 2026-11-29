[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Kết quả grading do admin tiếp nhận và chủ hồ sơ xác nhận

`apps.grading.results` nối [GRADING_BATCHES](GRADING_BATCHES.md) với nghiệp vụ admin ghi nhận kết quả/thẻ nhận về và chủ hồ sơ xác nhận hoặc tranh chấp. Luồng **chính thức do admin thực hiện** trả source=OPERATOR_MANUAL, isDemo=false. Admin phải trực tiếp kiểm tra báo cáo và nội dung thẻ thực nhận, xác nhận recordsChecked=true, đồng thời cung cấp mã bằng chứng riêng tư. Đây là biên bản vận hành của nền tảng, không phải kết quả giả lập.

Luồng cũ vẫn trả OPERATOR_DEMO/isDemo=true. Dữ liệu demo không tự đổi thành dữ liệu thật. Hai luồng dùng API ghi/quyết định riêng và không trộn version trên cùng submission. Cả hai đều giữ certificateVerified=false ở report và từng thẻ: ghi nhận kết quả do admin kiểm tra không đồng nghĩa hệ thống đã xác thực chứng nhận trực tiếp với tổ chức grading. Không gọi API bên thứ ba, tự tạo vận đơn, thu phí, đăng sản phẩm hoặc hợp đồng lưu kho.

## Quyền và điều kiện

Bật POLICY_GRADING_RESULTS_ENABLED qua env; ghi chính thức cần thêm POLICY_GRADING_RESULTS_MANUAL_ENABLED=true và migration grading 0008. Luồng chính thức không phụ thuộc local/DEBUG, có thể vận hành trong production khi các cổng và quyền cho phép. Admin phải active, role ADMIN và có permission riêng `grading.record_grading_results`; ghi chính thức cần thêm `grading.record_manual_grading_results`. Quyền guide, receipt, batch hoặc review submission không thay thế các quyền này; migration không tự cấp quyền cho tài khoản đang có. Không tự cấp quyền; ghi/xem staff result của hồ sơ chính mình chỉ có ngoại lệ fuzcake có grant tường minh ở mục GradeSubmit. Customer active chỉ đọc/quyết định trên submission của mình, không truyền owner ID.

Cổng results độc lập với guide/submissions/receipts/batches/cases; dữ liệu lịch sử vẫn đọc được khi các cổng kia tắt. Muốn tạo dữ liệu đầu vào, dùng luồng đăng ký → physical receipt → owner confirm → outbound batch hiện có. Result chỉ được ghi cho active BatchMember có batch DELIVERED và submission AT_GRADER/RESULT_REVIEW/RESULT_DISPUTED. Batch DELIVERED vẫn chỉ là parcel đến grader; **không tự tạo result**. Admin chủ động ghi nhận thông tin trả về ở bước này.

Manifest đóng băng trong BatchMember là nguồn định danh: phải báo đúng, đủ một entry cho từng physical-card reference của submission đó. Không nhận tên thẻ, owner, organization hoặc batch ID do client tùy chọn; tên/organization lấy từ manifest/package snapshot. Không trả shared manifest, owner của member khác, địa chỉ outbound hoặc bằng chứng dùng chung trong result projection.

## API

| Operation | Input | Kết quả |
| --- | --- | --- |
| `myGradingResults` | `submissionId: ID!`, req | Các version riêng của owner, mới nhất trước; chưa có trả [] |
| `adminGradingResults` | `submissionId: ID!`, req | Version history cùng internalNote/recordedById, cần permission riêng |
| `adminRecordGradingResult` | Bảng ghi report chính thức | `ok`, `changed`, `result`, `errors` |
| `decideMyGradingResult` | Bảng quyết định chính thức | `ok`, `changed`, `decision`, `errors` |

ID local dương trong signed-64-bit; không nhận native ID. Query ID thiếu/null sai GraphQL, ID rỗng/sai/không thuộc quyền bị từ chối. List không pagination ngầm: số version bị giới hạn tối đa max_versions. Mọi mutation dùng session/CSRF hiện có.

| Input ghi report chính thức | Kiểu / req-opt-def | Null, mặc định và giới hạn |
| --- | --- | --- |
| submissionId | ID! / req | Hồ sơ đủ điều kiện; không null |
| clientReference | UUID! / req | Giữ khi retry cùng actor và payload; không null |
| expectedRevision | Int! / req | Đúng revision submission hiện tại, số nguyên dương |
| input | GradingResultInput! / req | Theo bảng dưới, không null |
| recordsChecked | Boolean! / req | Phải true: admin đã kiểm báo cáo và các thẻ thực nhận, kể cả ghi nhận thiếu thẻ |
| evidenceReference | UUID! / req | Mã hồ sơ/bằng chứng riêng của lần tiếp nhận; không null/default, không URL hoặc đường dẫn |
| internalNote | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length, chỉ staff có quyền results đọc |

| GradingResultInput | Kiểu / req-opt-def | Null, mặc định và giới hạn |
| --- | --- | --- |
| receivedAt | DateTime! / req | Có timezone; không tương lai, không trước batch.lastObservedAt hoặc report trước, trong lookback_days khi ghi mới |
| cards | [ResultCardInput!]! / req | Đủ toàn manifest của submission, 1..max_cards, không null/duplicate/foreign reference |
| carrier | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length, chuỗi do admin ghi nhận, không tự xác minh carrier |
| trackingNumber | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length; không fetch/link URL ngoài |
| publicMessage | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length, owner đọc được |

| ResultCardInput | Kiểu / req-opt-def | Ràng buộc |
| --- | --- | --- |
| reference | String! / req | 1..64, đúng physical reference trong member.cards; không phải declared reference |
| outcome | String! / req | GRADED, UNGRADED hoặc NOT_RETURNED |
| identityMatches | Boolean! / req | So sánh định danh do admin kiểm tra và ghi nhận |
| grade | String / opt-def | Bỏ qua `""`; null sai; 0..grade_max_length; GRADED bắt buộc có nội dung |
| certificateNumber | String / opt-def | Bỏ qua `""`; null sai; 0..certificate_max_length; GRADED cần có, không trùng không phân biệt hoa thường trong cùng report |
| reason | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length; UNGRADED/NOT_RETURNED cần có |
| notes | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length; owner đọc được |

UNGRADED/NOT_RETURNED phải để grade/certificateNumber rỗng; không sinh điểm giả cho thẻ chưa được chấm. Grade là mô tả plain text, không so sánh thang điểm giữa các tổ chức hoặc khẳng định hợp lệ. NOT_RETURNED trả received=false; GRADED/UNGRADED trả received=true theo biên bản admin nhập (hoặc ngữ cảnh demo nếu source=OPERATOR_DEMO). IDENTITY_MISMATCH khi identityMatches=false, CARD_NOT_RETURNED khi thiếu thẻ; issue gắn đúng reference, chặn canConfirm. Dù không có issue, certificateVerified luôn false; dữ liệu không được gọi là chứng nhận chính thức.

Text trim/NFC, không null, cấm control/surrogate ngoại trừ newline/tab theo chuẩn intake; không nhận field lạ. publicMessage/notes/reason hiển thị owner, không nhập ghi chú nội bộ hoặc dữ liệu của khách khác vào đây. Chưa có upload ảnh nhận về trong module này; ảnh intake cũ không được giả làm ảnh thẻ đã grading.

## Xác nhận, tranh chấp và lựa chọn

| Input quyết định | Kiểu / req-opt-def | Null, mặc định và giới hạn |
| --- | --- | --- |
| submissionId | ID! / req | Của caller |
| resultId | ID! / req | Phải là report mới nhất |
| clientReference | UUID! / req | Mới cho thao tác, giữ nguyên khi retry |
| expectedRevision | Int! / req | Đúng submissionRevision đang xem |
| decision | String! / req | CONFIRM hoặc DISPUTE |
| resultReviewed | Boolean! / req | Phải true: owner đã xem kết quả trước khi CONFIRM hoặc DISPUTE |
| requestedAction | String / opt-def | Bỏ qua `""`; null sai; CONFIRM cần RETURN_DOMESTIC/LIST_FOR_SALE/HOLD; DISPUTE phải rỗng |
| message | String / opt-def | Bỏ qua `""`; null sai; 0..text_max_length; DISPUTE cần nội dung |

Report mới đưa submission về RESULT_REVIEW. Owner có thể DISPUTE để chuyển RESULT_DISPUTED; muốn xác nhận phải có report version mới do admin ghi. Report đã dispute không được sửa quyết định thành CONFIRM tại chỗ. Owner CONFIRM chỉ khi không còn unresolved issue và chuyển RESULT_CONFIRMED. Sau xác nhận, module từ chối report mới; không âm thầm sửa kết quả mà owner đã chấp nhận.

RETURN_DOMESTIC là ý định yêu cầu trả trong nước, LIST_FOR_SALE là ý định đăng bán, HOLD là ý định giữ thẻ. Decision trả actionExecuted=false. [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md) cung cấp requestMyGradingReturn và hành trình chính thức từ report OPERATOR_MANUAL đã xác nhận RETURN_DOMESTIC. API demo của [GRADING_RETURNS](GRADING_RETURNS.md) chỉ nhận OPERATOR_DEMO; hai nguồn không trộn nhau. Decision này vẫn chỉ ghi ý định; owner phải tạo yêu cầu trả tường minh và admin ghi từng bước thực hiện, không tự booking carrier. Đăng bán dùng request/draft review ở [GRADING_LISTINGS](GRADING_LISTINGS.md), còn lưu kho dùng offer/consent/receive ở [WAREHOUSE](WAREHOUSE.md); quyết định kết quả này không tự thực hiện các bước đó. Không coi owner chọn HOLD là đã phát sinh phí kho hoặc LIST_FOR_SALE là sản phẩm đã được đăng.

## Ví dụ

Đầu tiên đọc `adminGradingSubmission(id:...)` để lấy revision, và manifest đúng member của batch đã DELIVERED. Ví dụ dùng ID minh họa; thay bằng ID của hồ sơ thực tế, thời điểm và mã bằng chứng hợp lệ. Không dùng API chính thức để thử dữ liệu giả trên hồ sơ thật.

```graphql
mutation RecordResult($received: DateTime!) {
  adminRecordGradingResult(
    submissionId: "12"
    clientReference: "bb389b19-3975-413d-934f-3e4788bc8659"
    expectedRevision: 7
    recordsChecked: true
    evidenceReference: "685169db-5154-455a-8f28-c6c18f898acb"
    input: {
      receivedAt: $received
      carrier: "Return Carrier"
      trackingNumber: "RETURN-1"
      cards: [{
        reference: "actual-1"
        outcome: "GRADED"
        identityMatches: true
        grade: "9"
        certificateNumber: "CERT-1"
      }]
    }
  ) {
    ok changed
    result { id version submissionRevision source isDemo canConfirm cards { reference name grade certificateNumber certificateVerified } }
    errors { code field message }
  }
}
```

```graphql
query {
  myGradingResults(submissionId: "12") {
    id version submissionRevision submissionStatus isLatest isDemo
    canConfirm unresolvedIssues { reference code }
    cards { reference outcome grade certificateNumber received certificateVerified }
    ownerDecision { decision requestedAction actionExecuted }
  }
}
```

```graphql
mutation {
  decideMyGradingResult(
    submissionId: "12"
    resultId: "4"
    clientReference: "21a97fad-30a4-4a50-ad80-6c8adafa4bd2"
    expectedRevision: 8
    decision: "CONFIRM"
    requestedAction: "HOLD"
    resultReviewed: true
  ) {
    ok changed decision { decision requestedAction actionExecuted isDemo }
    errors { code field message }
  }
}
```

## Lưu trữ và retry

GradingResult lưu immutable payload, member, actor, version, digest và submission revision lúc ghi. GradingResultDecision lưu một quyết định cho mỗi report, nonce theo owner và revision lúc quyết định. SubmissionEvent gắn resultId và cùng transaction với report/decision/status; failure rollback toàn bộ. Active outbound allocation vẫn giữ nguyên để không gửi lại hồ sơ đã nhận kết quả.

Report projection có recordedSubmissionRevision bất biến, submissionRevision/submissionStatus hiện tại, isLatest, source/isDemo/certificateVerified, organization/receivedAt/carrier/trackingNumber/publicMessage/cards/issues/createdAt, canConfirm và ownerDecision nullable. Các field/list khác không null; grade/certificate/reason/notes có thể chuỗi rỗng. Report có thêm recordsChecked; staff type có internalNote/recordedById/evidenceReference (UUID nullable với legacy demo), owner không được chọn evidenceReference qua GraphQL; owner type không khai báo các field đó. Decision trả requestedAction=null khi DISPUTE, các trường còn lại không null.

Record retry cùng actor/submission/UUID/normalized payload trả report cũ, changed=false; projection cho biết nếu đã bị supersede, không khôi phục version cũ. Current validation/gate vẫn áp dụng; lookback chỉ chặn report mới. Decision retry cùng owner/UUID/payload trả quyết định cũ, ngay cả khi đã có version mới; không tác động version mới. Thay payload/actor/order binding của UUID bị CONFLICT. expectedRevision là stale guard của lần ghi mới, không phải cách tạo lại bản ghi khi retry.

Khóa record theo actor → batch → submission, tương thích outbound writers; decision khóa actor → submission. Không lock joined owner table. Unique constraints bảo vệ nonce/version/decision, không hứa exactly-once xuyên hệ thống. SQLite tests không chứng minh row-lock concurrency PostgreSQL. Support cases vẫn độc lập và không tự đóng khi ghi/xác nhận result; các trạng thái result được bổ sung cho listing/filter và case eligibility. Submission detail/summary và từng lifecycle event lấy resultIsDemo từ mode đã lưu, không suy từ status RESULT_*. Danh sách submission dùng Exists annotation cho nguồn demo, không truy vấn riêng từng dòng. Mode cố định theo submission; một version demo không được ghi đè bằng report thật hoặc ngược lại.

## Cấu hình và lỗi

`.env.template` → `backend/config/modules/grading_results.toml` → policy; không nhận override giới hạn từ client. Dùng `devctl init` merge biến mới, giữ env/secrets/data, `devctl up` áp dụng migration. Migration 0008 thêm mode/evidenceReference/recordsChecked và permission riêng; mọi report cũ nhận mode=DEMO, evidence=null, recordsChecked=false, giữ nguyên payload/digest/decision. Constraint yêu cầu MANUAL có evidence và recordsChecked=true, DEMO không có bằng chứng thật. Không tự tạo hoặc nâng cấp kết quả cũ.

| Biến POLICY_GRADING_RESULTS_* | Mặc định template | Giới hạn |
| --- | --- | --- |
| ENABLED | false | boolean, cổng chung đọc/ghi/quyết định results |
| MANUAL_ENABLED | false | boolean, chỉ mở ghi report chính thức mới; tắt vẫn cho đọc và owner quyết định report đã ghi |
| MAX_CARDS | 100 | 1..1000 / report |
| MAX_VERSIONS | 10 | 1..20 / submission |
| TEXT_MAX_LENGTH | 1000 | 1..2000 |
| GRADE_MAX_LENGTH | 40 | 1..40 |
| CERTIFICATE_MAX_LENGTH | 100 | 1..100 |
| LOOKBACK_DAYS | 365 | 1..3650 / report mới |

Biến phải có trong env và không rỗng/null. publicConfig.gradingResults xuất enabled/maxCards/maxVersions, manualRecordingEnabled (cả hai cổng cho phép) và supportedSources=[OPERATOR_DEMO,OPERATOR_MANUAL]. isDemo ở publicConfig là cờ tương thích API demo cũ, không mô tả toàn bộ báo cáo; client phải đọc isDemo/source của từng report. Hạ max_cards có thể khiến manifest lớn hơn không thể ghi report; đặt phù hợp với intake/batch quota. Version quota gồm mọi bản cũ, không xóa audit để vượt quota.

GRADING_RESULT_STATE: trạng thái/member không phù hợp hoặc đã quyết định. GRADING_RESULT_LIMIT: hết version quota. GRADING_RESULT_UNRESOLVED: còn thẻ thiếu/sai định danh. GRADING_RESULT_ACK_REQUIRED: cần chấp nhận demo. GRADING_MANUAL_RESULT_ACK_REQUIRED: thiếu recordsChecked/resultReviewed=true. GRADING_RESULT_MODE: dùng sai API nguồn hoặc muốn trộn demo/manual trên cùng submission. VALIDATION_INVALID cho payload/grade/certificate/time; CONFLICT cho stale revision, report cũ hoặc UUID thay payload; các lỗi auth/gate/not-found theo registry chung. Không trả warning thành công giả cho tác nghiệp downstream chưa chạy.

## Tương thích với API demo

`adminRecordDemoGradingResult` giữ input ghi report cũ, dùng demoAccepted:Boolean! thay recordsChecked/evidenceReference. `decideMyDemoGradingResult` giữ demoAccepted:Boolean! thay resultReviewed. Demo không nhận evidenceReference hoặc quyền chọn mode/source từ client. Các input còn lại và giới hạn giống bảng trên; mọi demoAccepted phải true. Nên dùng hai API demo này cho thử nghiệm và hai API chính thức cho dữ liệu vận hành thực.

Owner/staff history queries trả đúng nguồn của report; không chuyển lịch sử cũ sang chính thức khi bật cờ mới. Retry UUID/payload cũ vẫn hợp lệ trong đúng API nguồn. Đổi evidenceReference của nonce đã dùng trả CONFLICT. Bằng chứng là opaque UUID do operator quản lý, không tự tải/xác minh tài liệu, không cấp quyền truy cập URL/blob và không đưa vào owner projection. Không nhập tài liệu của hồ sơ khác vào publicMessage/notes.

## Lựa chọn lưu kho

Sau khi owner xác nhận kết quả MANUAL và chọn HOLD, [WAREHOUSE](WAREHOUSE.md) cung cấp offer/đồng ý lưu kho, admin tiếp nhận thực tế, phí kỳ đã thỏa thuận, xin gia hạn và bàn giao/rút thẻ. Result decision vẫn actionExecuted=false vì lựa chọn HOLD không tự tạo custody hoặc thu phí; cần request và RECEIVE riêng.

## Lựa chọn đăng bán

Sau CONFIRM kết quả MANUAL với LIST_FOR_SALE, owner đã có quyền seller/Store dùng [GRADING_LISTINGS](GRADING_LISTINGS.md) để yêu cầu từng thẻ với giá/currency tường minh. Admin đủ quyền grading và catalog duyệt tạo local draft; sync/stock/publication cần bước catalog riêng. Result decision vẫn chỉ là intent và không tự tạo sản phẩm hoặc đổi custody.

## Phản ánh nghi vấn chứng chỉ

Owner có thể dùng [CONTEXT_REPORTS](CONTEXT_REPORTS.md) để chia sẻ đúng một chứng chỉ của MANUAL result cho reviewer được cấp quyền, kể cả report còn chờ xác nhận hoặc đã được thay version. Cần consent và có fixed deadline; không tự DISPUTE/đổi grade, xác minh chứng nhận hoặc cáo buộc operator là issuer.

## Ràng buộc khi có international return ledger

[GRADING_RETURN_BATCHES](GRADING_RETURN_BATCHES.md) là luồng parcel độc lập. Khi outbound đã gắn actual return parcel, report mới phải MANUAL, parcel đã RECEIVED và receivedAt không trước parcel receipt; DEMO bị chặn. Receipt không tự tạo report hoặc xác nhận đủ thẻ, và nguồn cũ không có ledger vẫn giữ luồng nhập kết quả cũ.

## GradeSubmit và phạm vi fuzcake

[GradeSubmit](GRADESUBMIT.md) nối các workflow nguồn bằng 22 mốc có scope/per-card audit, preview và correction append-only. Ngoại lệ self-processing chỉ dành cho active Admin có `grading.operate_fuzcake_grading`, profile fuzcake bật delegation và cả actor/owner có Persona; quyền nghiệp vụ nguồn vẫn bắt buộc. API Admin owner-action riêng giữ owner thật, actor thật và xác nhận/điều khoản/revision canonical; owner endpoints không nhận selector hoặc thay request.user. Bootstrap và namespace ngoài fuzcake giữ cấm tự xử lý.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

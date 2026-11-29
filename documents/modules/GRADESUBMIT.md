[Điều hướng tài liệu](../../NAVIGATION.md)

# GradeSubmit: hành trình grading do Admin vận hành

GradeSubmit nối hồ sơ, thẻ, lô và kiện bằng các quan sát vận hành có nguồn. Backend giữ 22 số bước,
trong đó bước 16 có hai nhánh thay thế 16A/16B, cùng nhánh lưu kho và hủy. Mỗi thẻ khai báo có trạng thái
riêng; hồ sơ có trạng thái tổng hợp NOT_STARTED, ACTIVE, COMPLETED hoặc CANCELLED. Không tính phần trăm
từ số bước. `Submission.status` tiếp tục mô tả nghiệp vụ nguồn, không được thay bằng trạng thái timeline.

Đây là sổ OPERATOR_MANUAL, `providerVerified=false`. Operator phải thực hiện nghiệp vụ nguồn trước khi
ghi mốc tương ứng. Ghi timeline không tạo biên bản kho, xác nhận owner, result, kiện, listing, native stock,
payment hoặc activity. Giao diện GradeSubmit mới cần sử dụng các API dưới đây; timeline không tự thêm
các nút vào frontend có sẵn. fuzcake là profile dựng sẵn, tên hiển thị của triển khai lấy từ PLATFORM_NAME.

## Nguồn và phạm vi từng mốc

`SUBMISSION` áp dụng toàn bộ thẻ khai báo của một hồ sơ; `CARD` chọn đúng một reference khai báo của
hồ sơ ấy. Mapping sang physical reference lấy từ biên bản nhận mới nhất, không nhận mapping từ client.
`OUTBOUND_BATCH` áp dụng toàn bộ active manifest. `INTERNATIONAL_RETURN` giữ nguyên manifest kiện,
nhưng chỉ cập nhật timeline của hồ sơ có latest MANUAL result được xác nhận với RETURN_DOMESTIC.
Hồ sơ HOLD hoặc LIST_FOR_SALE trong cùng kiện vẫn giữ lựa chọn riêng. `OWNER_RETURN` chỉ nhận kiện MANUAL.

| Số | Code | Scope | Căn cứ bắt buộc |
|---|---|---|---|
| 1 | REQUEST_RECEIVED | SUBMISSION | Submission tồn tại |
| 2 | CARDS_RECEIVED | SUBMISSION | IntakeReceipt thực tế |
| 3 | CHECKING_CARD_INFORMATION | CARD | Latest receipt ánh xạ đúng thẻ vật lý |
| 4 | WAITING_FOR_BATCH | SUBMISSION | Latest receipt hết sai lệch, đã được owner xác nhận |
| 5 | ADDED_TO_BATCH | SUBMISSION | Active BatchMember của toàn bộ hồ sơ |
| 6 | PREPARING_DEPARTURE | OUTBOUND_BATCH | Lô đã tạo; thời điểm chuẩn bị không sau dispatch |
| 7 | ARRIVED_DESTINATION_COUNTRY | OUTBOUND_BATCH | Lô đã dispatch |
| 8 | MOVING_DESTINATION_WAREHOUSE | OUTBOUND_BATCH | Lô đã dispatch |
| 9 | DESTINATION_WAREHOUSE_RECEIVING | OUTBOUND_BATCH | Lô đã dispatch; không tự xác thực thẻ |
| 10 | VERIFYING_CARD_INFORMATION | CARD | Active batch và kiểm riêng từng thẻ |
| 11 | PREPARING_DELIVERY_TO_GRADER | OUTBOUND_BATCH | Mọi thẻ đã qua bước 10 |
| 12 | HANDING_OVER_TO_GRADER | OUTBOUND_BATCH | Active batch, sau bước 11 |
| 13 | GRADING_IN_PROGRESS | OUTBOUND_BATCH | Outbound batch DELIVERED |
| 14 | RECEIVING_GRADED_CARDS | OUTBOUND_BATCH | Outbound DELIVERED và quan sát thực tế của operator |
| 15 | RESULTS_READY | SUBMISSION | Latest MANUAL GradingResult; owner review vẫn là thao tác riêng |
| 16A | LISTING_HANDOFF | CARD | Latest confirmed LIST_FOR_SALE và request PENDING/APPROVED đúng physical card |
| 16B | RETURNING_TO_COUNTRY | INTERNATIONAL_RETURN | Latest confirmed RETURN_DOMESTIC và kiện quốc tế đã dispatch |
| 17 | ARRIVED_HOME_COUNTRY | INTERNATIONAL_RETURN | Kiện quốc tế đã dispatch |
| 18 | MOVING_LOCAL_WAREHOUSE | INTERNATIONAL_RETURN | Kiện quốc tế đã dispatch |
| 19 | RECEIVED_LOCAL_WAREHOUSE | INTERNATIONAL_RETURN | Kiện quốc tế RECEIVED |
| 20 | ON_THE_WAY_TO_OWNER | OWNER_RETURN | Kiện nội địa MANUAL đúng decision, IN_TRANSIT |
| 21 | DELIVERED_TO_OWNER | OWNER_RETURN | Kiện nội địa MANUAL DELIVERED; chưa là owner confirmation |
| 22 | JOURNEY_COMPLETED | SUBMISSION | Tất cả thẻ đạt kết quả nhánh, không còn inspection hoặc case OPEN/IN_REVIEW |
| — | STORAGE | SUBMISSION | Latest confirmed HOLD và Holding thực tế |
| — | CANCELLED | SUBMISSION | Submission đã CANCELLED/REJECTED tại workflow nguồn |

Mốc 1–15 đi tuần tự; tại 15 chọn LISTING_HANDOFF, RETURNING_TO_COUNTRY hoặc STORAGE. Nhánh hồi hương
đi tiếp 17–21, rồi 22. Sau kiểm tra từng thẻ ở bước 3/10, bước hồ sơ/lô kế tiếp chỉ ghi khi mọi thẻ đã
sẵn sàng. Trạng thái vận chuyển cấp lô không thay thế kết luận kiểm thông tin cấp thẻ.

Trường hợp nguồn đã tiến xa hơn timeline, `kind=ADOPTED` cho tiếp nhận tại mốc tiến về phía trước có
căn cứ, kèm lý do và evidence mới. Chỉ thêm quan sát được khai báo; không sinh các bước bị bỏ qua hoặc
ngày giờ quá khứ giả. Không adopt cùng mốc, lùi mốc hoặc hồ sơ đã hoàn tất/hủy. Cần đánh dấu kiểm lại
thì dùng sự kiện inspection riêng.

## Kết thúc từng nhánh

- RETURN_DOMESTIC: cần MANUAL owner-return `OWNER_CONFIRMED`, không chỉ Admin báo DELIVERED.
  Tombstone xác nhận cuối vẫn dùng được sau khi địa chỉ/tracking đã redacted; API không khôi phục PII.
- LIST_FOR_SALE: hoàn tất phần grading khi request APPROVED đã chuyển thành local catalog draft đúng
  thẻ. `REQUESTED` khác `DRAFT_CREATED`; hoàn tất grading không hứa sản phẩm đang công khai hoặc đã bán.
  Quan sát công khai phải dùng mutation riêng, theo product revision và channel triển khai.
- HOLD: cần Holding `RELEASED` sau quy trình nhận kho, yêu cầu rút, bàn giao thực và owner xác nhận.
  Gia hạn vẫn cần offer/fee consent và review riêng. Lưu kho đang hoạt động chưa là hành trình hoàn tất.

Case chậm/thất lạc tiếp tục dùng [GRADING_CASES](GRADING_CASES.md). Timeline không tự đóng case, bù tiền
hoặc quyết định custody. Case đã mở sau một lần hoàn tất không xóa sự kiện hoàn tất cũ; lần ghi kết thúc
mới vẫn kiểm case hiện hành. `hasOpenCase=null` khi gate đọc case tắt, khác với `false`.

## Quyền và đại diện fuzcake

Mọi query riêng tư kiểm session, password/session version và tài khoản active. Gate gốc là
`grading_submissions.enabled`. Owner endpoints chỉ chọn hồ sơ của caller, không nhận owner selector.
Admin đọc cần role ADMIN và `grading.view_grading_journeys`; ghi cần `grading.manage_grading_journeys`.
Permission của receipt/result/batch/return/storage/listing vẫn được kiểm tại workflow nguồn.

Ngoại lệ tự xử lý hoặc thao tác owner thay tài khoản mẫu chỉ áp dụng khi FUZCAKE_ENABLED, gate
`grading_journey.fuzcake_delegation_enabled` bật, actor là active ADMIN có
`grading.operate_fuzcake_grading`, và cả actor lẫn chủ hồ sơ có Persona đã được provision.
Các API ghi GradeSubmit còn cần grading_journey.enabled. Không suy Persona từ tên/email. Đường ghi nguồn áp dụng ngoại lệ self-processing khi profile và grant
còn hiệu lực; các quyền, xác nhận và source guards riêng vẫn bắt buộc. Bootstrap hoặc dữ liệu ngoài
namespace này giữ cấm self-processing. Không mở rộng ngoại lệ sang KYC, ví hoặc đồng thuận đối tác khác.

Admin dùng API riêng; `request.user` luôn là actor thật. FK owner tiếp tục trỏ chủ hồ sơ, source event
và GradeSubmitCommand trỏ Admin. `capacity=DELEGATED_OWNER` không giả chủ hồ sơ tự bấm xác nhận.
Không tự cấp quyền cho staff có sẵn. Thu hồi quyền/profile được kiểm lại trước commit, kể cả sau native read.

## API đọc, hàng đợi và preview

Tên field, type và nullability đầy đủ ở [GraphQL query](../GRAPHQL_QUERY_REFERENCE.md),
[mutation](../GRAPHQL_MUTATION_REFERENCE.md) và [types](../GRAPHQL_TYPE_REFERENCE.md).

| Query | Input | Kết quả |
|---|---|---|
| gradeSubmitConfig | Không có | Catalog, limits, flags và allowlist owner operations; không phải permission grant |
| myGradeSubmitJourney / adminGradeSubmitJourney | submissionId: ID! | Hồ sơ, source revision, journey revision, thẻ, nhánh, checks và completedAt nullable |
| myGradeSubmitJourneys / adminGradeSubmitJourneys | Filters bên dưới | items, totalCount trước cursor, hasNextPage, nextCursor nullable |
| myGradeSubmitHistory / adminGradeSubmitHistory | submissionId: ID!, first: Int, beforeId: ID | Lịch sử mới trước, totalCount trước cursor, endId nullable |
| adminGradeSubmitPreview | scopeKind: String!, scopeId: ID!, milestone: String!, kind: String = MILESTONE, cardReferences: [String!] | Affected submissions/thẻ, revisions, canRecord, blockers và previewDigest |
| adminGradeSubmitCommand | clientReference: UUID! | Receipt của chính actor, không sửa hoặc phát lại nghiệp vụ |
| adminGradeSubmitOwnerOffer | submissionId: ID!, kind: String! | STORAGE/LISTING offer canonical trong phạm vi Persona được cấp quyền |

ID là số nguyên dương signed-64-bit ASCII, không URL/email. `first` bỏ qua/null dùng page_size;
giá trị tường minh phải 1..page_size. History `beforeId` là ID event cuối, không đổi submission scope.
Queue filters đều optional/null bỏ qua: status nhận NOT_STARTED/ACTIVE/COMPLETED/CANCELLED;
packageCode nonempty tối đa 64; cardQuery nonempty tối đa 150, tìm văn bản JSON khai báo không phân biệt
hoa thường; milestone nhận catalog code hoặc NOT_RECORDED; checkRequired là Boolean;
outboundBatchId/internationalReturnId/ownerReturnId là ID nguồn. Query không nhận owner filter.

Queue `cursor` tối đa 2048 ký tự, signed và bind actor, loại owner/admin cùng toàn bộ filters; không dùng
chung giữa tài khoản hoặc đổi filter. `nextCursor=null` khi hết trang. Chưa có Journey trả revision=0,
NOT_STARTED, thẻ NOT_RECORDED, không tạo row trong query. Các đọc này không gọi Saleor hoặc activity.

Preview chỉ kiểm trạng thái/source/scope và trả danh sách ảnh hưởng; không xác nhận thực tế thay operator.
Ngày giờ, body, evidence còn được kiểm ở writer. Digest bind actor, milestone, event kind, nguồn/manifest,
Submission revision, Journey revision và per-card state. Membership/revision đổi phải preview lại.
Fanout giữ nguyên tập nguồn, khóa participants theo PK rồi batch/parcel/submission/journey, commit toàn bộ
timeline/audit/outbox trong một transaction. Một hồ sơ thất bại thì không ghi một phần lô.

## Ghi mốc và kiểm lại

`recordAdminGradeSubmitMilestone` trả `{ok, recorded, commandId, affected, errors}`. Khi lỗi, commandId
và affected có thể null; `recorded=false`. Query lỗi theo GraphQL error envelope, không trả zero giả.

| Argument | Mức / default | Ràng buộc |
|---|---|---|
| scopeKind / scopeId / milestone | req, không null | Scope đúng bảng và đúng nguồn còn được đọc |
| previewDigest | req String! | Digest của preview cùng actor, kind, stage và tập ảnh hưởng |
| cardReferences | optional [String!], default null | CARD bắt buộc đúng một declared reference; scope khác phải bỏ/null |
| clientReference | req UUID! | Duy nhất theo actor cho mọi lệnh GradeSubmit |
| occurredAt | req DateTime! | Có timezone, không tương lai, trong lookback_days, không trước hồ sơ hoặc quan sát trước của thẻ |
| operationsConfirmed | req Boolean! | Chỉ true; không đồng nghĩa owner consent hoặc provider verification |
| evidenceReference | req UUID! | Tham chiếu opaque riêng tư, không URL/file fetch hoặc bằng chứng do server tự tạo |
| publicMessage | req String! | Nonempty, NFC/plain text, tối đa text_max_length |
| internalNote | optional String, default chuỗi rỗng | Cùng giới hạn, chỉ staff đọc; null không hợp lệ |
| kind | optional String, default MILESTONE | MILESTONE, ADOPTED, CHECK_REQUIRED hoặc CHECK_RESOLVED; null không hợp lệ |
| reason | optional String, default chuỗi rỗng | Bắt buộc nonempty khi kind khác MILESTONE; null không hợp lệ |

Ngày quan sát còn bị chặn bởi nguồn: receipt theo received_at; bước 5/6 sau batch.createdAt, bước 6 không
sau dispatch; bước 7–12 sau dispatch và không sau actual delivery nếu lô đã DELIVERED; 13/14 không trước
actual grader delivery; 15 không trước result.createdAt. Hồi hương 16B–18 sau dispatch và không sau actual
receipt nếu kiện đã RECEIVED; 19 sau receipt. Owner-return/storage/listing dùng timestamp của source
tương ứng. Ghi muộn được giữ `recordedAt` thật, không đổi `occurredAt` của sự kiện cũ.

CHECK_REQUIRED/CHECK_RESOLVED chỉ nhận scope CARD tại bước 3 hoặc 10, có lý do, evidence và thời điểm
thực tế mới. CHECK_REQUIRED giữ mốc vật lý trước, bật checkRequired và chặn bước kế tiếp/hoàn tất.
CHECK_RESOLVED chỉ giải quyết đúng latch đang mở, không tự tiến mốc hoặc hoàn tất. Kiểm lại thẻ đã hoàn
tất mở lại đúng nhánh của thẻ, giữ sự kiện 22 cũ; cần ghi 22 mới sau khi đủ căn cứ. Thẻ khác trong hồ sơ
không bị xóa trạng thái hoàn tất. Chạm event cap vẫn cho resolve inspection và ghi terminal thật;
không nhận thêm quan sát trung gian hoặc vòng kiểm tra mới để vượt cap.

Không dùng nonce mới để ghi lại một mốc terminal đã có khi không có chuyển trạng thái.
Retry cùng actor/clientReference và payload trả command gốc, `recorded=false`, không lùi trạng thái hoặc
khôi phục private text đã hết hạn. Dùng nonce đó cho payload khác trả CONFLICT. Nếu source đã thay đổi
khi mất response, tra adminGradeSubmitCommand trước; receipt là căn cứ lệnh đã commit, không phải lệnh
gửi lại source operation. Không dùng timeout để suy thất bại.

## Owner actions qua Admin

`submitAdminFuzcakeGrading` tạo intake cho Persona qua canonical submission service. Input req/không
null: ownerId:ID, clientReference:UUID, operationsConfirmed:Boolean=true, packageCode:String,
expectedPackageRevision:Int, cards:[SubmissionCardInput!], termsVersion:String, acceptedTerms:Boolean=true.
Không có default ngầm cho các xác nhận; package/card/terms/fee/quota giữ hợp đồng
[GRADING_SUBMISSIONS](GRADING_SUBMISSIONS.md). Snapshot có acceptance_capacity=DELEGATED_OWNER; source
event ghi Admin thật. Chỉ tạo yêu cầu, không tự duyệt/nhận thẻ hoặc tạo mốc 1. Lệnh trả receipt như trên.

`executeAdminGradeSubmitOwnerAction` cần submissionId:ID!, operation:String!, arguments:GenericScalar!,
clientReference:UUID!, operationsConfirmed:Boolean! với true. `arguments` là object JSON không quá
65536 bytes, chỉ nhận arguments của một field canonical trong allowlist; unknown field bị từ chối.
Nếu field có clientReference, wrapper gắn cùng UUID; nếu client khai khác thì CONFLICT. Tài nguyên ID
phải thuộc đúng submission/owner; return request phải MANUAL. Không nhận query hoặc token native tùy ý.

Allowlist gồm cancelMyGradingSubmission, decideMyGradingReceipt, decideMyGradingResult,
requestMyGradingReturn, cancelMyGradingReturn, confirmMyGradingReturn, requestMyStorageHolding,
changeMyStorageHolding, requestMyStorageExtension, withdrawMyStorageExtension, requestMyGradingListing,
withdrawMyGradingListingRequest, openMyGradingCase, openGradingShipmentCase, withdrawMyGradingCase và
addMyGradingCaseMessage. Arguments required/optional/default/null của từng field giữ nguyên
[mutation reference](../GRAPHQL_MUTATION_REFERENCE.md) và module nguồn. Các consent resultReviewed,
confirmAddress, accepted fee/offer/terms và revision không được wrapper tự điền.

Mỗi owner action có source audit và OWNER_ACTION event cùng transaction; không tự sửa milestone.
Ngữ cảnh đại diện chỉ tồn tại trong lời gọi và được xóa khi kết thúc/lỗi. Nghiệp vụ thất bại rollback cả
wrapper/source/audit/outbox. Lệnh hủy/xác nhận/rút thật vẫn có đường kết thúc khi event cap đã đầy;
no-op mới không được dùng để tăng lịch sử vô hạn.

## Quan sát công khai của listing

`observeAdminGradeSubmitPublication(listingId:UUID!, clientReference:UUID!, expectedProductRevision:Int!,
operationsConfirmed:Boolean!)` chỉ đọc product theo ID/channel của request APPROVED có linked draft.
Expected revision dương phải khớp; true acknowledgment bắt buộc. Server dùng fixed anonymous Saleor
query, không app-token write, publish/sync hoặc stock change. Sau I/O kiểm lại actor, request/product
binding và revision dưới khóa; mismatch không ghi kết luận cũ.

Native product đúng ID là PUBLICATION_OBSERVED; product=null là NOT_PUBLIC_AT_OBSERVATION. Lỗi transport
không ghi false hoặc giữ nhãn mới. Owner thấy publicationObservedAt nullable; product revision đổi,
observation hết hạn hoặc không có observation thì hiện REQUESTED/DRAFT_CREATED theo nguồn. Đây là
quan sát tại thời điểm ghi, không bảo đảm công khai liên tục hoặc chứng chỉ grading đã xác thực.

## Cấu hình, thông báo và lưu giữ

| grading_journey key | Env suffix sau POLICY_GRADING_JOURNEY_ | Default / miền |
|---|---|---|
| enabled | ENABLED | false; Boolean; chỉ chặn ghi mới, đọc lịch sử vẫn cần gate gốc |
| fuzcake_delegation_enabled | FUZCAKE_DELEGATION_ENABLED | false; Boolean; không thay FUZCAKE_ENABLED/permission/Persona |
| page_size | PAGE_SIZE | 20; 1..100 |
| max_events | MAX_EVENTS | 500; 50..10000 mỗi Journey |
| max_affected | MAX_AFFECTED | 50; 1..100 hồ sơ mỗi lệnh |
| lookback_days | LOOKBACK_DAYS | 365; 1..3650 |
| text_max_length | TEXT_MAX_LENGTH | 2000; 100..4000 |
| detail_retention_days | DETAIL_RETENTION_DAYS | 365; 1..3650 |
| cleanup_batch_size | CLEANUP_BATCH_SIZE | 100; 1..500 |

Bootstrap không bật hai flags mới. Profile template fuzcake khai bật chúng; configure chỉ áp dụng giá
trị được khai, validate toàn bộ trước atomic write và giữ giá trị runtime khác/credential. Không bật
profile hoặc seed trên dữ liệu thật chỉ để kích hoạt GradeSubmit. Tra [CONFIGURATION](../CONFIGURATION.md).

Khi notifications.enabled bật, mỗi sự kiện đã commit tạo outbox category GRADING, kind GRADESUBMIT_<event kind>, dedupe theo journey/
revision. Chỉ chủ hồ sơ nhận, loại actual actor; notification preferences áp dụng khi dispatch. Body là
thông điệp tối thiểu cùng submission ID, không internal note/evidence/địa chỉ; target /grading là route
grading hiện có. Đây là in-app notification, không email/SMS/web push, không phát từ activity. Việc
thêm notification không cấp quyền đọc hồ sơ; xem [NOTIFICATIONS](NOTIFICATIONS.md).

privateExpiresAt tính từ recordedAt thật, không đợi custody đóng hoặc dùng ngày quan sát lùi. Trước
cleanup, owner/staff reader đã che publicMessage/internalNote/reason/evidence hết hạn. Bounded task
`apps.core.tasks.prune_gradesubmit_events` và `python manage.py prune_gradesubmit_events` redact chúng,
giữ minimal per-card state, timestamps, source IDs, revisions, command digest và actor audit. Không xóa
inspection latch, kết quả, owner confirmation, custody hoặc financial obligation. History đọc của owner
không có actorId/internalNote/reason/evidence/before/after/source payload; staff cần permission riêng.

## Nâng cấp và lỗi

Sao lưu database/config theo quy trình vận hành; đồng bộ template/policy trước migrate. Chạy migration
`grading.0012_gradesubmit_journeys` và `notifications.0004_grading_event_category`, rồi khởi động lại API,
worker/beat. Không backfill timeline hoặc gán nhãn MANUAL cho hồ sơ DEMO. Cấp quyền có chủ đích; query
hồ sơ cũ trả NOT_STARTED cho tới khi có quan sát mới hoặc ADOPTED có căn cứ. Migration đảo chiều từ
0012 từ chối nếu đã có Journey/Command/Event, giữ audit; không xóa bảng để hạ phiên bản. Dùng backup
được đối chứng nếu cần phục hồi, không destroy/reset deployment.

GRADING_JOURNEY_STATE là sai bước/nhánh; GRADING_JOURNEY_SOURCE là thiếu căn cứ nguồn;
GRADING_JOURNEY_REVIEW_REQUIRED là inspection/case chưa giải quyết; GRADING_JOURNEY_LIMIT là cap.
AUTH_REQUIRED/AUTH_FORBIDDEN, FEATURE_DISABLED, NOT_FOUND, VALIDATION_INVALID, PARAMETER_UNKNOWN,
OPERATION_ACK_REQUIRED, CONFLICT và PROVIDER_UNAVAILABLE giữ ngữ nghĩa chung ở
[ERROR_REFERENCE](../ERROR_REFERENCE.md). Lỗi nghiệp vụ nguồn giữ mã nguồn, không đổi thành thành công
chỉ vì đã tạo preview.

[Điều hướng tài liệu](../../NAVIGATION.md)

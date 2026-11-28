[🧭 Điều hướng](../NAVIGATION.md)

# Platform errors and warnings

Registry: `backend/apps/core/errors.py`. Client xử lý theo code, không so sánh message. Nội dung message/log trong mã nguồn dùng tiếng Anh.

| Code | Loại | Cách xử lý |
|---|---|---|
| VALIDATION_REQUIRED | Thiếu dữ liệu bắt buộc | Bổ sung field được chỉ ra |
| VALIDATION_INVALID | Vi phạm rule của field | Sửa theo policy/document |
| PARAMETER_UNKNOWN | Tham số không hỗ trợ | Bỏ tham số, đối chiếu schema |
| PARAMETER_TYPE | Sai kiểu hoặc null không hợp lệ trong GraphQL | Sửa kiểu đầu vào |
| CSRF_FAILED | CSRF token/origin không hợp lệ | Lấy lại token, kiểm tra origin |
| AUTH_REQUIRED | Không có session hợp lệ | Đăng nhập |
| AUTH_INVALID_CREDENTIALS | Sai thông tin xác thực | Kiểm tra thông tin; không suy đoán account existence |
| AUTH_FORBIDDEN | Thiếu quyền hoặc điều kiện xác thực | Kiểm tra permission/policy |
| TOKEN_INVALID | Proof sai, hết hạn, dùng rồi hoặc sai chủ | Yêu cầu proof khác |
| NOT_FOUND | Không tìm thấy trong phạm vi được phép | Kiểm tra ID |
| CONFLICT | Trùng hoặc state không phù hợp | Đọc trạng thái và điều chỉnh |
| RATE_LIMITED | Hết ngân sách trong cửa sổ | Chờ AUTH_RATE_WINDOW |
| UPSTREAM_NETWORK | API không kết nối được Saleor | Kiểm tra dependency; có thể retry query |
| PROVIDER_UNAVAILABLE | SMTP/HTTP/schema upstream không đáp ứng | Kiểm tra dịch vụ phụ thuộc |
| FEATURE_UNAVAILABLE | Operation không bật | Không gửi lại cùng request |
| INTERNAL_ERROR | Lỗi ngoài dự kiến | Tra X-Request-ID trong log |

## Response

Mutation nghiệp vụ có `ok`, `user` nullable, `errors`, `warnings`. Issue có code, severity ERROR/WARNING, message, field nullable và params JSON. Thành công có errors rỗng. Mutation không trả entity có user=null; đọc query tương ứng để lấy dữ liệu.

Query thất bại, lỗi GraphQL syntax/schema/coercion và lỗi ngoài dự kiến nằm trong top-level errors. GraphQL path chỉ vị trí response; extensions.field chỉ field đầu vào nghiệp vụ. Vị trí theo model có thể dùng tên snake_case như `phone_number`; lỗi schema chỉ rõ tên tham số GraphQL camelCase. Các lỗi validation trả field đầu tiên, không bảo đảm trả toàn bộ lỗi cùng lúc.

Unknown field của query hoặc lỗi syntax dùng VALIDATION_INVALID; tham số/field input không hỗ trợ dùng PARAMETER_UNKNOWN. Nhận diện các nhóm lỗi coercion dựa trên GraphQL-core được pin, có regression test. HTTP 200 không đồng nghĩa mutation thành công: luôn kiểm tra top-level errors, payload.ok và payload.errors.

CSRF middleware trả HTTP 403 với error.code=CSRF_FAILED trước GraphQL; lỗi transport/body quá lớn có thể do web server xử lý. Khi browser mất mạng hoặc không nhận response, client phải biểu diễn lỗi kết nối riêng: server không thể bảo đảm trả JSON trong trường hợp đó.

Warning không làm thao tác thất bại. Chỉ dùng severity=WARNING khi có cảnh báo thực sự; mảng warnings rỗng là hợp lệ, không tạo cảnh báo giả để lấp response. Không trả stack trace, SQL, password, token hoặc raw exception. X-Request-ID được sinh phía server cho mỗi request.

## Favorites

`FAVORITES_LIMIT` (severity `ERROR`, field `productId`, params `maxItems`) báo danh sách của chủ session đầy. Bỏ một mục trước khi lưu mục khác. Bỏ lưu vẫn thành công khi upstream không truy cập được. Xem [FAVORITES](modules/FAVORITES.md) cho bảng lỗi theo luồng.

## Shopping cart và tunnel

Module giỏ dùng `CART_QUANTITY_EXCEEDED`, `CART_LINE_LIMIT`, `STOCK_INSUFFICIENT`, `CART_PRODUCT_UNAVAILABLE`, `CART_CHANNEL_UNAVAILABLE`, `CART_CHANNEL_MISMATCH`, `CART_REJECTED` với severity ERROR. `CART_EXPIRED` và `CART_RECREATED` là WARNING, không làm ok=false. Mapping, vị trí field và hành động khắc phục nằm tại [SHOPPING_CART](modules/SHOPPING_CART.md).

`TUNNEL_HTTPS_REQUIRED` là lỗi HTTP 400 của middleware khi Host endpoint không mang scheme HTTPS hợp lệ theo hợp đồng proxy; lỗi cấu hình endpoint làm tiến trình dừng bằng ImproperlyConfigured. Chúng không tắt hoặc thay thế `CSRF_FAILED`. Xem [NGROK_GUIDE](NGROK_GUIDE.md).

## Activity recording and statistics

FEATURE_DISABLED bảo vệ cổng ghi/xem tương ứng; AUTH_FORBIDDEN bảo vệ role. ACTIVITY_TYPE_DISABLED từ chối loại tắt; ACTIVITY_CONSENT_REQUIRED yêu cầu opt-in cho scope hiện tại. ACTIVITY_STORAGE_BUSY trả 503 khi file bận quá timeout, ACTIVITY_STORAGE_UNAVAILABLE trả 503 khi schema/file/namespace không khả dụng. RATE_LIMITED trả Retry-After; eventId khác payload trả CONFLICT. Không fallback sang database chính hoặc trả stored=true khi lỗi.

ACTIVITY_DATA_UNAVAILABLE giữ metrics=null khi không có nguồn dữ liệu. REST thống kê/history và GraphQL dùng cùng owner gate/source SQLite. Route gốc /api/activity/ vẫn FEATURE_UNAVAILABLE 501 để giữ contract placeholder cũ; collector chỉ nhận POST /api/activity/events/. Xem [ACTIVITY](modules/ACTIVITY.md).

## Product management

INTEGRATION_NOT_CONFIGURED báo thiếu app token server. AUTH_FORBIDDEN và NOT_FOUND bảo vệ role/owner; CONFLICT bảo vệ expectedRevision, variant hoặc trạng thái chưa READY; VALIDATION_REQUIRED/INVALID áp field/preset/price/image. UPSTREAM_NETWORK không đồng nghĩa remote chưa ghi; đọc lại trạng thái trước retry. Lỗi không echo raw upstream message/token. Xem [PRODUCT_MANAGEMENT](modules/PRODUCT_MANAGEMENT.md) cho luồng desired state, FAILED và multipart ảnh.

## Administrative account status

ACCOUNT_PROTECTED từ chối đổi trạng thái tài khoản self, ADMIN, staff, superuser hoặc local admin; không có ngoại lệ superuser qua API. CONFLICT với field expectedRevision yêu cầu đọc lại trạng thái trước khi quyết định retry. AUTH_FORBIDDEN cũng áp dụng khi có role ADMIN nhưng thiếu permission riêng. Xem [ACCOUNT_ADMINISTRATION](modules/ACCOUNT_ADMINISTRATION.md) cho toàn bộ input/query/payload và side effect.

## Product discussion

COMMENT_PRODUCT_UNAVAILABLE yêu cầu ownership record READY, publication intent và store/owner active, đồng thời xác nhận visibility qua public Saleor query. Không tự suy ra product bị xóa khi Saleor timeout: UPSTREAM_NETWORK/PROVIDER_UNAVAILABLE được giữ riêng. COMMENT_REMOVED từ chối restore nội dung đã redaction và tái tạo bằng cùng clientReference. CONFLICT cho reference khác payload hoặc revision cũ; RATE_LIMITED áp dụng new committed posts theo user/window. Xem [PRODUCT_COMMENTS](modules/PRODUCT_COMMENTS.md) cho hợp đồng đầy đủ.

## Private violation reports

REPORT_EXPIRED chỉ áp dụng replay reference thuộc chính reporter khi case còn lưu vật lý nhưng hết thời hạn; dừng retry tự động, không dùng UUID mới để bỏ qua lỗi. NOT_FOUND bảo vệ case ngoài scope/hết hạn và target không public; AUTH_FORBIDDEN gồm reviewer thiếu permission hoặc self-review; CONFLICT gồm changed payload/revision/terminal state. Không trả thành công khi visibility upstream thất bại. Idempotency bị giới hạn bởi retention, chi tiết tại [VIOLATION_REPORTS](modules/VIOLATION_REPORTS.md).

## Store logos

Mutation ảnh shop dùng VALIDATION_INVALID (field imageBase64, alt hoặc expectedRevision), CONFLICT cho revision cũ, FEATURE_DISABLED cho upload flag, AUTH_REQUIRED/FORBIDDEN cho identity/owner/suspension và NOT_FOUND khi chưa có shop. Không mất ảnh cũ nếu validation hoặc transaction thất bại. HTTP ảnh trả 404 cho URL cũ/đã xóa/không đủ quyền, không biến thành GraphQL issue envelope. Xem [STORE_LOGOS](modules/STORE_LOGOS.md).

## Checkout preparation

CHECKOUT_REQUIRED yêu cầu cart active/có line; CHECKOUT_ADDRESS_INVALID bảo vệ mapping/country/native address rules và params.addressField chỉ nhận allowlist field. CHECKOUT_DELIVERY_UNAVAILABLE yêu cầu tính/chọn lại option khi method/price/scope thay đổi. CHECKOUT_REJECTED là fallback native business rejection. CONFLICT với expectedUpdatedAt buộc đọc lại; native write không rollback theo transaction local và có thể đã commit trước UPSTREAM_NETWORK. Lỗi upstream không được biến thành options rỗng. Xem [CHECKOUT_PREPARATION](modules/CHECKOUT_PREPARATION.md).

## Buying requests

BUYING_REQUEST_LIMIT yêu cầu đóng bài đang mở trước khi đăng bài mới. RATE_LIMITED áp dụng tổng bài/đề nghị mới theo actor; replay và đóng/rút không tiêu quota. CONFLICT phân biệt bằng field clientReference/body/expectedRevision; NOT_FOUND bảo vệ quyền sở hữu đề nghị/bài private. Xem [BUYING_REQUESTS](modules/BUYING_REQUESTS.md) cho vòng đời, retry và input.


## Grading service guide

GRADING_CURRENCY_MISMATCH từ chối so sánh gói khác tiền tệ, không tự FX. NOT_FOUND che gói draft/future/hết hạn; CONFLICT bảo vệ code/expectedRevision. MINIMUM_CARDS, DECLARED_VALUE_REQUIRED và DECLARED_VALUE_EXCEEDED là eligibilityIssues trên item, làm listedFeeTotal=null; không phải warning/exception. Xem [GRADING_SERVICE_GUIDE](modules/GRADING_SERVICE_GUIDE.md).


## Grading submission registration

GRADING_TERMS_REQUIRED yêu cầu explicit acceptance của phiên bản hiện tại. GRADING_PACKAGE_CHANGED và GRADING_INTAKE_POLICY_CHANGED chặn tạo/duyệt gửi dựa trên gói hoặc điều kiện đã đổi. GRADING_PACKAGE_INELIGIBLE kèm params.reason MINIMUM_CARDS/DECLARED_VALUE_EXCEEDED; GRADING_SUBMISSION_LIMIT bảo vệ số hồ sơ mở; GRADING_SUBMISSION_STATE bảo vệ state machine/cutoff hủy. NOT_FOUND che hồ sơ khác owner, CONFLICT bảo vệ retry payload/revision. Xem [GRADING_SUBMISSIONS](modules/GRADING_SUBMISSIONS.md).


## Physical grading receipts

GRADING_RECEIPT_LIMIT bảo vệ tổng ảnh/byte và số phiên bản. GRADING_RECEIPT_UNRESOLVED chặn xác nhận khi còn sai lệch hoặc không có thẻ. GRADING_SUBMISSION_STATE chặn sửa sau xác nhận; CONFLICT bảo vệ revision/latest receipt và replay payload. NOT_FOUND che ảnh/hồ sơ ngoài scope; HTTP private image dùng 404 chung và không trả 304 bỏ qua quyền. Chi tiết ở [GRADING_RECEIPTS](modules/GRADING_RECEIPTS.md).


## Outbound grading batches

GRADING_BATCH_INELIGIBLE bảo vệ receipt confirmation, active allocation, owner activity, nhóm dịch vụ/revision/currency và số lượng. GRADING_BATCH_STATE chặn cancel/upload sau dispatch hoặc progress ngoài state machine; GRADING_BATCH_LIMIT giới hạn proof count/bytes. CONFLICT bảo vệ code/UUID/revision/unique allocation, NOT_FOUND che membership hoặc proof sai lô. Chi tiết tại [GRADING_BATCHES](modules/GRADING_BATCHES.md).


## Grading support cases

GRADING_CASE_INELIGIBLE yêu cầu hồ sơ đã xác nhận thực nhận trở đi. GRADING_CASE_ACTIVE/LIMIT/UPDATE_LIMIT bảo vệ một active case/submission, tổng case và event cap; terminal closure vẫn được phép. GRADING_CASE_STATE chặn append/review sau đóng; GRADING_CASE_EXPIRED từ chối replay UUID case đã quá closed retention. NOT_FOUND che private/expired case, CONFLICT bảo vệ UUID/revision. Xem [GRADING_CASES](modules/GRADING_CASES.md).


## Customer order placement

ORDER_OUTCOME_UNKNOWN giữ khóa giỏ và yêu cầu read-only reconcile, không khẳng định thất bại. ORDER_TERMS_REQUIRED/CHECKOUT_INCOMPLETE/CHANNEL_UNSAFE/PAYMENT_UNSUPPORTED bảo vệ COD trước irreversible write; ORDER_INTEGRATION_UNREADY yêu cầu app riêng đúng quyền. Native errors không rõ sau write trở thành UNKNOWN. CREATED_REVIEW_REQUIRED vẫn có order, attentionReasons không phải lỗi để tự đặt lại. Xem [ORDER_PLACEMENT](modules/ORDER_PLACEMENT.md).

## Customer receipt confirmation

ORDER_RECEIPT_ACK_REQUIRED yêu cầu received=true rõ ràng; ORDER_RECEIPT_NOT_READY giữ receipt chưa tạo khi fulfillment/quantity/coverage chưa phù hợp. CONFLICT yêu cầu xem lại snapshot/revision hoặc retry đúng UUID đã gửi. Native payload không hợp lệ giữ cache cũ. NOT_FOUND không tiết lộ đơn của người khác. Xem [ORDER_DELIVERY](modules/ORDER_DELIVERY.md).

## Demo shipping and sandbox payments

DEMO_SHIPMENT_STATE từ chối transition/order state không phù hợp; DEMO_SHIPMENT_LIMIT giới hạn shipment/timeline. SANDBOX_ACK_REQUIRED cần demoAccepted=true; SANDBOX_PAYMENT_UNSUPPORTED từ chối quote/currency/state; SANDBOX_PAYMENT_LIMIT giới hạn attempts. IPN dùng response contract RspCode riêng của VNPAY, không GraphQL issue: 97 sai MAC, 04 sai amount/binding, 99 chưa xử lý được, 00 commit, 02 replay. Return hợp lệ không phải thành công thanh toán. Xem [DEMO_SHIPPING](modules/DEMO_SHIPPING.md), [VNPAY_SANDBOX](modules/VNPAY_SANDBOX.md).

## Manual and demo grading results

GRADING_RESULT_STATE giới hạn đúng active member/stage và quyết định cuối; GRADING_RESULT_LIMIT chặn vượt số version; GRADING_RESULT_UNRESOLVED chặn xác nhận thẻ thiếu/sai định danh; GRADING_RESULT_ACK_REQUIRED yêu cầu demoAccepted=true ở API demo; GRADING_MANUAL_RESULT_ACK_REQUIRED yêu cầu recordsChecked/resultReviewed=true ở API chính thức; GRADING_RESULT_MODE chặn trộn nguồn hoặc dùng nhầm API. CONFLICT bảo vệ revision/report mới nhất/UUID. Xem [GRADING_RESULTS](modules/GRADING_RESULTS.md).

## Seller reputation

REVIEW_INELIGIBLE cần entitlement đúng historical seller và owner receipt; REVIEW_STATE từ chối trạng thái chưa publish/đã withdrawn hoặc thao tác không phù hợp; REVIEW_UPDATE_LIMIT giới hạn revision nhưng không chặn withdrawal. CONFLICT bảo vệ unique transaction review/reply/nonce/revision. Nội dung pending không phải publication thành công. Xem [SELLER_REVIEWS](modules/SELLER_REVIEWS.md).

## Order cancellation inquiries

CANCELLATION_STATE từ chối stage/transition không phù hợp; CANCELLATION_LIMIT giới hạn active/per-order/admin updates; CANCELLATION_EXPIRED yêu cầu không tự replay request cũ hết access retention. CONFLICT bao gồm native quote/revision/UUID/active duplicate. Request accepted không có nghĩa order đã canceled; provider failure không được trả native success giả. Xem [ORDER_CANCELLATIONS](modules/ORDER_CANCELLATIONS.md).

## Seller workbench

SELLER_ORDER_STATE từ chối bước không hợp lệ; SELLER_ORDER_HOLD yêu cầu xử lý local/native review; SELLER_ORDER_MAPPING_CHANGED fail closed khi không chứng minh own slice; SELLER_ORDER_DEMO_ACK_REQUIRED cần demoAccepted=true. Snapshot thay đổi trả CONFLICT nhưng giữ cache mới để seller đọc lại; handover quota/failure không tạo parcel thành công giả. Xem [SELLER_ORDERS](modules/SELLER_ORDERS.md).

## Cached reporting

REPORT_SCAN_LIMIT từ chối cohort vượt cap thay vì truncate. REPORT_DATA_UNAVAILABLE từ chối cache/precision không thể cộng chính xác, không trả báo cáo 0 giả. Missing valid legacy slice trả metadata coverage và monetary null theo contract, stale cache trả warning riêng. Xem [ORDER_REPORTING](modules/ORDER_REPORTING.md).

## Demo phone OTP

PHONE_DEMO_ACK_REQUIRED yêu cầu nhận biết simulator; PHONE_CONTACT_REQUIRED cần registered phone; PHONE_DEMO_COOLDOWN và PHONE_DEMO_LIMIT tách resend/cap khỏi RATE_LIMITED window. TOKEN_INVALID không chứng minh real phone ownership và sai mã vẫn commit attempts. FEATURE_DISABLED khi không local/DEBUG hoặc policy tắt, kể cả replay. Xem [PHONE_VERIFICATION_DEMO](modules/PHONE_VERIFICATION_DEMO.md).

## Manual identity review

IDENTITY_STATE chặn duplicate active/approved và transition sai; IDENTITY_LIMIT chặn retained/update cap (vẫn cho terminal withdrawal); IDENTITY_EXPIRED chặn truy cập/replay hết retention. CONFLICT phân biệt revision/nonce payload. APPROVED không phải official verification và không đổi contact/login/seller flags. Xem [IDENTITY_REVIEW](modules/IDENTITY_REVIEW.md).

## Grading return demo

GRADING_RETURN_INELIGIBLE chặn result/decision/member không đủ điều kiện; GRADING_RETURN_STATE chặn double return/stage sai; GRADING_RETURN_LIMIT chặn request/events cap nhưng vẫn cho hoàn tất terminal. GRADING_RETURN_ACK_REQUIRED yêu cầu demo/address assertions; GRADING_RETURN_EXPIRED chặn private access/replay sau retention. CONFLICT bảo vệ nonce/revision. Xem [GRADING_RETURNS](modules/GRADING_RETURNS.md).

## Comment-author blocking

COMMENT_INTERACTION_UNAVAILABLE từ chối direct discussion interaction bằng mã chung, không chỉ ra bên tạo preference. COMMENT_BLOCK_LIMIT tách retained/active quota khỏi RATE_LIMITED; COMMENT_BLOCK_EXPIRED từ chối truy cập withdrawn record hết hạn. CONFLICT bảo vệ nonce/source và lifecycle revision; không hồi sinh block đã rút bằng retry. Xem [COMMENT_BLOCKING](modules/COMMENT_BLOCKING.md).

## Identity evidence images

IDENTITY_EVIDENCE_FROZEN chặn thay kind hoặc bổ sung ảnh vào reference đã được kiểm duyệt; IDENTITY_EVIDENCE_LIMIT chặn count/bytes cap. Existing IDENTITY_STATE/LIMIT/EXPIRED/CONFLICT bảo vệ lifecycle/revision/retention. HTTP không phân biệt auth/resource failure cho client, trả 404 không ảnh; xem [IDENTITY_EVIDENCE](modules/IDENTITY_EVIDENCE.md).

## Auction configuration demo

AUCTION_PLAN_STATE từ chối duplicate open product/locked transition; AUCTION_PLAN_PRODUCT yêu cầu current owned public variant, không phải inventory reservation. AUCTION_PLAN_LIMIT/EXPIRED/ACK_REQUIRED quản lý quota/retention/demo. CONFLICT bảo vệ nonce/local revision/product snapshot; provider failure không tạo approval giả. Xem [AUCTION_PLANS](modules/AUCTION_PLANS.md).

## Demo auction previews

AUCTION_PREVIEW_ACK_REQUIRED/STATE bảo vệ explicit publication và terminal source; AUCTION_PREVIEW_SCAN_LIMIT yêu cầu refine thay vì truncate visibility. AUCTION_FOLLOW_LIMIT/EXPIRED tách quota/retention khỏi RATE_LIMITED; follow không là bidding/guarantee. Private type và fresh source guard ngăn follow đọc lại nội dung hidden. Xem [AUCTION_PREVIEWS](modules/AUCTION_PREVIEWS.md).

## Local bidding simulator

AUCTION_SIMULATION_STATE/TERMS/LIMIT/EXPIRED bảo vệ window/consent/cap/retention. AUCTION_DEMO_GUARANTEE yêu cầu đủ local confirmed amount, không PSP verified; AUCTION_BID_INVALID chặn minimum/lattice sai. CONFLICT trả quote/nonce mismatch, không tự nâng giá hoặc tạo nghĩa vụ thật. Xem [AUCTION_SIMULATION](modules/AUCTION_SIMULATION.md).

## Private simulated bid withdrawals

AUCTION_WITHDRAWAL_STATE/LIMIT/POLICY lần lượt chặn state/window, retained quota và thiếu xác nhận manual review. CONFLICT bảo vệ cả case/session revision; không tự duyệt lại khi có giá cạnh tranh. Xem [BID_WITHDRAWALS](modules/BID_WITHDRAWALS.md).

## Actual operator workflows

WORKFLOW_MODE chặn sử dụng API không khớp nguồn lưu; OPERATION_ACK_REQUIRED yêu cầu xác nhận thao tác thực tế operationsConfirmed=true. Mã state/quota legacy tiếp tục dùng cho cả nguồn và không quyết định isDemo. Xem [MANUAL_OPERATIONS](modules/MANUAL_OPERATIONS.md).

## Actual storage

STORAGE_STATE giới hạn nguồn MANUAL/HOLD, custody stage và case revision lifecycle; STORAGE_LIMIT cho retained/card/duration/event cap; STORAGE_EXPIRED chặn private history/retry hết hạn. CONFLICT bảo vệ signed offer, exact accepted fee, nonce và các revision. Release/case completion không bị event quota giữ thẻ. Xem [WAREHOUSE](modules/WAREHOUSE.md).

## Post-grading listing requests

GRADING_LISTING_STATE/LIMIT/EXPIRED lần lượt bảo vệ nguồn/card/Store/stage, retained quota và terminal private retention. CATALOG_CURRENCY_MISMATCH chặn price intent không khớp channel và expectedCurrency ở catalog sync. CONFLICT giữ offer/nonce/source/request revision; audit lỗi không để lại approved case hoặc draft rời. Xem [GRADING_LISTINGS](modules/GRADING_LISTINGS.md).

## Context-bound reporting

REPORT_CONSENT_REQUIRED yêu cầu shareCertificateDetails=true cho private certificate context; không dùng generic report để bỏ consent. NOT_FOUND bảo vệ foreign/demo/source không đủ điều kiện và admin read scope thiếu quyền/conflict; AUTH_FORBIDDEN chặn review conflict hoặc thiếu private certificate permission. REPORT_EXPIRED dùng fixed deadline của certificate case, không được kéo dài bởi đổi retention policy. Xem [CONTEXT_REPORTS](modules/CONTEXT_REPORTS.md).

## Phản ánh đề nghị tìm mua riêng tư

`REPORT_MESSAGE_CONSENT_REQUIRED` (ERROR, field `shareProposalDetails`) yêu cầu người nhận đồng ý chia sẻ đúng đề nghị với reviewer riêng. Generic report không bỏ qua consent; NOT_FOUND không phân biệt proposal ngoài scope/đã rút/không tồn tại. Xem [BUYING_MESSAGE_REPORTS](modules/BUYING_MESSAGE_REPORTS.md).

## Kiểm duyệt nguồn tìm mua

[BUYING_MESSAGE_MODERATION](modules/BUYING_MESSAGE_MODERATION.md) dùng CONFLICT cho stale moderation revision, nonce khác payload, trạng thái không thay đổi hoặc source private đã rút/khác snapshot. NOT_FOUND giữ private report/source scope; AUTH_FORBIDDEN cho thiếu quyền hoặc self-moderation public. Không tự thực hiện source action khi case được CONFIRMED.

## Cảnh báo khả năng mua local

CART_ITEMS_UNAVAILABLE là WARNING, params.unavailableLineCount đếm dòng local bị chặn, không làm ok=false. Thêm/tăng variant đã xác định bị chặn dùng ERROR CART_PRODUCT_UNAVAILABLE; native stock errors vẫn có hiệu lực. LOCAL_ITEMS_UNAVAILABLE là checkout preparation issue, không phải error code hoặc kết quả thanh toán. Xem [CART_AVAILABILITY](modules/CART_AVAILABILITY.md).

## Store status transitions

[STORE_STATUS](modules/STORE_STATUS.md) dùng CONFLICT cho stale statusRevision, canonical no-op hoặc nonce khác payload/hết hạn; AUTH_FORBIDDEN khi owner mở bán trong lúc suspended hoặc self-admin. State/audit/budget/profile rollback chung khi có lỗi; success không chứng minh native publication.

## Phiên bản hồ sơ người bán

[SELLER_APPLICATION_HISTORY](modules/SELLER_APPLICATION_HISTORY.md) dùng CONFLICT cho stale revision hoặc nonce khác payload/hết hạn; không retry qua legacy để bỏ qua guard. AUTH_FORBIDDEN giữ review permission/self-review, RATE_LIMITED áp dụng budget submit/review riêng. Lỗi audit/Store rollback cả grant SELLER và trạng thái hồ sơ.

## Lô grading vận chuyển trở về

GRADING_RETURN_BATCH_INELIGIBLE, GRADING_RETURN_BATCH_STATE và GRADING_RETURN_BATCH_LIMIT là ERROR cho manifest/source, lifecycle và nonterminal event cap. GRADING_RESULT_MODE chặn DEMO report khi actual return ledger tồn tại; OPERATION_ACK_REQUIRED yêu cầu xác nhận thao tác thực. Mapping và guard ở [GRADING_RETURN_BATCHES](modules/GRADING_RETURN_BATCHES.md).

## Grading shipment context consent

GRADING_CASE_CONTEXT_CONSENT_REQUIRED là ERROR ở shareShipmentDetails, yêu cầu owner đồng ý share selected tracking context với support. NOT_FOUND không cho dò nguồn foreign/expired/redacted hoặc DEMO domestic; GRADING_CASE_ACTIVE và budget dùng chung general/new route. Xem [GRADING_SHIPMENT_CASES](modules/GRADING_SHIPMENT_CASES.md).

## Tổng quan grading

[GRADING_PROGRESS](modules/GRADING_PROGRESS.md) phân biệt state data AVAILABLE/NOT_STARTED/FEATURE_DISABLED/EXPIRED với GraphQL lỗi AUTH_REQUIRED/NOT_FOUND/VALIDATION_INVALID. Source infrastructure failure không được đổi thành dữ liệu rỗng. Root grading submissions gate vẫn trả FEATURE_DISABLED; các module đọc khác có component availability riêng.

## Complete machine-code registry

[ERROR_REFERENCE](ERROR_REFERENCE.md) được sinh từ registry. ORDER_CONSENT_REQUIRED yêu cầu counterparty
agreement; ORDER_GOVERNANCE_STATE cho nghĩa vụ/state/case chặn thao tác; ORDER_GOVERNANCE_LIMIT cho quota
retained. Không so sánh message để xử lý lỗi. Network lost response không bảo đảm có JSON error; giữ UUID và
reconcile theo contract của module.

[🧭 Điều hướng](../NAVIGATION.md)

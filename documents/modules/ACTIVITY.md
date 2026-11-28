[🧭 Điều hướng](../../NAVIGATION.md)

# Activity API design and usage contract

Module ghi activity tường minh và đọc dữ liệu riêng qua session hiện có. Collector không phụ thuộc catalog, search, article hoặc Saleor để tiếp nhận event; targetId là tham chiếu client cung cấp, không xác minh giao dịch hoặc quyền truy cập nội dung. Mặc định cổng ghi, cổng xem và mọi loại event đều tắt.

## Khởi chạy

Cập nhật source, giữ file env/data đang có rồi chạy `devctl init` và `devctl up`. init sinh namespace một lần và bổ sung khóa thiếu, không xoay credential cũ. Compose build backend, migrate database chính và chạy job activity-init để migrate riêng alias SQLite trước khi API/worker lên. Không cần seed catalog hoặc cấu hình token Saleor để thử event; chỉ cần có tài khoản fuzzy-pancake và session hợp lệ. Stack chung vẫn chạy các service hiện có; module không yêu cầu gọi hoặc tạo dữ liệu ở các module nghiệp vụ.

Bật các cổng/type trong env theo ví dụ bên dưới, chạy `devctl up` để nhận lại cấu hình. Người dùng cần đồng ý qua endpoint preferences trước lần ghi đầu. Lỗi job khởi tạo file/schema/namespace chặn API/worker startup; lỗi SQLite khi hệ thống đang chạy trả lỗi riêng ở API activity, không fallback database chính. Health ready chung kiểm tra business database/cache, không thay việc kiểm tra config activity bằng session và log activity-init.

## Nguyên tắc bắt buộc

**Activity là một module/API tập trung, chỉ ghi sự kiện khi endpoint ghi nhận được gọi rõ ràng và mọi điều kiện ghi đều cho phép. Quyền cho người dùng xem lịch sử/thống kê có thể bật/tắt độc lập với ghi nhận. Toàn bộ event, consent và dữ liệu phụ trợ của activity nằm trong một file SQLite riêng, không chung database nghiệp vụ. Không cài tracking ngầm vào middleware, signal, model, resolver hoặc service của module khác.**

Đọc sản phẩm, thực hiện tìm kiếm, đăng nhập hoặc mở trang thống kê không tự tạo event. Tắt quyền xem không mặc nhiên bật/tắt ghi và không thay thế consent. Tắt ghi không xóa dữ liệu cũ; xóa dữ liệu là thao tác riêng, có chủ đích. Những nguyên tắc này cũng áp dụng khi bật lại một tính năng sau thời gian tắt.

## Kiến trúc tối thiểu

Giữ `apps/activity` trong backend Django hiện tại. Dùng REST namespace `/api/activity/` để phân biệt thao tác ghi, đọc và privacy. Không cần microservice, cổng mới, message broker, Elasticsearch, queue gửi nền hoặc hệ thống phân tích thời gian thực.

Database chính vẫn xác thực tài khoản và cung cấp role. API activity không phải hệ thống đăng nhập độc lập; nếu không xác thực được chủ session thì từ chối truy cập. Khác biệt là dữ liệu hoạt động không được ghi vào PostgreSQL nghiệp vụ hoặc Saleor.

| Trách nhiệm | Nơi xử lý |
|---|---|
| Phân loại event, validation, consent, quota, dedupe, thống kê, retention | Module activity |
| Ghi/đọc SQLite | Lớp lưu trữ của activity; không cho module khác ghi trực tiếp |
| Session, account active, role | Tái sử dụng hệ thống accounts hiện có |
| Gọi API khi trang thực sự mở hoặc người dùng thực hiện tìm kiếm | Điểm tích hợp rõ ràng ở ứng dụng/client |
| Định nghĩa metric và tính thời lượng | Activity contract; client chỉ gửi dữ liệu theo contract |
| API sản phẩm, tìm kiếm, checkout | Giữ nghiệp vụ riêng; không chèn lời gọi ghi activity |

Client có thể dùng một adapter nhỏ để gom cách gọi HTTP và quản lý timer. Adapter chỉ bắt đầu theo lời gọi rõ ràng của màn hình/route; không tự theo dõi mọi request, tự đăng ký global tracker khi import hoặc gửi dữ liệu khi chưa cho phép. Không sao chép logic validation/quyền/thống kê sang từng module. Tài liệu này không yêu cầu tạo frontend trong bước hiện tại.

## Bật/tắt và quyền theo tài khoản

Điều kiện ghi một event mới:

`collection_enabled AND role_allowed_for_collection AND type_enabled AND user_consent AND valid_payload AND within_quota`.

Điều kiện người dùng đọc lịch sử/thống kê:

`statistics_enabled AND role_allowed_for_statistics AND authenticated_active_owner`.

| Cho ghi | Cho xem | Hành vi thiết kế |
|---|---|---|
| false | false | Không ghi mới, không mở lịch sử/thống kê; vẫn cho quản lý consent và yêu cầu xóa |
| false | true | Đọc dữ liệu còn hạn đã lưu trước đó nếu có; không ghi mới |
| true | false | Chỉ ghi loại được bật khi có consent; không cho đọc lịch sử/thống kê |
| true | true | Ghi và đọc theo điều kiện tương ứng |

Role allowlist của ghi và xem là hai cấu hình riêng. Các loại CUSTOMER, SELLER, ADMIN không tự có ngoại lệ. Role đọc từ server, không nhận userId/role trong payload. Người dùng chỉ xem dữ liệu của chính mình; thiết kế tối thiểu không có API admin đọc lịch sử người khác hoặc dashboard hoạt động toàn nền tảng.

Consent là opt-in riêng cho mục đích lưu lịch sử và thống kê cá nhân; không suy ra từ đăng nhập, chấp nhận điều khoản chung hoặc quyền mở dashboard. Mức đơn giản ban đầu là một lựa chọn đồng ý/không đồng ý cho bộ loại hoạt động được thông báo, không triển khai hệ thống consent nhiều tầng. Client trình bày rõ loại được bật trước khi xin đồng ý. Khi bổ sung loại hoặc mở rộng mục đích vượt phạm vi đã thông báo, phải xin đồng ý lại, không tự dùng consent cũ.

## Cấu hình thực thi

Manifest backend/config/modules/activity.toml là nguồn ánh xạ env duy nhất cho policy. Các khóa phải tồn tại; `.env.template` cung cấp default và devctl init bổ sung khóa thiếu. Đường dẫn/namespace/timeout do settings backend nạp, không nhận từ client.

| Biến | Kiểu / mức | Template / default | Giới hạn / ý nghĩa |
|---|---|---|---|
| POLICY_ACTIVITY_COLLECTION_ENABLED | Boolean / def | false | Cổng ghi toàn module |
| POLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES | CSV / def | CUSTOMER,SELLER,ADMIN | Chỉ các role cố định này; rỗng nghĩa không role nào được ghi |
| POLICY_ACTIVITY_STATISTICS_ENABLED | Boolean / def | false | Biến hiện có; điều khiển quyền xem lịch sử và thống kê trong contract mở rộng |
| POLICY_ACTIVITY_STATISTICS_ALLOWED_ROLES | CSV / def | CUSTOMER,SELLER,ADMIN | Biến hiện có; rỗng nghĩa không role nào được xem |
| POLICY_ACTIVITY_CONSENT_VERSION | String / def | activity-history-v1 | Phiên bản thông báo/mục đích; ASCII chữ/số và . _ -, tối đa 64 ký tự; thay khi phạm vi sử dụng thay đổi |
| POLICY_ACTIVITY_RETENTION_DAYS | Int / def | 30 | 1..365 ngày từ thời điểm server nhận event |
| POLICY_ACTIVITY_REQUEST_MAX_BYTES | Int / def | 2048 | 512..8192 byte body JSON; một event/request |
| POLICY_ACTIVITY_EVENTS_PER_MINUTE | Int / def | 120 | 1..600 event mới đã commit/user/phút; retry trùng không tiêu hao |
| POLICY_ACTIVITY_DURATION_MAX_MS | Int / def | 60000 | 1000..60000 ms mỗi đoạn thời lượng |
| POLICY_ACTIVITY_PAGE_SIZE | Int / def | 20 | 1..100; client first không vượt 100 |
| ACTIVITY_SQLITE_PATH | Path / def | Rỗng trên host; Compose /var/lib/cxtra-activity/activity.sqlite3 | Rỗng dùng backend/.activity/activity.sqlite3; client không chọn được |
| ACTIVITY_SQLITE_BUSY_TIMEOUT_MS | Int / def | 2000 | 100..5000; quá hạn trả lỗi storage, không giữ request vô hạn |
| ACTIVITY_ACCOUNT_NAMESPACE | UUID / req | Bootstrap sinh một lần | Gắn file activity với bộ identity hiện tại; không đổi mỗi restart |

Không có API cho client đổi file database, retention, role hoặc quota; các giá trị này chỉ do operator đặt qua env. Các default là giới hạn khởi đầu, không phải số đo năng lực chịu tải thực tế.

### Loại sự kiện và switch riêng

Mỗi enum có đúng một switch server. Tất cả mặc định false, chỉ bật loại thực sự cần dùng.

| type | Biến env | Nội dung ghi nhận |
|---|---|---|
| SEARCH_HISTORY | POLICY_ACTIVITY_SEARCH_HISTORY_ENABLED | Một lần người dùng chủ động thực hiện tìm kiếm; không gửi mỗi phím gõ |
| PAGE_VIEW_HISTORY | POLICY_ACTIVITY_PAGE_VIEW_HISTORY_ENABLED | Một lần mở màn hình/route; không phải mọi HTTP request tải tài nguyên |
| PAGE_VIEWING_TIME | POLICY_ACTIVITY_PAGE_VIEWING_TIME_ENABLED | Một đoạn thời gian active của trang |
| PRODUCT_VIEW_HISTORY | POLICY_ACTIVITY_PRODUCT_VIEW_HISTORY_ENABLED | Một lần mở trang chi tiết sản phẩm |
| PRODUCT_VIEWING_TIME | POLICY_ACTIVITY_PRODUCT_VIEWING_TIME_ENABLED | Một đoạn thời gian active xem sản phẩm |
| ARTICLE_VIEW_HISTORY | POLICY_ACTIVITY_ARTICLE_VIEW_HISTORY_ENABLED | Một lần mở bài viết khi ứng dụng có đối tượng bài viết |
| ARTICLE_VIEWING_TIME | POLICY_ACTIVITY_ARTICLE_VIEWING_TIME_ENABLED | Một đoạn thời gian active xem bài viết |
| SESSION_USAGE_TIME | POLICY_ACTIVITY_SESSION_USAGE_TIME_ENABLED | Một đoạn thời gian ứng dụng active, không phải tuổi cookie/session đăng nhập |

Các switch có kiểu Boolean / def, chỉ nhận true hoặc false. ARTICLE là hợp đồng mở rộng cho đối tượng bài viết, không khẳng định dự án đã có module bài viết. PRODUCT dùng ID công khai của Saleor; không dùng UUID ownership local hoặc URL ảnh làm ID sản phẩm. Không thêm enum/event khác bằng JSON metadata tùy ý.

PAGE có thể ghi tất cả route, kể cả route sản phẩm/bài viết. PRODUCT/ARTICLE là góc nhìn bổ sung; không cộng các count/time này với PAGE thành tổng vì có giao nhau. SESSION_USAGE_TIME cũng không bằng tổng thời gian của từng trang. Tên metric phải giữ rõ phạm vi để tránh đếm hai lần.

Ví dụ bật ghi/đọc search và product:

```dotenv
POLICY_ACTIVITY_COLLECTION_ENABLED=true
POLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES=CUSTOMER,SELLER,ADMIN
POLICY_ACTIVITY_STATISTICS_ENABLED=true
POLICY_ACTIVITY_STATISTICS_ALLOWED_ROLES=CUSTOMER,SELLER
POLICY_ACTIVITY_SEARCH_HISTORY_ENABLED=true
POLICY_ACTIVITY_PRODUCT_VIEW_HISTORY_ENABLED=true
POLICY_ACTIVITY_PRODUCT_VIEWING_TIME_ENABLED=true
```

Ví dụ này chỉ cho phép ghi search/product đối với user đã consent; những loại không bật vẫn bị từ chối. Không tự ghi vì search/product API được gọi. ADMIN trong ví dụ được phép ghi nhưng không được mở thống kê riêng vì không nằm trong allowlist xem.

## Endpoint

Tái sử dụng Django session cookie. Request thay đổi dữ liệu bắt buộc có CSRF hợp lệ như API hiện có. Không dùng token Saleor hoặc lấy subject từ body/header tự khai.

| Method và đường dẫn | Input | Chức năng và quyền |
|---|---|---|
| GET /api/activity/config/ | Không | Session active; trả quyền hiệu lực của chính user, loại được bật, consent hiện tại và giới hạn an toàn; không trả đường dẫn SQLite hoặc secret |
| PATCH /api/activity/preferences/me/ | collectionConsent Boolean req; consentScope req khi đồng ý | Session active; đồng ý chỉ hợp lệ khi collection/role cho phép và phạm vi đã được thông báo; rút đồng ý vẫn được khi tắt ghi/xem |
| POST /api/activity/events/ | Một event JSON | Ghi một sự kiện theo toàn bộ gate ghi; trả thành công sau commit SQLite |
| GET /api/activity/history/me/ | type?, first?, beforeId? | Gate xem; lịch sử còn hạn của chính user, mới nhất trước, không nhận userId |
| GET /api/activity/statistics/me/ | from?, to?, type? | Gate xem; thống kê số bản ghi/thời lượng đã ghi của chính user trong khoảng |
| DELETE /api/activity/history/me/ | Không body | Session active; rút consent và xóa toàn bộ event của mình trong một transaction SQLite; vẫn cho gọi khi ghi/xem tắt |

Đọc config hoặc thống kê không tạo event. API privacy không bị khóa theo cờ thống kê để người dùng không mất khả năng rút consent/xóa khi dashboard bị tắt. Không thêm tác dụng phụ ghi lịch sử vào login hoặc API nghiệp vụ khác.

Config trả consentScope hiệu lực, xác định từ phiên bản thông báo và tập type đang bật. Client hiển thị phạm vi này rồi gửi lại consentScope khi collectionConsent=true; scope đã đổi trả CONFLICT, yêu cầu đọc/hiển thị lại thay vì tự đồng ý. Rút consent chỉ cần collectionConsent=false. consentScope là dấu nhận diện phạm vi, không phải credential hay quyền giả lập người khác. REST statistics/history và GraphQL/dashboard dùng chung service activity; không viết hai bộ collector/tính thống kê.

GET history: first bỏ qua/null trong client adapter dùng default 20; HTTP query truyền rỗng, âm hoặc không phải số bị từ chối. beforeId là ID SQLite dương, exclusive; bỏ qua bắt đầu trang đầu. Trả items, hasNextPage, endId nullable khi rỗng. ID chỉ là cursor, không phải quyền xem.

GET statistics: from/to là RFC3339 UTC, from bao gồm và to không bao gồm; bỏ qua dùng khoảng từ hiện tại trừ 7 ngày đến hiện tại, giới hạn trong retention và tối đa 31 ngày/request. Chỉ truyền một trong hai thì dùng default của tham số còn lại và kiểm tra from < to. type bỏ qua nghĩa tách kết quả theo loại, không trộn mọi loại thành một tổng. type rỗng/không được hỗ trợ trả lỗi. Phân trang/thống kê dựa trên receivedAt của server, không dùng timestamp client để vượt retention.

Response config cho client gồm collectionEnabled, collectionAllowed, statisticsEnabled, statisticsAllowed, enabledTypes, collectionConsent, consentScope, retentionDays, durationMaxMs, requestMaxBytes. Các giá trị là quyền/cấu hình hiệu lực, không phải quyền override. Client tắt gửi khi không được phép, server vẫn kiểm tra lại mỗi request.

## Hình dạng một event

| Field client | Kiểu / mức | Null / giới hạn / ý nghĩa |
|---|---|---|
| eventId | UUID / req | Không null; ID riêng mỗi event/đoạn thời gian; giữ nguyên khi retry |
| type | Enum string / req | Không null; một trong các type đã liệt kê |
| occurredAt | RFC3339 UTC / opt | Bỏ qua dùng thời điểm nhận; null bị từ chối; không quá 24 giờ trong quá khứ hoặc 5 phút tương lai |
| viewId | UUID / req cho view và duration | Không null; ID cho một lần mở trang; dùng lại khi gửi các đoạn thời lượng cùng lần mở |
| targetId | String / req cho PRODUCT/ARTICLE | Không null/rỗng; tối đa 255 ký tự; public resource ID, không phải URL hoặc account ID |
| pageKey | String / req cho PAGE | Không null/rỗng; tối đa 100 ký tự; khóa route như product-detail hoặc catalog, không phải URL chứa query string |
| searchText | String / req cho SEARCH_HISTORY | Không null/rỗng sau NFC/trim; tối đa 200 code point cả trước và sau chuẩn hóa; không control character |
| durationMs | Int / req cho các type TIME | Không null; 1..durationMaxMs; số ms active tăng thêm của đoạn này, không phải lũy kế từ lúc mở |

Field không thuộc type bị từ chối; không có metadata map mở. SEARCH chỉ nhận eventId/type/occurredAt/searchText. SESSION_USAGE_TIME dùng viewId đại diện một phiên trang/tab ứng dụng, không dùng Django session key, và không nhận targetId/pageKey/searchText. PAGE dùng pageKey, không targetId; PRODUCT/ARTICLE dùng targetId, không pageKey. HISTORY không nhận durationMs; TIME không nhận searchText. viewId là correlation cho lần mở, eventId là chống gửi trùng.

Client chỉ gửi resource ID sau khi trang tương ứng đã tải thành công và ứng dụng được phép hiển thị. Backend activity kiểm tra định dạng, loại và quyền ghi; không gọi privileged Saleor hoặc API nội dung cho từng heartbeat để xác minh hành vi. targetId chỉ là tham chiếu client báo, không cấp quyền đọc sản phẩm/bài viết, không chứng minh người dùng thực sự xem. API đọc lịch sử trả ID đã lưu, không tự hydrate nội dung private hoặc fetch URL.

Server tự gắn subject từ session, receivedAt UTC, namespace và row ID. Không nhận userId, email, role, IP, user agent, referrer, raw URL, HTML hoặc tên file. Đặc biệt searchText có thể chứa thông tin riêng tư: chỉ gửi khi người dùng đã được thông báo và đồng ý, không log body hoặc dùng query text cho mục đích khác.

### Một lần xem sản phẩm

Sau khi product detail đã hiển thị, client gọi POST /api/activity/events/:

```json
{
  "eventId": "872e83bc-ef22-4585-989f-2b9e8dd0cd8f",
  "type": "PRODUCT_VIEW_HISTORY",
  "viewId": "b424b0be-3985-4099-991c-11d6dc6a585f",
  "targetId": "UHJvZHVjdDoxMjM="
}
```

ID sản phẩm trong ví dụ là minh họa; khi tích hợp dùng ID thực từ catalog. API chi tiết sản phẩm không bị sửa để tự ghi event. Khi mở lại trang, tạo viewId và eventId mới. Re-render cùng lần mở không gửi lại một view khác.

Sau 30 giây active, gửi một đoạn thời lượng với cùng viewId và eventId mới:

```json
{
  "eventId": "f0f5c1fb-66a0-4134-91d5-59fdf7234af8",
  "type": "PRODUCT_VIEWING_TIME",
  "viewId": "b424b0be-3985-4099-991c-11d6dc6a585f",
  "targetId": "UHJvZHVjdDoxMjM=",
  "durationMs": 30000
}
```

Không gửi 30000 rồi 60000 để mô tả cùng 60 giây: đó là cộng trùng. Gửi hai đoạn 30000 với hai eventId khác nhau; retry một đoạn giữ nguyên eventId/payload. Server không bắt buộc HISTORY phải tồn tại trước TIME vì hai loại có switch độc lập và request có thể tới lệch thứ tự. Nhóm thời lượng theo subject/type/viewId/target, tổng hợp sum các đoạn đã commit duy nhất.

### Một lần tìm kiếm

Chỉ gọi sau thao tác tìm kiếm chủ động đã được ứng dụng xử lý, không theo mỗi lần gõ và không khi API gợi ý chạy nền:

```json
{
  "eventId": "8048c09c-4c68-4354-a382-2d63038dde2e",
  "type": "SEARCH_HISTORY",
  "searchText": "vintage playing cards"
}
```

### Quy ước đo thời lượng dễ kiểm soát

Client adapter đếm khi trang visible, có focus và không idle quá 60 giây không tương tác; tạm dừng khi hidden/mất focus hoặc vượt ngưỡng idle. Dùng đồng hồ đơn điệu để tính delta, gửi đoạn khoảng 30 giây; khi rời trang gửi phần còn lại nếu còn khả năng gửi request hợp lệ. Nếu mất kết nối hoặc đóng tab đột ngột có thể mất đoạn cuối; không suy diễn phần thiếu từ thời gian giữa hai request server.

Đây là preset client được thiết kế, không phải backend tự suy ra visibility/focus. Không gửi heartbeat khi collection/type/consent không cho phép. Không tạo hàng đợi offline bền vững; chỉ retry ngắn có giới hạn trong bộ nhớ và bỏ khi rút consent/đăng xuất/đổi tài khoản. Không gán buffer của tài khoản trước cho session mới. Nếu dùng cơ chế gửi khi đóng trang, phải giữ được session/CSRF; không hạ CSRF để phục vụ beacon.

Thời lượng là ước lượng do client báo, có thể thiếu hoặc bị sửa. Nhiều tab/thiết bị có thể cộng chồng; thiết kế tối thiểu không khử giao nhau toàn tài khoản. Đặt tên metric là recordedActiveMs, không khẳng định thời gian hiện diện chính xác, không dùng cho thanh toán, chống gian lận hoặc bằng chứng giao dịch.

## Lưu và đọc dữ liệu

Alias database là `activity`, engine SQLite, tách khỏi `default` PostgreSQL và database Saleor. Dùng Django ORM/router cho activity, không tự viết một framework SQL khác. Router phải giới hạn cả read/write và migration: chỉ bảng activity/migration metadata của alias được tạo trong file riêng; không migrate auth/accounts/catalog sang SQLite và không tạo bảng event ở default.

Bốn bảng nằm trong alias activity (ngoài django_migrations):

| Bảng ORM | Dữ liệu chính | Ràng buộc / mục đích |
|---|---|---|
| ActivityNamespace | id=1, value UUID | Namespace duy nhất của file; không tự ghi đè khi mismatch |
| ActivityPreference | subjectId, consent, scope, updatedAt | Một lựa chọn/user; consentScope là phiên bản phạm vi công bố, không phải tùy chọn từ event |
| ActivityEvent | subjectId, eventId, type, fingerprint, viewId?, targetId?, pageKey?, searchText?, durationMs?, occurredAt, receivedAt | Unique(subjectId, eventId); các cột optional chỉ null khi không áp dụng type |
| ActivityQuota | subjectId, minute, count | Ngân sách ghi trong SQLite; dọn cửa sổ hết hạn, không tạo lịch sử hành vi thứ hai |

subjectId là khóa SHA-256 do server suy ra từ namespace, account ID và dateJoined UTC (server-owned), **không phải ForeignKey xuyên database**. DateJoined phân biệt account mới khi numeric ID được tái sử dụng; hash không phải mã hóa hay ẩn danh. Client không được chọn khóa này. Không join hoặc cascade tự động sang accounts. Identity/role không được sao chép thành hồ sơ người dùng trong SQLite. Dữ liệu namespace và schema metadata gắn với file; khi bootstrap file phải khớp namespace cấu hình, mismatch bị từ chối thay vì tự đọc file của bộ identity khác.

Index theo (subjectId, receivedAt, id) để đọc lịch sử; filter type dùng ORM, không tạo search engine riêng. Aggregate đọc trực tiếp SUM/COUNT trên dữ liệu còn hạn, không thêm kho tổng hợp, data warehouse hay bản sao metric trong PostgreSQL ở thiết kế này.

POST xử lý đồng bộ: xác thực → parse JSON có giới hạn → gate cấu hình/type và validate → transaction SQLite kiểm tra consent/scope, dedupe và quota → insert → commit → response. Dedupe cùng eventId và cùng nội dung chuẩn hóa trả cùng row; khác nội dung trả CONFLICT. Đồng thời cùng eventId phải bị unique constraint bảo vệ. So sánh retry dựa trên payload client đã chuẩn hóa, không so receivedAt hoặc timestamp do server tự điền; kiểm tra cửa sổ occurredAt áp cho event mới, không làm retry một event đã lưu trở thành event khác chỉ vì thời gian hiện tại thay đổi. Consent, quota và event cùng file để transaction có thể quyết định ghi/xóa nhất quán; xác thực account ở database chính không phải distributed transaction với SQLite.

| Kết quả POST | HTTP / payload minh họa |
|---|---|
| Đã commit event mới | 201; stored=true, created=true, eventId và receivedAt do server xác nhận |
| Retry cùng payload còn trong retention | 200; stored=true, created=false; không tăng quota/count |
| Gate tắt, chưa consent, validation/quota fail hoặc storage fail | HTTP lỗi; stored=false, error.code; không giả success |

Không dùng 202 để nói đã lưu khi mới nhận vào bộ nhớ. Nếu mất response sau commit, client không biết kết quả: retry cùng eventId; không tạo ID mới để đoán. Retry khi global/type/role đã tắt vẫn bị từ chối, không bypass gate bằng eventId cũ. Dedupe chỉ đảm bảo trong retention; sau khi bản ghi bị xóa không hứa nhận diện lại event cũ.

GET thống kê chỉ đếm bản ghi đã nhận, trả khoảng truy vấn UTC, các metric theo type, đơn vị count/ms và coverage=RECORDED_EVENTS_ONLY. Tắt type không xóa lịch sử loại đó; nếu gate xem cho phép thì vẫn đọc dữ liệu cũ còn hạn. Khi chưa có nguồn collector hoạt động/chưa từng có dữ liệu, trả ACTIVITY_DATA_UNAVAILABLE và metrics=null, không trả bộ đếm 0 giả. Với nguồn đã có dữ liệu, khoảng không có bản ghi có thể có recordedCount=0; điều này chỉ có nghĩa không có event lưu trong khoảng, không chứng minh người dùng không hoạt động. Không cộng thời lượng các loại chồng nhau thành một total duy nhất.

## SQLite, vận hành và vòng đời dữ liệu

File nằm trong volume Docker riêng `cxtra-activity`, chỉ mount vào container API và worker bảo trì activity trên cùng host. Không đặt trong source, image, web root, thư mục media công khai hoặc thư mục test SQLite. Không nhận path từ API. File cùng journal phụ trợ là runtime private, không commit hoặc đưa vào ZIP source.

Chọn một instance API trên một host cho mức khởi đầu; transaction ngắn, không giữ write transaction trong lúc gọi network. SQLite vẫn chỉ có một writer tại một thời điểm, có thể trả busy; không tuyên bố WAL biến SQLite thành database nhiều writer độc lập. Không dùng file WAL qua NFS hoặc chia file cho container trên nhiều host. Nếu tải vượt khả năng này, đo đạc và đổi thiết kế có chủ đích thay vì thêm broker/replica tự phát.

Bản triển khai dùng SQLite **DELETE rollback journal**, không bật WAL. Django transaction_mode=IMMEDIATE và busy timeout hữu hạn bảo vệ ghi/consent/quota giữa các worker trên cùng host; đọc ORM không giữ write transaction. Không mở rộng thành nhiều host hoặc tự chuyển journal mode. Busy/disk/schema/permission lỗi trả storage error, không ghi tạm sang PostgreSQL. Client không để lỗi activity làm thất bại nghiệp vụ xem/tìm kiếm chính; cũng không biến lỗi đó thành stored=true.

Retention dựa trên receivedAt, mặc định 30 ngày; query luôn lọc hết hạn, kể cả trước khi dọn vật lý. Task apps.core.tasks.prune_activity_history chạy qua beat lúc 03:45 UTC mỗi ngày, queue cxtra, trong worker cùng host được mount volume activity. Task xóa event quá hạn và quota hết cửa sổ theo batch 500. Không chèn việc dọn/ghi event vào request nghiệp vụ khác. Có thể dọn đồng bộ bằng `devctl activity-prune`. Tắt cổng ghi không tắt maintenance; worker/beat dừng thì query vẫn lọc hết hạn nhưng bytes chờ được dọn.

Rút consent chặn event mới nhưng không tự xóa lịch sử. DELETE history/me rút consent và xóa event trong cùng transaction; consent=false được giữ để retry ingest không tự bật lại. Server kiểm tra consent bên trong transaction ghi, nên request tới sau thao tác xóa phải bị chặn cho đến khi người dùng đồng ý lại. Không xóa tài khoản, đơn hàng hoặc dữ liệu chính khi xóa activity. Counter chống lạm dụng của phút hiện tại không reset bởi DELETE/consent toggle để tránh vượt quota; nó không chứa nội dung event và được dọn khi cửa sổ hết hạn.

Backup SQLite bằng cơ chế backup phù hợp hoặc dừng writer/đóng database đúng cách trước khi copy; không copy riêng file .sqlite3 đang ghi mà bỏ WAL. Backup cũng chứa search history và cần vòng đời/private access tương ứng; xóa event trong database sống không tự xóa backup. Không hứa transaction backup/restore chung giữa hai database.

devctl db-clear --yes dừng stack, khởi tạo/kiểm tra activity rồi reset mọi event/consent/quota trước khi reset database chính; nếu activity reset lỗi thì dừng trước reset database chính. Namespace installation được giữ, subject còn gắn với dateJoined để tránh numeric ID reuse. devctl destroy --yes xóa volume activity và backend/.activity mặc định cùng runtime project. Path tùy chỉnh ngoài project không bị script xóa tùy ý. Khi restore, giữ identity/namespace/file phù hợp; namespace khớp không chứng minh các backup thuộc cùng thời điểm. Không dùng destroy để bật tính năng.

Không log request body, searchText, raw URL hoặc ID session; response lịch sử/thống kê/config cá nhân dùng private,no-store. API thống kê không ghi activity khi được mở. Log HTTP vận hành hạ tầng không phải event history của module này.

## Mã lỗi và cách xử lý

Mã lỗi nằm trong apps/core/errors.py. Route gốc /api/activity/ giữ HTTP 501 để client cũ không nhầm payload placeholder là event; chỉ POST /api/activity/events/ ghi theo contract mới.

| HTTP / code | Ý nghĩa | Client xử lý |
|---|---|---|
| 401 AUTH_REQUIRED | Không có session active | Dừng gửi; không chuyển buffer sang tài khoản khác |
| 403 CSRF_FAILED | Request ghi không có proof CSRF hợp lệ | Lấy lại CSRF theo API guide, không bỏ bảo vệ |
| 403 FEATURE_DISABLED | Cổng ghi hoặc cổng xem tương ứng tắt | Dừng chức năng tương ứng |
| 403 AUTH_FORBIDDEN | Role không trong allowlist tương ứng | Không gửi lại với role/userId tự khai |
| 403 ACTIVITY_TYPE_DISABLED | Loại event bị tắt | Không tự đổi type để gửi thay |
| 403 ACTIVITY_CONSENT_REQUIRED | Chưa đồng ý/phạm vi consent không còn phù hợp | Chỉ xin đồng ý bằng luồng rõ ràng, không tự bật consent |
| 400 VALIDATION_INVALID / PARAMETER_UNKNOWN | Sai field/type/giới hạn hoặc field không áp dụng | Sửa payload theo type |
| 409 CONFLICT | eventId đã có nhưng payload khác | Không tạo ID mới để che lỗi retry |
| 429 RATE_LIMITED | Hết ngân sách ghi | Chờ theo Retry-After; retry có giới hạn và giữ eventId |
| 503 ACTIVITY_STORAGE_BUSY | SQLite bận quá timeout | Retry ngắn có giới hạn, không chặn nghiệp vụ chính |
| 503 ACTIVITY_STORAGE_UNAVAILABLE | File/disk/schema không khả dụng | Báo lỗi riêng; không fallback PostgreSQL |
| 409 ACTIVITY_DATA_UNAVAILABLE | Chưa có nguồn/dữ liệu thống kê khả dụng | metrics=null, hiển thị unavailable |

Response lỗi có stored=false cho ghi và issue gồm code, severity=ERROR, message, field nullable, params và requestId theo quy ước nền tảng. Không trả đường dẫn file, SQL, search text đã nhận, stack trace hoặc credential. Client phải kiểm tra cả HTTP status và payload, không coi HTTP response nhận được là đã ghi event.

## Giới hạn và nguồn tham chiếu

Code và kiểm thử nằm trong apps/activity. Timer/focus/idle và retry client là hướng dẫn tích hợp, không có tracker hoặc SDK frontend tự chạy. Event từ client có thể thiếu/không trung thực; không dùng làm chứng cứ tính phí. Các ràng buộc same-host, privacy, backup và quyền truy cập file cần giữ khi deploy; xem TESTING cho loại kiểm thử được sử dụng. Không suy ra đã kiểm chứng deployment thực chỉ từ việc có endpoint.

Nguồn nền tảng: [Django 5.2 multiple databases](https://docs.djangoproject.com/en/5.2/topics/db/multi-db/), [SQLite WAL](https://www.sqlite.org/wal.html). Django router/migration không tự cung cấp ForeignKey xuyên database; giới hạn single-writer/file của SQLite là ràng buộc để giữ triển khai ban đầu ở một host, không phải yêu cầu xây hệ thống phân tán.

## Thử bằng HTTP khi chưa có client tích hợp

1. GET /auth/csrf/ để lấy cookie và csrfToken; đăng nhập qua GraphQL login(identifier,password) với cùng cookie jar theo [API_GUIDE](../API_GUIDE.md). Sau login lấy lại CSRF vì secret có thể rotate.
2. GET /api/activity/config/, hiển thị mục đích và enabledTypes cho người dùng; lấy consentScope.
3. PATCH preferences/me với collectionConsent=true và consentScope vừa hiển thị. Giữ cookie + header X-CSRFToken cho mọi request thay đổi dữ liệu.
4. POST events, GET history/statistics. Không cần catalog có targetId tương ứng để kiểm thử luồng lưu độc lập.

```bash
# API_URL is the backend API origin from devctl urls; cookies.txt contains an authenticated session.
curl -b cookies.txt "$API_URL/api/activity/config/"
curl -X PATCH -b cookies.txt "$API_URL/api/activity/preferences/me/" \
  -H 'Content-Type: application/json' -H "X-CSRFToken: $CSRF_TOKEN" \
  --data '{"collectionConsent":true,"consentScope":"<scope-from-config>"}'
curl -b cookies.txt "$API_URL/api/activity/events/" \
  -H 'Content-Type: application/json' -H "X-CSRFToken: $CSRF_TOKEN" \
  --data '{"eventId":"8048c09c-4c68-4354-a382-2d63038dde2e","type":"SEARCH_HISTORY","searchText":"vintage playing cards"}'
curl -b cookies.txt "$API_URL/api/activity/history/me/?first=20"
curl -b cookies.txt "$API_URL/api/activity/statistics/me/?type=SEARCH_HISTORY"
```

Cookie jar là credential phiên, không commit/share. Dùng eventId mới cho hành động mới; giữ ID/payload khi retry. Nếu đang dùng PowerShell, gọi curl.exe hoặc HTTP client tương ứng và giữ cùng nguyên tắc cookie/CSRF.

## Lệnh storage

Compose activity-init chạy `python manage.py activity_storage init` trước API/worker; lệnh chỉ chạy migration target activity trên alias activity, không migrate bảng activity sang default. Lỗi file/SQLite hiển thị mã như EACCES hoặc SQLITE_CANTOPEN, không in payload exception. Trên host direct: cài env hợp lệ và chạy cùng command trước khi nhận request. Namespace mismatch hoặc file chứa bảng lạ bị từ chối; không tự sửa hoặc reset file.

`devctl backup` giữ các PostgreSQL dump và thêm snapshot `activity-<stamp>.sqlite3` bằng SQLite backup API qua container API. Đây là backup tuần tự, không transaction/snapshot toàn hệ thống; cần một cửa sổ dừng writers và bộ backup phù hợp khi muốn restore identity/activity nhất quán. Không chép file sống bằng cp để thay cho backup API. Bản backup riêng chứa cả consent, search text và event; giới hạn quyền truy cập và retention tương ứng.

Lệnh native `python manage.py activity_storage reset --yes` xóa toàn bộ event/consent/quota, giữ namespace. Chỉ dùng khi đã dừng API writers; không phải endpoint người dùng. `activity_storage backup --output <new-file>` từ chối ghi đè file có sẵn; `activity_storage prune` dọn theo retention. File runtime không được đưa vào source ZIP.

## GraphQL và trang thống kê

`myActivityAccess` trả quyền đọc theo global flag/role, collectionEnabled phản ánh cổng ghi, statisticsAvailable phản ánh có event còn hạn của chủ session. `myActivityStatistics` dùng cùng SQLite/metric với REST; searchCount/productViewCount/productViewSeconds nullable khi loại tương ứng chưa có dữ liệu; interactionCount giữ null vì không có generic interaction type. Lỗi trả ok=false, metrics=null. `/activity/` dùng session/login backend hiện có và hiển thị metric đã ghi; không tự thu thập event hoặc xin consent ngầm. Để quản lý consent/xóa, dùng các endpoint privacy nêu trên; không có frontend tracker trong trang này.


[🧭 Điều hướng](../../NAVIGATION.md)

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Private identity evidence images

Ảnh bằng chứng bổ sung cho quy trình [IDENTITY_REVIEW](IDENTITY_REVIEW.md). Owner chủ động tải ảnh FRONT/BACK
vào hồ sơ đã gửi, admin có quyền xem riêng đọc ảnh trong hệ thống rồi ghi quyết định thủ công.
Không có OCR, nhận diện khuôn mặt, selfie/liveness, tra cứu cơ quan cấp hoặc nhà cung cấp eKYC.
`officialIdentityVerified=false` ở mọi trạng thái; ảnh hợp lệ về định dạng không chứng minh tài liệu/danh tính thật.
Không đổi email/phone verification, role, session, seller status hoặc tự ghi activity/gửi thông báo bên ngoài.

Tạo hồ sơ bằng tên/quốc gia/UUID tham chiếu như trước; ảnh là bổ sung tùy chọn. UUID external reference
không có ảnh vẫn dùng quy trình đối chiếu qua kênh riêng. Không fetch URL/path hoặc đọc nội dung từ UUID.
Không nhận trường số giấy tờ riêng. Ảnh có thể chứa thông tin giấy tờ; chỉ gửi nội dung cần thiết cho hồ sơ
và operator phải quản lý quyền DB/backup tương ứng. Ảnh không được xuất bản trong public product/account API.

## Quyền và thứ tự thao tác

1. Owner gửi `submitMyIdentity` với consent=true và UUID bằng chứng, nhận id/revision 0.
2. Khi hồ sơ PENDING, owner gọi `uploadMyIdentityEvidence` với consent=true cho ảnh FRONT và/hoặc BACK.
3. Mỗi ảnh thành công tăng revision một lần, append event EVIDENCE_ADDED; client dùng revision mới cho ảnh tiếp theo.
4. Admin có `accounts.view_identity_submissions` đọc chi tiết và URL ảnh; quyết định vẫn cần
   `accounts.review_identity_submissions`, expectedRevision hiện tại và evidenceChecked=true nếu APPROVED.

Owner không upload vào hồ sơ khác, kể cả admin/superuser. Đọc ảnh cho phép đúng owner đang hoạt động,
hoặc role ADMIN đang hoạt động có `accounts.view_identity_submissions`. Staff, view contacts/accounts
hoặc review-only permission không cấp quyền tải bytes. Reviewer chỉ có quyền ghi quyết định không được
xem ảnh qua HTTP; URL trong metadata không phải capability hoặc token cấp quyền. Cấm tự duyệt vẫn theo
IDENTITY_REVIEW. Vai trò/phân quyền được kiểm lại trên mỗi lần GET/HEAD, không chỉ lúc tạo URL.

## Input và output

```graphql
mutation UploadEvidence($id: UUID!, $nonce: UUID!, $revision: Int!, $image: String!) {
  uploadMyIdentityEvidence(
    id: $id clientReference: $nonce expectedRevision: $revision
    kind: "FRONT" imageBase64: $image consent: true
  ) {
    ok changed submissionRevision
    image { id evidenceReference kind size createdRevision createdAt url }
    errors { code field message }
  }
}
```

| Input | Kiểu | req/opt/def | Quy tắc |
|---|---|---|---|
| id | UUID! | req, không mặc định/null | IdentitySubmission của session owner |
| clientReference | UUID! | req, không mặc định/null | UUID mới cho ảnh mới; retry dùng lại nguyên payload |
| expectedRevision | Int! | req, không mặc định/null | >=0, revision hồ sơ hiện tại khi thao tác mới |
| kind | String! | req, không mặc định/null | FRONT hoặc BACK; một ảnh mỗi kind/reference trong hồ sơ |
| imageBase64 | String! | req, không mặc định/null | Raw base64 strict của JPEG/PNG một frame, không data URL/path/URL |
| consent | Boolean! | req, không mặc định/null | Phải true, chấp nhận lưu ảnh đến hạn của hồ sơ, kể cả retry |

Field lạ bị GraphQL từ chối. Không truyền owner, evidenceReference, expiry, revision mới, MIME, tên file
hoặc URL lưu; server lấy evidenceReference hiện tại và giới hạn policy. Không hỗ trợ patch/xóa/thay bytes
của một ảnh đã gắn. Muốn cung cấp ảnh khác sau yêu cầu bổ sung, dùng UUID evidenceReference mới khi resubmit.

Mutation trả `ok`, `changed`, `image` nullable khi lỗi, `submissionRevision` nullable khi lỗi và
`errors[{code,severity,field,message,params}]`. Thay vì số lượt upload, submissionRevision là phiên bản hồ sơ
hiện tại; retry ảnh cũ sau một cập nhật khác có thể trả revision hiện tại cùng metadata ảnh cũ.

| Metadata ảnh | Kiểu / nullable | Ý nghĩa |
|---|---|---|
| id | ID! | ID local, không là đường dẫn file |
| evidenceReference | UUID! | Reference bằng chứng tại lần gắn ảnh |
| kind | String! | FRONT/BACK |
| size | Int! | Số byte JPEG đã chuẩn hóa |
| createdRevision | Int! | Revision đã commit ảnh và event, không đổi |
| createdAt | DateTime! | Thời gian server lưu, không chứng minh thời gian chụp |
| url | String! | Relative URL HTTP có kiểm tra auth, không URL public/static/signed capability |

Chi tiết `myIdentitySubmission`/`adminIdentitySubmission` có `evidenceImages` chỉ cho reference hiện tại,
createdRevision <= revision đang chiếu. Mỗi event có evidenceImages tương ứng reference và revision của
chính event. Event SUBMITTED revision 0 không tự nhận ảnh upload ở revision 1; không đưa ảnh mới vào
một phiên bản đã được xem trước. List hồ sơ trả evidenceImages=null như các trường chi tiết khác.
Không trả base64/blob/hash/nonce qua metadata, không copy bytes vào event hoặc list query.

## Tính bất biến và quyết định

Upload mới chỉ ở PENDING và chưa đạt maxUpdates của identity_review. Cả submit và resubmit vẫn dùng
state machine cũ; upload không tự resubmit, không tự APPROVED hoặc thay metadata khai báo.
FRONT/BACK gắn với (submission, evidenceReference); mỗi kind chỉ có một ảnh, không ghi đè.

Khi bất kỳ quyết định APPROVED/REJECTED/NEEDS_INFO đã tham chiếu một evidenceReference, reference đó
bị khóa đối với ảnh mới trong hồ sơ. Owner không thể resubmit cùng UUID rồi bổ sung BACK hoặc đổi FRONT
để khiến bằng chứng đã duyệt có thêm nội dung. Với NEEDS_INFO, owner resubmit bằng UUID mới, nhận
PENDING rồi upload ảnh mới trước quyết định tiếp. Ảnh cũ vẫn thuộc version cũ và còn đọc được theo quyền
cho đến expiresAt của hồ sơ. Reference reuse không tự lấy ảnh từ hồ sơ hoặc owner khác.

Thêm ảnh khóa owner User rồi Submission, kiểm lại expiry/state/revision/quota sau decode; cùng thứ tự
với submit, owner transition và cleanup. Reviewer khóa các User theo PK rồi Submission. Nếu owner thêm
ảnh sau khi admin đã đọc revision cũ, quyết định cũ trả CONFLICT; nếu reviewer đã quyết định trước, upload
mới bị từ chối. Revision/photo/blob/event commit chung; lỗi blob hoặc audit rollback toàn bộ thao tác.
SQLite tests không xác nhận row-lock races/deadlock PostgreSQL thật.

Nonce upload dùng chung namespace event với các command identity trong cùng hồ sơ. Fingerprint ràng
buộc actor, action, kind, normalized content digest và expectedRevision ban đầu. Retry đúng trả ảnh đã lưu,
changed=false trước state/revision/upload gate check; không ghi lại ảnh, gia hạn hoặc hồi sinh reference.
Đổi kind/bytes/revision hoặc dùng nonce của submit/review trả CONFLICT. Nonce submit/reference-only và
fingerprint cũ không đổi, không cần viết lại lịch sử hiện có. Ảnh đã mất metadata nguồn có thể normalize
thành cùng bytes và được coi là cùng payload; pinned image encoder quyết định JPEG digest.

## Chuẩn hóa và HTTP riêng tư

Bộ giải mã giới hạn input bytes, pixels trước khi load, số frame và output bytes. Chỉ JPEG/PNG một frame;
GIF/animation/SVG hoặc dữ liệu không giải mã được bị từ chối. Áp EXIF orientation trước resize, alpha thành
nền trắng, chuyển RGB và tạo JPEG sạch không giữ EXIF/GPS/ICC/text chunks/tên file. Không lưu raw ảnh
nguồn. Ảnh có thể bị resize/lossy; không gọi ảnh normalized là tài liệu gốc hoặc bằng chứng pháp lý đã xác minh.

HTTP `GET/HEAD /api/accounts/identity-images/<id>/` kiểm auth và expiresAt trong cùng truy vấn lấy bytes.
Không có đường dẫn media/static để bypass. Anonymous, foreign owner, thiếu role/permission, feature
identity_review tắt, account inactive, ID không tồn tại hoặc hồ sơ hết hạn đều nhận 404 không kèm ảnh.
GET thành công là image/jpeg; HEAD không có body nhưng Content-Length là độ dài JPEG thật.
Method khác GET/HEAD trả 405 với Allow; CSRF middleware vẫn có thể chặn POST trước handler.

Header: `Cache-Control: private, no-store`, `X-Content-Type-Options: nosniff`,
`Content-Security-Policy: default-src 'none'; sandbox`. Không trả app token hoặc URL từ nguồn ngoài.
Không hứa thu hồi bản đã tải hoặc ảnh chụp màn hình hợp lệ của người đã được quyền xem.

## Policy và retention

Các biến đi qua `.env.template` → `config/modules/identity_images.toml` → validated policy.
Cập nhật source rồi chạy init/up để thêm env keys/migration mà giữ env/data hiện có.
`publicConfig.identityImages` trả giới hạn và uploadsEnabled; upload còn cần identity_review.enabled.

| Biến | Mặc định | Giới hạn |
|---|---|---|
| POLICY_IDENTITY_IMAGES_UPLOADS_ENABLED | false | true/false, chỉ upload mới |
| POLICY_IDENTITY_IMAGES_MAX_IMAGES | 20 | 1–100 ảnh/hồ sơ qua mọi reference/version |
| POLICY_IDENTITY_IMAGES_SUBMISSION_MAX_BYTES | 4194304 | 1–16777216 byte/hồ sơ, >= imageMaxBytes |
| POLICY_IDENTITY_IMAGES_INPUT_MAX_BYTES | 1048576 | 1–1048576 byte raw/ảnh |
| POLICY_IDENTITY_IMAGES_MAX_PIXELS | 16000000 | 1–16000000 pixel/ảnh |
| POLICY_IDENTITY_IMAGES_MAX_SIDE | 1600 | 64–1600 pixel chiều dài nhất sau resize |
| POLICY_IDENTITY_IMAGES_MAX_BYTES | 524288 | 1–524288 byte JPEG/ảnh |

Quota bao gồm ảnh reference cũ, không giải phóng bằng resubmit. Upload cũng tiêu một maxUpdates của
identity_review; rút hồ sơ vẫn được phép ở update cap. Tổng lưu owner còn bị chặn bởi quota hồ sơ retained
của identity_review. Không có ảnh draft không gắn hồ sơ, không tạo blob trước khi có owner submission.
Tắt uploads_enabled vẫn đọc ảnh/retry đã commit được nếu identity_review vẫn bật; tắt identity_review
chặn đọc/ghi owner/admin, nhưng không ngừng lệnh dọn retention.

Ảnh kế thừa **expiresAt cố định của hồ sơ**, không có TTL riêng, không gia hạn khi upload/resubmit/duyệt.
Rút hồ sơ không xóa ảnh ngay; giữ audit đến hạn chung. Mọi trạng thái, kể cả pending, bị chặn HTTP/API
khi hết hạn, trước cả cleanup vật lý. Lệnh sẵn có xóa hồ sơ, event, ảnh metadata và bytes theo cascade:

```bash
python manage.py prune_identity_submissions
```

Lệnh dọn bounded batch theo policy identity_review; không thêm scheduler hoặc command ảnh riêng.
Bytes lưu bảng riêng, không đọc vào list metadata, không mã hóa riêng từng field. Operator quản lý quyền
DB, dung lượng, backup/restore và thời hạn bản sao; cleanup không tự xóa ảnh ở kênh external reference
hoặc các bản backup. Tăng scale cần thiết kế kho object private và auth/retention tương đương, không đổi
thành URL public chỉ để giảm tải database.

## Lỗi

| Code | Ý nghĩa |
|---|---|
| AUTH_REQUIRED / NOT_FOUND | Chưa đăng nhập/inactive hoặc hồ sơ không thuộc owner; không có admin upload bypass |
| FEATURE_DISABLED | identity_review tắt hoặc upload mới chưa bật |
| VALIDATION_REQUIRED | Chưa đồng ý lưu ảnh (consent phải true) |
| VALIDATION_INVALID | UUID/kind/revision/imageBase64, format/bytes/pixels/output không hợp lệ |
| IDENTITY_STATE | Hồ sơ không PENDING |
| IDENTITY_EVIDENCE_FROZEN | Reference đã có quyết định hoặc kind đã có ảnh |
| IDENTITY_EVIDENCE_LIMIT | Quota số ảnh/tổng bytes đạt |
| IDENTITY_LIMIT | Đã đạt maxUpdates |
| IDENTITY_EXPIRED | Hồ sơ hết expiresAt, kể cả retry |
| CONFLICT | Nonce/action/payload hoặc revision không khớp |

HTTP không công khai mã nghiệp vụ cho các lỗi auth/resource; chỉ 404 không ảnh. Kiểm thử ở
[TESTING](../../TESTING.md). Test ảnh dùng pixel giả lập, không giấy tờ cá nhân thật; không xác nhận
chất lượng định danh, nhà cung cấp eKYC, Docker hoặc cạnh tranh khóa PostgreSQL.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

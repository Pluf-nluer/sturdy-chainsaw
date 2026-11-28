[Navigation](../../NAVIGATION.md)

# Nhắn tin riêng và tệp đính kèm

## Ai có thể liên hệ và đọc hội thoại

Customer, Seller và Admin đang đăng nhập có thể dùng hộp thư. Guest không đọc hoặc gửi tin. Một hội thoại có đúng hai tài khoản và được dùng lại khi hai người liên hệ lần nữa. Không tạo hội thoại với chính mình hoặc nhận ID tài khoản tùy ý để chọn người nhận.

Bắt đầu qua openMyConversation bằng một nguồn có thật:

| sourceKind | sourceId bắt buộc | Kiểm quyền |
|---|---|---|
| STORE | ID gian hàng công khai | Shop đang mở, không bị đình chỉ, chủ shop còn hoạt động; người nhận được lấy từ shop. |
| COMMENT | ID bình luận sản phẩm đang công khai | Kiểm bình luận và sản phẩm có thể đọc công khai; người nhận là tác giả bình luận. Ít nhất một bên có quyền Seller/Admin. |
| ORDER | ID bản ghi đơn local đã tạo | Buyer mở với seller của đơn một shop; seller có entitlement và còn sở hữu shop mở với buyer. Admin có quyền quản lý đơn không tự thành một bên hội thoại. |

Nguồn công khai không phải địa chỉ liên hệ cá nhân. API không nhận email, ownerId, userId hoặc ví đích. Tài khoản cần được kiểm lại bằng trạng thái active, mật khẩu, sessionVersion và profile hiện hành. Một Admin không phải thành viên không được đọc hội thoại, metadata hoặc file chỉ vì có role, is_staff hay superuser.

Người nhận được hiển thị bằng displayName và role. Tin có displayName/role tác giả, không có ID tài khoản, email hoặc số điện thoại. Người dùng vẫn có thể tự viết thông tin liên hệ trong nội dung; ứng dụng không được coi nội dung đó là dữ liệu tài khoản đã xác minh.

## Mở hộp thư, tìm và đánh dấu đã đọc

myConversations trả items/totalCount/hasNextPage/endId; mới có tin gần nhất được đặt trước, dùng message ID gần nhất và UUID hội thoại để phân định. first mặc định pageSize và không được vượt giới hạn server. beforeId là cursor đã ký, gắn tài khoản/bộ lọc, có hạn một giờ; gửi nguyên endId từ trang trước. Không tự tạo cursor từ UUID. Khi có tin mới, vị trí hội thoại có thể đổi; tải lại trang đầu để làm mới toàn bộ thứ tự.

search của hộp thư tìm display name người còn lại; unreadOnly lọc hội thoại có tin đến chưa đọc. myConversationMessages tìm nội dung tin còn hiển thị trong chính hội thoại, phân trang ID từ mới đến cũ; client đảo thứ tự các tin của trang khi dựng khung chat. beforeId của danh sách tin là ID tin cuối trang trước, totalCount được tính trước cursor. search là plain text tối đa 100 ký tự, không dùng lịch sử nhập của browser hoặc tự ghi telemetry.

Query không tự đánh dấu đã đọc. Client dùng setMyConversationState với READ và throughMessageId thuộc hội thoại. Mốc chỉ tăng, request cũ không làm tăng lại unread. Đọc không cấp đồng thuận, không tạo giao dịch, và không chứng minh người dùng đã xem từng tệp. Chỉ đếm tin của bên kia chưa bị gỡ sau mốc đó.

## Gửi, sửa, trích dẫn và gỡ tin

sendMyDirectMessage cần id hội thoại, body, clientReference và accountScope. body là plain text chuẩn hóa Unicode NFC, xuống dòng và trim, tối đa bodyMaxLength; có thể rỗng nếu có ít nhất một attachment hợp lệ. Không diễn giải body thành HTML. replyToId tùy chọn phải là tin chưa bị gỡ trong cùng hội thoại; không trích tin của cuộc trò chuyện khác.

changeMyDirectMessage chỉ cho tác giả sửa body hoặc DELETE tin của mình, cần expectedRevision đã xem. EDIT đặt editedAt và tăng revision, dùng nhãn Edited ở client. Không có API sửa tác giả, thời điểm gửi hoặc tệp của một tin đã gửi; muốn thay tệp thì gỡ tin và gửi một tin mới. Không giữ bản sao body cũ trong command audit. Phần trích dẫn đọc nội dung hiện hành và dấu sửa của tin gốc, không phải bản chụp nguyên văn bất biến.

DELETE xóa body khỏi bản ghi hiện hành, đặt deletedAt và vô hiệu hóa các attachment của tin. Các reply còn giữ liên kết nhưng quote.body là null, giúp người đọc hiểu tin gốc đã bị gỡ. Tin đã gỡ không sửa hoặc khôi phục bằng replay. Việc gỡ không đảm bảo xóa các bản sao người nhận đã tải hoặc dữ liệu còn trong backup; operator quản lý vòng đời backup riêng.

Gửi/sửa mới yêu cầu tính năng bật, bên kia còn được phép đăng nhập và không có chặn giữa hai người. Tin nhắn cũ vẫn đọc được, được đánh dấu đã đọc và tác giả vẫn được gỡ khi tắt chức năng gửi mới hoặc khi bị chặn. Tắt chức năng không xóa lịch sử.

## Chặn liên hệ

setMyConversationState với BLOCK/UNBLOCK thay lựa chọn của chính người gọi, cần expectedRevision hội thoại. Không mở khóa thay bên kia. Chặn dừng gửi, sửa và tải file mới từ cả hai phía, giữ lịch sử và quyền gỡ tin của tác giả. Các chặn tác giả bình luận hiện có cũng chặn việc mở đường liên hệ mới qua chat. canSend trả cùng điều kiện với server, không chỉ kiểm nút giao diện.

Chặn không khóa tài khoản, không tự gỡ bình luận và không phải một kết luận vi phạm. Gỡ chặn không khôi phục tin đã xóa hoặc file đã hết hạn. Những thông báo đã có trong hộp thư không tự biến mất. Không tự gửi thông báo cho người bị chặn.

## Cách tải và gửi ảnh, video

1. Đọc myMessagingAccess để lấy accountScope, giới hạn byte và thời gian lưu. accountScope là dấu kiểm form thuộc tài khoản đang đăng nhập, không phải token đăng nhập hoặc tham số chọn tài khoản khác. Không lưu nó như định danh công khai.
2. POST multipart vào `/api/messages/uploads/`, gồm đúng conversationId, clientReference, accountScope và một trường file. Dùng session cookie, Origin hợp lệ và CSRF token từ `/auth/csrf/`. Không gửi URL file, đường dẫn, ownerId hoặc file thứ hai. Tên file do người dùng chọn không được lưu hoặc công khai.
3. Server kiểm byte ngay khi nhận luồng, kiểm loại file thực, xử lý trong thư mục tạm riêng rồi lưu file với tên ngẫu nhiên. JSON trả attachment và recorded; các field HTTP là id/state/contentType/size/width/height/duration/expiresAt/url/createdAt. Đây mới là upload READY của chính người gửi, người còn lại chưa đọc được.
4. Có thể tải lại myPendingMessageUploads để tìm các upload READY còn hạn của mình trong hội thoại. first/pageSize và beforeId UUID cho phân trang ổn định theo UUID; không hứa thứ tự thời gian của danh sách upload này.
5. Gửi tin với attachmentIds là UUID các upload READY của mình, cùng hội thoại, chưa hết hạn. Mỗi upload chỉ thuộc một tin. Client không được coi upload thành công là tin đã gửi.
6. Khi SEND commit, file thành ATTACHED và expiresAt được chụp từ thời điểm gửi thành công cộng MESSAGE_MEDIA_RETENTION_DAYS, mặc định 14 ngày. Chỉnh sửa body không gia hạn file. Thay cấu hình chỉ ảnh hưởng lần gửi mới.
7. Nếu không dùng upload nữa, dropMyMessageUpload đánh dấu DELETED. File không còn đọc được ngay; worker dọn vật lý sau. Để bỏ file đã gửi, gỡ tin nhắn tương ứng.

Giới hạn file lấy trực tiếp MEDIA_MAX_FILE_SIZE_MB, mặc định 50 × 1024 × 1024 byte; không thêm một nguồn giới hạn thứ hai cho chat. Multipart không dùng base64 trong database hoặc GraphQL. DATA_UPLOAD_MAX_MEMORY_SIZE vẫn giới hạn các field không phải file; proxy phía trước cần cho phép file tối đa cộng phần bao multipart. Ví dụ với mức 50 MiB, đặt body limit của proxy ít nhất 51 MiB, giữ timeout theo băng thông thực tế. Không tăng trần body GraphQL chỉ để nhận file.

| Loại | Xử lý |
|---|---|
| JPEG, PNG, WebP một frame | Kiểm decode và pixel budget, áp EXIF orientation, ghép alpha trên nền trắng, xuất JPEG; bỏ metadata ảnh nguồn. Không nhận ảnh hỏng/truncated hoặc ảnh động. |
| MP4 | Một video H.264, tối đa một audio AAC; có thời lượng dương trong videoMaxSeconds và độ phân giải trong pixel budget. |
| WebM | Một video VP8/VP9, tối đa một audio Opus/Vorbis; cùng giới hạn thời gian/độ phân giải. |
| Video sau kiểm | ffprobe đọc các trường được chọn, ffmpeg remux các stream được cho phép, bỏ metadata/chapter/subtitle/data; không đổi sang một codec khác. Có timeout, giới hạn stream và output chẩn đoán; không đưa stderr/nội dung file ra thông báo. File đầu ra cũng phải trong byte budget. |
| GIF, sticker, SVG, tài liệu hoặc file thực thi | Không nhận ở endpoint này. GIF/sticker là tích hợp riêng; không tự mở upload ảnh động để thay thế. |

Đây là kiểm định dạng/codec/container và chuẩn hóa, không phải dịch vụ quét mã độc hoặc kiểm duyệt nội dung. ffmpeg/ffprobe phải có trong PATH; Dockerfile backend cài gói ffmpeg của Debian qua HTTPS và giữ kiểm chữ ký kho gói. Host chạy backend trực tiếp cần tự cài công cụ phù hợp. Thiếu công cụ trả lỗi an toàn và không lưu attachment, không giả video đã được xử lý.

## Đọc file riêng tư và thời hạn

GET hoặc HEAD `/api/messages/media/<attachment UUID>/` kiểm session và membership mỗi request. READY chỉ owner upload đọc; ATTACHED chỉ hai thành viên đọc khi còn hạn. UUID hoặc URL không tự cấp quyền. Admin ngoài cặp, file đã gỡ/hết hạn/thiếu, hoặc symlink không được trả bytes. Không publish MEDIA_ROOT qua static route hoặc CDN bỏ qua cookie/quyền.

Response có Content-Type do server xác định, Content-Length, nosniff, CSP hạn chế, tên file tải xuống do server sinh và Cache-Control private/no-store. GET hỗ trợ một byte range để phát video; range không hợp lệ trả 416. HEAD không có body. Một stream đã được cho phép và mở file không thể bị thu hồi các byte đã đọc khi trạng thái thay đổi sau đó; lần đọc mới phải qua kiểm lại.

Hạn 14 ngày chỉ áp media tin nhắn ATTACHED. READY chưa gửi có thời hạn stagingHours, mặc định 24 giờ, tránh giữ upload bỏ quên vô hạn. Khi hết hạn, URL không còn đọc được dù worker chưa chạy. Tin text, quote và audit không bị xóa chỉ vì media hết hạn. Ảnh sản phẩm/Saleor, logo gian hàng, chứng cứ grading/định danh và dữ liệu JSON nguồn có vòng đời riêng; tác vụ chat không dọn chúng.

## Lưu file, dọn và phục hồi

Database chỉ giữ owner/conversation/message, tên khóa do server sinh, checksum, MIME, size/dimensions/duration, trạng thái và các thời điểm. Không có bytes/base64 hoặc tên file gốc trong DirectAttachment. File nằm dưới MEDIA_ROOT:

- Bootstrap: `uploads/direct/<UUID ngẫu nhiên>.bin`.
- Profile fuzcake: `fuzcake/uploads/direct/<UUID ngẫu nhiên>.bin`.

MEDIA_STORAGE_ROOT tùy chọn phải là đường dẫn tuyệt đối; bỏ trống giữ thư mục media/volume hiện hành. Trong Compose, API và worker cùng dùng cxtra-media ở `/app/media`. Nếu đổi root, phải mount cùng đường dẫn bền vững cho cả hai và di chuyển dữ liệu đã đối soát trước khi đổi cấu hình. Không trỏ root vào thư mục public, dataset hoặc nơi các ứng dụng không tin cậy được ghi.

Upload ghi file tạm, chuẩn hóa, khóa lại participant/conversation và kiểm session/scope/quota trước khi publish. Khóa filesystem bao quanh rename và commit metadata; fsync file/directory trước DB commit. Insert/audit lỗi sẽ rollback record và dọn file mới. Tiến trình chết vẫn có thể để lại file; database transaction không rollback filesystem.

Task apps.core.tasks.prune_direct_media chạy mỗi 300 giây trên queue cxtra; command `python manage.py prune_direct_media` chạy một lượt từ backend đã cấu hình. Mỗi lượt xử lý tối đa cleanupBatchSize attachment đến hạn hoặc đã gỡ, vô hiệu quyền trước khi dọn vật lý và ghi purgedAt sau khi xóa thành công. Xóa lỗi để lại metadata cho lần thử sau. Không chạy command trên dữ liệu đang dùng chỉ để thử source.

Sweep file mồ côi chỉ nhận đúng tên/key do module sinh và đã đủ tuổi staging. Mỗi namespace có cursor và mốc cuối lượt riêng, kiểm tối đa một batch tên để không bỏ đói file nằm sau các file còn được tham chiếu; việc chọn batch vẫn cần duyệt tên trong directory. Thư mục xử lý có lease riêng: worker không dọn khi uploader còn giữ lease. Khóa publication ngăn sweep xóa file đã publish nhưng metadata chưa commit. Thư mục/dataset/module khác không được dọn. Tắt gửi/upload vẫn cho worker thực hiện retention.

Backup và restore cần phối hợp database cùng volume file, không chỉ database. Khi phục hồi, tạm dừng writer/cleanup, restore đúng cặp, kiểm file referenced và quyền rồi chạy lại. File thiếu phải hiển thị unavailable; không lấy một file cùng tên do client cung cấp hoặc tạo placeholder giả để báo thành công. Reverse migration từ chối hạ khi đã có hội thoại; giữ schema tương thích hoặc khôi phục backup phối hợp, không xóa lịch sử để qua guard.

## API và gửi lại sau lỗi mạng

| Operation | Input bắt buộc, tùy chọn và kết quả |
|---|---|
| myMessagingAccess | Không nhận user selector; trả accountScope, enabled/uploadsEnabled, maxFileBytes và mediaRetentionDays. |
| myConversations | first/beforeId/search/unreadOnly tùy chọn; trả trang hội thoại của caller. |
| myConversation | id UUID bắt buộc; metadata/hộp thoại của thành viên. |
| myConversationMessages | id UUID bắt buộc; first/beforeId/search tùy chọn, trả trang tin. |
| myMessageAction | clientReference UUID bắt buộc; kết quả đã commit của chính caller hoặc null nếu chưa có. Không phát lại mutation/file. |
| myPendingMessageUploads | id hội thoại UUID bắt buộc; first/beforeId tùy chọn; chỉ upload READY còn hạn của caller. |
| openMyConversation | sourceKind STORE/COMMENT/ORDER, sourceId ID, clientReference UUID, accountScope String bắt buộc. |
| sendMyDirectMessage | id UUID, body String, clientReference UUID, accountScope String bắt buộc; replyToId và attachmentIds tùy chọn. |
| changeMyDirectMessage | id tin ID, expectedRevision Int, action EDIT/DELETE, clientReference UUID, accountScope String bắt buộc; body bắt buộc khi EDIT. |
| setMyConversationState | id UUID, action READ/BLOCK/UNBLOCK, clientReference UUID, accountScope String bắt buộc; READ cần throughMessageId, BLOCK/UNBLOCK cần expectedRevision. |
| dropMyMessageUpload | id attachment UUID, clientReference UUID, accountScope String bắt buộc. |

Mutation trả ok/recorded/conversation hoặc message hoặc attachment/errors. Không tự mặc định clientReference/accountScope/consent hoặc revision. body null không hợp lệ khi gửi/sửa; DELETE không nhận body, READ không nhận expectedRevision, BLOCK/UNBLOCK không nhận throughMessageId; omitted/null attachmentIds nghĩa không có file. first omitted/null dùng pageSize; filter omitted/null nghĩa không áp bộ lọc đó. beforeId message phải là ID dương có trong giới hạn số nguyên 64 bit, không là URL/native order ID.

clientReference được gắn actor, action và nội dung. Mất phản hồi thì giữ reference, gọi myMessageAction hoặc phát lại chính request cũ khi phù hợp. Upload fingerprint lấy checksum file gốc, không đoán từ tên hoặc MIME client. Cùng UUID nhưng body/file/revision/action khác bị CONFLICT. Replay đúng trả trạng thái hiện hành, recorded=false; không gửi lại notification hoặc phục hồi nội dung đã gỡ. Khi feature/upload đã tắt, dùng query status để đọc upload cũ thay vì cố tải file lại.

Revision tin dùng cho sửa/gỡ; revision hội thoại dùng cho block/unblock. Các writer khóa hai account theo ID rồi conversation và bản ghi con; audit command, text, attachment claim và notification outbox commit chung. Một upload không thể được hai tin nhận cùng lúc. Mốc READ chỉ cập nhật khi có lệnh rõ; query không gọi collector activity.

## Cấu hình và thông báo

| POLICY_DIRECT_MESSAGING_* | Mặc định | Giới hạn |
|---|---|---|
| ENABLED, UPLOADS_ENABLED | true, true | Boolean; tắt tạo mới vẫn giữ đường đọc/gỡ/chặn và cleanup. |
| PAGE_SIZE | 20 | 1–100; giới hạn first. |
| BODY_MAX_LENGTH | 5000 | 1–10000 ký tự. |
| MESSAGES_PER_HOUR | 300 | 1–10000, theo actor và từng loại SEND/EDIT/READ/OPEN/BLOCK/UNBLOCK. |
| UPLOADS_PER_HOUR | 60 | 1–1000 upload mới; DROP có ngân sách riêng cùng mức. Replay không dùng thêm lượt. |
| MAX_ATTACHMENTS | 4 | 1–10 mỗi tin, không lặp cùng UUID. |
| MAX_LIVE_BYTES_MB | 500 | 1–100000; tổng bytes chưa purge của owner, tính cả file đã hết hạn chưa xóa vật lý. |
| STAGING_HOURS | 24 | 1–168; upload chưa gửi và tuổi tối thiểu sweep mồ côi. |
| VIDEO_MAX_SECONDS | 300 | 1–3600; tối đa mặc định 5 phút. |
| IMAGE_MAX_PIXELS | 16000000 | 1–32000000; ảnh/video width × height. |
| CLEANUP_BATCH_SIZE | 100 | 1–1000; số attachment và batch tên mỗi namespace. |
| MAX_CONVERSATIONS | 1000 | 1–10000 hội thoại của người chủ động mở mới. |

Hai profile dùng cùng module/policy. .env.template chứa backend defaults, .env.fuzcake.template có các override tùy chọn; configurator kiểm đủ trước atomic replace, giữ giá trị runtime khi không có override và không xoay secret. MEDIA_MAX_FILE_SIZE_MB và MESSAGE_MEDIA_RETENTION_DAYS thuộc cấu hình trải nghiệm dùng chung. publicConfig.directMessaging trả giới hạn và gate hiệu lực; accountScope chỉ ở owner query.

Notification có category MESSAGES và preference riêng. SEND tạo outbox trong transaction với nội dung chung New private message và link hộp thư; không đưa body, attachment URL, số điện thoại hoặc filename vào notification. Worker/fanout tôn trọng preference và không gửi ra Slack/email từ module này. Sửa, đọc, gỡ hoặc block không tự tạo notification cho bên kia.

Các lỗi dùng registry: AUTH_REQUIRED/AUTH_FORBIDDEN, NOT_FOUND, FEATURE_DISABLED, VALIDATION_REQUIRED/INVALID, CONFLICT, RATE_LIMITED, DIRECT_LIMIT, DIRECT_CONTACT_UNAVAILABLE, DIRECT_MEDIA_UNAVAILABLE, DIRECT_MESSAGE_REMOVED, PROVIDER_UNAVAILABLE và INTERNAL_ERROR. Client giữ nội dung đang nhập khi thất bại, đọc status trước khi gửi mới, và không coi HTTP 200 là business success nếu ok=false.

## Áp dụng và giới hạn chức năng

Sao lưu database/volume, dừng writer cũ, chạy init để thêm cấu hình, migrate conversations.0003 và notifications.0003 rồi chạy API/worker cùng phiên bản. Không destroy hoặc seed lại. Migration giữ nguyên bình luận sản phẩm và chặn tác giả cũ, không tạo lịch sử chat trong quá khứ. Migration notification giữ category hiện có và thêm MESSAGES; reverse guard giữ event/preference của category mới.

Các API này phục vụ backend chung, không cung cấp màn hình chat. Bộ StoreLogo, ảnh sản phẩm Saleor và private evidence vẫn theo hợp đồng riêng. Không có chat nhóm, gọi thoại/video, tìm tài khoản tùy ý, đăng nhập SSO mới hoặc tự cấp reviewer quyền vào hội thoại. Báo cáo/chia sẻ tin riêng cho người xử lý cần một quy trình đồng thuận và permission riêng; chặn không tự chia sẻ body cho Admin.

[Navigation](../../NAVIGATION.md)

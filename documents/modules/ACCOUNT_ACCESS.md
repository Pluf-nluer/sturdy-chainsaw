[Navigation](../../NAVIGATION.md)

# Xác minh email và khôi phục quyền truy cập

## Các đường dùng

Frontend mới có bốn trang bảo mật tài khoản. Liên kết nằm tại Sign in, trang sau đăng ký và ví; tài khoản đã đăng nhập có Change password. Không có email hoặc thay đổi mật khẩu chỉ vì mở một trang.

| Trang | Người dùng và kết quả |
|---|---|
| `/verify-email` | Nhập username/email/điện thoại dùng đăng nhập và mật khẩu hiện tại; yêu cầu mã gửi tới email đã lưu, rồi nhập mã để xác minh email. Không cần session trước đó và không tự đăng nhập sau xác minh. |
| `/forgot-password` | Nhập email đã đăng ký để yêu cầu mã đặt lại mật khẩu. Thông báo chung không xác nhận tài khoản có tồn tại hay mail đã được giao. |
| `/reset-password` | Nhập mã đặt lại mật khẩu, mật khẩu mới và xác nhận lại. Hoàn tất làm đăng xuất browser gọi và vô hiệu các session dùng mật khẩu cũ. Không tự xác minh email hoặc mở tài khoản bị đình chỉ. |
| `/account/security` | Cần session. Nhập mật khẩu hiện tại, mật khẩu mới và xác nhận lại; giữ session đang dùng, vô hiệu session khác và mã reset chưa dùng. |

Mã được gửi bằng email, không xuất hiện trong API response, URL, storage của browser hoặc log ứng dụng. Người dùng có thể dán mã đã nhận mà không phải gửi lại. Gửi mã mới thay thế mã chưa dùng trước đó của cùng hành động; mã xác minh và mã reset là hai mục đích riêng, không đổi chỗ cho nhau. Đổi tên đăng nhập hoặc mật khẩu đang nhập trên trang xác minh làm bỏ mã đang nhập để tránh dùng nhầm tài khoản.

Khi phản hồi xác nhận hoặc đổi mật khẩu bị mất, giao diện không gửi lại và không báo thành công. Người dùng được hướng dẫn kiểm bằng đăng nhập, với mật khẩu mới nếu vừa đổi; nếu chưa kiểm được thì yêu cầu mã reset mới hoặc liên hệ nơi vận hành. Yêu cầu gửi mã mất phản hồi được hướng dẫn kiểm hộp thư trước khi chủ động yêu cầu mã khác. Không tự gửi lại sau timeout.

## Khi nền tảng bắt buộc xác minh email

`POLICY_ACCOUNTS_REGISTRATION_EMAIL_VERIFICATION_REQUIRED=true` vẫn chặn đăng nhập của tài khoản chưa xác minh. Đường `/verify-email` giải quyết bước trước đăng nhập bằng hai bằng chứng: mật khẩu hiện tại và mã chỉ gửi đến địa chỉ đã lưu của chính tài khoản đó. Không cấp một session tạm có thể dùng các API khác để vượt điều kiện xác minh.

Khi yêu cầu xác minh email, đăng ký phải có email. Backend từ chối cấu hình đồng thời tắt nhập email và bắt xác minh email; chỉ gửi điện thoại khi đăng ký cũng bị từ chối ở field email. Xác minh email không xác minh điện thoại. `POLICY_ACCOUNTS_REGISTRATION_PHONE_VERIFICATION_REQUIRED` là điều kiện độc lập; mã OTP mô phỏng không đáp ứng điều kiện này. Không bật bắt buộc xác minh điện thoại cho người dùng thật nếu deployment chưa có đường xác minh thực được hỗ trợ.

Tài khoản đã xác minh yêu cầu gửi mã email là no-op, không gửi mail hoặc tạo proof mới. Giao diện nêu rõ có thể trở lại đăng nhập nếu đã xác minh. Tài khoản thiếu email cần đường hỗ trợ của nơi vận hành; trang này không cho đổi địa chỉ nhận mã hoặc lấy email từ client để gắn vào một tài khoản khác.

## Hợp đồng GraphQL

Mọi lệnh ở `POST /graphql/`, cần cookie jar và header CSRF theo [API_GUIDE](../API_GUIDE.md). `!` dưới đây nghĩa bắt buộc, không nhận null; chuỗi rỗng không là lựa chọn hợp lệ. Không có input role, owner selector hoặc địa chỉ nhận mail tùy ý ở lệnh xác minh.

| Lệnh | Input | Quyền và kết quả |
|---|---|---|
| `requestSignInEmailVerification` | `identifier: String!`, `password: String!` | Kiểm đúng mật khẩu và active/local/profile guard trước khi gửi mã VERIFY_EMAIL. Không tạo session. |
| `confirmSignInEmailVerification` | `identifier: String!`, `password: String!`, `token: String!` | Kiểm lại mật khẩu hiện tại, owner của mã, mục đích, contact snapshot, hạn và single-use; chỉ đặt emailVerified. Không tạo session. |
| `requestPasswordRecovery` | `email: String!` | Email đúng định dạng, tối đa 254 ký tự; trim/lowercase. Kết quả chung cho có/không tài khoản đủ điều kiện và trường hợp SMTP không khả dụng. Không trả contact/account/proof. |
| `resetPassword` | `token: String!`, `newPassword: String!` | Proof RESET_PASSWORD và tài khoản còn được phép; kiểm password policy, ghi password hash và tiêu thụ mọi proof reset chưa dùng trong transaction. |
| `changePassword` | `currentPassword: String!`, `newPassword: String!`, `expectedAccountId: ID` | Tài khoản từ session, kiểm active/local/profile guard và mật khẩu cũ. ID tùy chọn chỉ đối chiếu session, không chọn owner. Frontend mới luôn gửi ID đã đọc. |

Hai lệnh mới trả `ok`, `errors`, `warnings`, `user=null`; thành công không tự trả tài khoản hoặc secret. Reset và các yêu cầu gửi mã cũng không cần `user`. ChangePassword giữ hợp đồng trả account hiện hành nếu client chọn field đó. Field `expectedAccountId` được bỏ qua bởi client cũ thì giữ hợp đồng cũ; null hoặc omitted không thêm điều kiện đối chiếu. Frontend mới cần giá trị thực, không tự thay owner khi session đổi.

Mật khẩu theo giới hạn/preset Django và policy tài khoản, không cắt chuỗi để vừa giới hạn. Identifier được trim, phân loại email/điện thoại/username như login, giới hạn tối đa lớn hơn giữa 254 và username.max_length. Token là chuỗi opaque, tối đa lớn hơn giữa 256 và hai lần AUTH_TOKEN_BYTES; client không diễn giải nó thành ID tài khoản. Hạn được chụp lúc phát hành, thay cấu hình không kéo dài proof cũ. Default lifetime 1.800 giây, entropy 32 byte.

```graphql
mutation SendVerification($identifier: String!, $password: String!) {
  requestSignInEmailVerification(identifier: $identifier, password: $password) {
    ok errors { code field message }
  }
}

mutation ConfirmVerification($identifier: String!, $password: String!, $code: String!) {
  confirmSignInEmailVerification(identifier: $identifier, password: $password, token: $code) {
    ok errors { code field message }
  }
}
```

Giữ variables và cookie trong bộ nhớ của client; không ghi password/proof vào dòng lệnh hoặc URL chia sẻ. Các operation được sinh từ schema là tham chiếu hợp đồng, không thay việc hiển thị chính sách hoặc bước xác nhận của người dùng.

## Mã lỗi và giữ dữ liệu

| Mã | Cách xử lý |
|---|---|
| AUTH_INVALID_CREDENTIALS | Sai thông tin hoặc account không được đăng nhập; không phân biệt tài khoản không có với sai mật khẩu. |
| AUTH_FORBIDDEN khi login | Đúng credential nhưng chưa đáp ứng điều kiện xác minh; dùng đường xác minh được hỗ trợ, không tắt guard trong UI. |
| TOKEN_INVALID | Sai mã, sai mục đích/owner, quá hạn, đã dùng hoặc account/contact không còn phù hợp; yêu cầu mã mới khi cần. |
| VALIDATION_REQUIRED / VALIDATION_INVALID | Hiển thị lỗi cạnh trường liên quan, giữ dữ liệu cho phép sửa. |
| RATE_LIMITED | Chờ trước khi tiếp tục; không đổi identifier để né ngân sách IP chung. |
| PROVIDER_UNAVAILABLE khi gửi xác minh | Không xác nhận đã gửi. Proof mới và việc hủy proof cũ được rollback khi SMTP báo lỗi. |
| CONFLICT ở expectedAccountId | Session đã đổi account; không đổi mật khẩu của tài khoản mới. Mở Account và xác nhận lại trước khi tiếp tục. |

Các đường xác minh trước đăng nhập dùng chung ngân sách credential/IP với login; không tạo thêm một ngân sách brute-force độc lập. Tiêu thụ mã còn có ngân sách token/IP. Ngân sách được commit trước transaction kiểm proof, để lần sai không bị rollback mất bộ đếm. User được khóa trước proof; hai connection dùng cùng mã chỉ một lần có thể đổi mật khẩu.

Proof chỉ lưu SHA-256, purpose, owner, contact snapshot, thời điểm tạo/hết hạn/tiêu thụ. Gửi lại hoặc dùng xong giữ bản ghi đã tiêu thụ, không hồi sinh mã cũ. Đổi mật khẩu bằng mật khẩu hiện tại vô hiệu mã reset còn hiệu lực để mã đã gửi trước đó không thể ghi đè quyết định bảo mật mới. Thay mật khẩu không cấp role, activity consent, quyền Seller, trạng thái xác minh điện thoại hoặc bỏ đình chỉ.

`LocalAwareBackend` được kiểm ở cả gửi và dùng proof: account inactive, local-only Admin ngoài môi trường cho phép và Persona khi fuzcake tắt đều không vượt guard qua reset. Recovery vẫn trả thông báo chung và không gửi mail cho account bị chặn. Không bảo đảm thời gian phản hồi bằng nhau giữa trường hợp có/không account, hoặc thư đã tới chỉ vì SMTP nhận.

## Cấu hình email

Các biến dưới thuộc runtime `.env`; setup fuzcake kế thừa runtime, không đưa credential SMTP vào bundle/frontend hoặc source dữ liệu. `devctl init` thêm khóa template còn thiếu và giữ giá trị đã có. Dùng quy trình `up` để áp dụng env vào container, không chỉ restart.

| Biến | Mặc định | Cách dùng |
|---|---|---|
| EMAIL_HOST | mailpit | Host SMTP; địa chỉ phù hợp từ process backend, không phải URL hộp thư web. |
| EMAIL_PORT | 18475 | Cổng SMTP hiện hành của stack Mailpit; provider khác dùng cổng họ công bố. |
| EMAIL_HOST_USER / EMAIL_HOST_PASSWORD | Rỗng | Credential SMTP của operator; giữ riêng trong runtime env. |
| EMAIL_USE_TLS | false | true để dùng STARTTLS, thường cổng 587. |
| EMAIL_USE_SSL | false | true để dùng TLS ngay từ kết nối, thường cổng 465. Không bật cùng STARTTLS. |
| EMAIL_TIMEOUT | 10 | Timeout SMTP, giây. |
| DEFAULT_FROM_EMAIL | noreply@cxtra.local | Đổi sang sender được provider cho phép trước dùng thật; tên mặc định lịch sử chỉ dùng development. |
| AUTH_TOKEN_SECONDS | 1800 | Hạn mã, số giây dương. |
| AUTH_TOKEN_BYTES | 32 | Số byte ngẫu nhiên của proof; tối thiểu 32. |
| AUTH_RATE_LIMIT / AUTH_RATE_WINDOW | 10 / 900 giây | Ngân sách dùng chung, không nới bằng input từ client. |

TLS flags chỉ nhận true/false; hai chế độ không được cùng bật. Giữ xác minh certificate mặc định của Django/Python. Không đặt SMTP password vào biến VITE hoặc token ngân hàng. Việc cấu hình đúng không tự chứng minh DNS/sender/delivery của provider thật đã được xác nhận.

Mailpit của stack là hộp thư development. Để thử luồng, mở web UI Mailpit trong môi trường riêng, lấy nguyên mã tại dòng Confirmation code và dán vào trang tương ứng; không đăng ảnh hoặc log có mã còn dùng được. Email có tên nền tảng từ PLATFORM_NAME, nêu hành động, hạn dùng và tác dụng thay thế mã cũ. Không có native email link chứa secret nên không cần client-origin tự đoán từ request Host.

SMTP và database không có transaction chung: mail có thể được nhận trong khi DB chưa commit, hoặc response bị mất. Nếu mã nhận được không dùng được, chủ động xin mã mới sau thời gian chờ. Không vô hiệu mã cũ bằng một lần gửi mới đã rollback do lỗi SMTP. Không coi phản hồi chung của recovery là bằng chứng đã gửi hoặc đã xác minh chủ sở hữu.

## Phạm vi và kiểm thử

Các trang mới nằm trong `frontend-fuzcake-v1`; việc bổ sung chúng chưa thay launcher hoặc hoàn thành marketplace. Hướng chạy/proxy tại [LEGAL_POLICIES](LEGAL_POLICIES.md#nâng-cấp-client-và-chạy-giao-diện). Không cần migration model cho các thay đổi này. Hai mutation mới là bổ sung; đăng ký có email bắt buộc khi policy yêu cầu xác minh là ràng buộc được sửa để tránh tạo account không có đường hoàn tất.

Chạy các bài `apps.accounts.tests.test_account_access`, `test_identity`, `test_smtp_configuration`; PostgreSQL concurrency tại `test_access_concurrency`. Browser test `test_access_browser` cần `RUN_FUZCAKE_ACCESS_BROWSER=1`, Chromium/Node, cùng Mailpit riêng ở loopback SMTP 18541 và HTTP 18540. Nên dùng PostgreSQL test database cho browser nhiều HTTP thread; SQLite in-memory dùng chung connection có thể phát sinh lỗi driver khi đọc song song. Runner dùng test database, Django/Vite cổng 5179 và không được chạy với hộp thư deployment. Đường lưu ảnh có thể đổi bằng ACCESS_UI_SCREENSHOTS. SMTP provider thật, xác minh điện thoại thật và social sign-in phải được kiểm riêng, không suy từ các bài này.

[Navigation](../../NAVIGATION.md)

[Navigation](../../NAVIGATION.md)

# Danh tính tài khoản nền tảng và fuzcake account

## Tài khoản và quyền là hai phần khác nhau

Fuzcake account là tài khoản cá nhân đăng ký bằng email và mật khẩu trong triển khai dùng profile fuzcake. Customer, Seller và Admin là quyền của người đó trong nền tảng, không phải ba hệ thống danh tính khác nhau và không có role mới tên FUZCAKE. Seller/Admin tiếp tục có không gian Customer như trước.

Dữ liệu mô tả nằm trong [account-types.json](../../fuzcake-data/catalog/account-types.json); 200 [persona](../../fuzcake-data/catalog/personas.json) có account_type=fuzcake-account. Đây là mô tả source của bộ dữ liệu có giấy phép/ghi công, không là chứng cứ ai đã đăng ký, xác minh, chấp nhận điều khoản hoặc được cấp quyền. Backend không cấp quyền từ trường account_type hoặc tên miền email.

## Hành vi hiện hành

| Nội dung | Kiểu/mức | Ý nghĩa |
|---|---|---|
| User.id | ID, server cấp | Định danh nội bộ ổn định trong installation; không suy là định danh chung giữa nhiều database. |
| User.email | Email/null theo cấu hình | Fuzcake registration bắt buộc có email; giữ normalization/uniqueness và verification riêng. |
| User.role | CUSTOMER/SELLER/ADMIN, server quản lý | Đăng ký công khai luôn Customer; nâng quyền theo luồng được duyệt, không nhận role từ client. |
| publicConfig.accountLabel | String, không null | fuzcake account khi bật fuzcake; Platform account khi tắt. Chỉ là tên hiển thị. |
| publicConfig.registration.emailRequired | Boolean, không null | true nếu bật fuzcake hoặc policy yêu cầu xác minh email. Client phải đọc, server vẫn kiểm riêng. |
| Persona | Binding seed nội bộ | Chỉ bộ persona được setup tạo; đăng ký mới không tự có Persona, ví hoặc credit mở đầu. |
| Danh tính liên nền tảng | Chưa có endpoint/model runtime | Không có issuer, token hay liên kết SSO chỉ vì account có cùng tên/email. |

Fuzcake không được cấu hình tắt nhập email khi đăng ký; settings từ chối trường hợp đó. Setup fuzcake đã được xác nhận bật email field trước khi kiểm backend, giữ các yêu cầu xác minh và credential hiện có. Bootstrap giữ chính sách email/điện thoại hiện có, kể cả phone-only khi cấu hình cho phép. Một account fuzcake có username hoặc phone đã lưu vẫn có thể dùng identifier đó để đăng nhập theo các phương thức đang hỗ trợ; điều này không làm email trở thành tùy chọn khi đăng ký.

Đăng ký cần [đúng bộ điều khoản đã hiển thị](LEGAL_POLICIES.md), không tự đăng nhập hoặc xác minh liên hệ. Đường [xác minh/khôi phục](ACCOUNT_ACCESS.md) giữ active/local/profile guard và quyền riêng. Không tạo shared session hoặc chuyển dữ liệu ví/gian hàng qua nền tảng khác. Tắt profile vẫn chặn Persona theo quy tắc hiện có; nhãn account không thay đổi người sở hữu dữ liệu hoặc coi mọi User thành persona.

## Ranh giới cho việc dùng chung nhiều nền tảng

Một dịch vụ tài khoản dùng chung cần là thành phần độc lập. Marketplace nhận kết quả đăng nhập hợp lệ rồi liên kết với membership nội bộ của mình; dữ liệu đơn hàng, kho, quyền Admin, ví và consent vẫn nằm trong phạm vi nền tảng đó. Không thêm phụ thuộc vào TCG, SKU, store hoặc bộ 200 persona vào danh tính chung.

Khi triển khai adapter đăng nhập chung, dùng chuẩn có sẵn như OpenID Connect và thư viện được duy trì, thay vì tự viết cơ chế ký/xác minh token. Các yêu cầu cần giữ:

1. Operator cấu hình issuer tin cậy và từng application riêng. Callback phải khớp chính xác; không dùng redirect tùy ý từ request hoặc wildcard cho nhiều origin.
2. Luồng authorization code có PKCE, state và nonce đúng session; kiểm chữ ký, issuer, audience, thời hạn và các claim bắt buộc của giao thức. Discovery/JWKS chỉ từ nguồn operator tin cậy, không tự lấy URL trong token chưa xác minh.
3. Danh tính bên ngoài được gắn bằng cặp issuer/subject. Email và display name có thể thay đổi, không làm chuyển owner hoặc nối hai tài khoản. Không lấy User.id từ database khác rồi coi là cùng một người.
4. Người dùng chủ động chọn liên kết tài khoản đang có và chứng minh quyền sở hữu. Không tự link chỉ vì email trùng hoặc provider khai báo email_verified. Account conflict cần đường xử lý rõ và không chiếm tài khoản đã có.
5. Mỗi nền tảng giữ membership/role/permission/consent riêng. Đăng nhập thành công không nhận quyền Seller/Admin từ nền tảng khác, không cấp ví/credit và không thay người sở hữu đơn hàng hoặc gian hàng.
6. Session cookie được giữ theo origin và policy riêng; không chia sẻ password hoặc cookie giữa các website. Token/refresh/revoke/logout và mất quyền ở một nền tảng cần được mô tả đúng phạm vi, không hứa đăng xuất toàn bộ chỉ vì một cookie đã bị xóa.
7. Migration liên kết phải giữ ID, quyền sở hữu, lịch sử và bằng chứng đồng ý. Không tự đổi account có sẵn thành danh tính chung hoặc tự công bố dữ liệu sang dịch vụ tài khoản mới.

Các điều trên là ranh giới thiết kế cho adapter, không phải danh sách tính năng SSO đã hoạt động. Source hiện tại chưa có nút đăng nhập provider, OAuth client, issuer hoặc `.env` key có thể bật SSO. Việc bổ sung chúng phải có triển khai, cấu hình và kiểm chứng riêng. [Bộ dữ liệu tái sử dụng](../../fuzcake-data/ACCOUNT_TYPES.md) ghi cùng cách hiểu để dự án khác không nhầm mô tả thương hiệu thành quyền truy cập.

[Navigation](../../NAVIGATION.md)

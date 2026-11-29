[Điều hướng tài liệu](../NAVIGATION.md)

# Cấu hình runtime và builtin setup

## Hai file có mục đích riêng

.env được nạp cho stack runtime: project name, cổng, database/cache, secret, Saleor endpoint/token, session/CSRF/tunnel và policy. .env.fuzcake chỉ được setup jobs nạp: customer/seller/platform admin, native staff Saleor và ba app token riêng. Template là .env.template và .env.fuzcake.template. Không có active local-only credential file.

`devctl init` tạo khóa thiếu bằng giá trị độc lập và giữ giá trị có sẵn. `builtin-setup` in cảnh báo/giấy phép trước init và chỉ chạy sau xác nhận. Không dùng init để xoay mật khẩu của database đã tồn tại. Password account có sẵn phải khớp database; setup không tự reset.

Bootstrap và fuzcake không có hai backend riêng. Runtime đọc cùng .env; setup fuzcake chỉ chuyển các lựa chọn profile được hỗ trợ sang runtime sau xác nhận. Bootstrap trên project đã cấu hình không tự tắt fuzcake, xóa dữ liệu hoặc bật/tắt policy; một bootstrap mới không seed dữ liệu fuzcake. Không chạy các lệnh setup/destroy hoặc sửa env đồng thời.

Configurator đọc đầy đủ .env và .env.fuzcake, từ chối file thiếu/sai định dạng/key trùng trước khi thay runtime. Các workflow defaults, hướng dẫn còn trống và lựa chọn fuzcake được ghi trong một lần thay file atomic; nếu thao tác thay file lỗi, bản runtime trước vẫn giữ nguyên. Cách này bảo vệ file cấu hình, không biến toàn bộ quá trình setup/database/provision thành một transaction. Kiểm cấu hình backend vẫn chạy trước khi khởi stack; cấu hình có kiểu hoặc quan hệ policy sai phải được sửa theo lỗi báo, không reset database để khắc phục.

## Nâng cấp cấu hình

Init nhập các credential cũ vào file builtin, ưu tiên giá trị canonical, rồi lưu file cũ vào .local/config-migration sau khi ghi đích thành công. Nhập username/email/password local admin chỉ khi cấu hình cũ bật account đó; native Saleor email/password được nhập riêng. Root token và namespace activity giữ nguyên. Root port frontend được chuyển sang BUILTIN_FRONTEND_HOST_PORT; allowlist role đổi mã cũ sang CUSTOMER. Các khóa migration được đọc chỉ để nâng cấp, không phải lệnh/luồng setup được hỗ trợ.

Thay đổi env không có hiệu lực chỉ bằng restart; dùng up để reconcile container. Shell environment có thể override Compose env; cần bỏ override ngoài ý muốn khi đồng bộ token. Các file sinh ra dùng private permissions; source ZIP chỉ chứa template.

## Policy và account

[POLICY_REFERENCE](POLICY_REFERENCE.md) liệt kê đầy đủ biến, kiểu và mặc định theo module manifest. Server từ chối cấu hình sai hoặc thiếu cross-field dependency. Profile fuzcake bật marketplace auctions và dùng MARKETPLACE_AUCTION_MAX_DAYS=730. Runtime thông thường mặc định 30 ngày; giá trị hợp lệ từ 1 đến 3650, áp dụng cho phiên mới. Profile bật guide/submissions/receipts/batches/cases/results/manual operations/storage/seller delivery/shipment ledger, COD và lịch sử đơn hàng. Profile bổ sung hướng dẫn intake/responsibility/COD còn trống. Hướng dẫn operator đã có không bị đổi. Đây là điều khoản minh họa cần operator thực hiện đúng, không xác nhận custody/grade/payment.

Role tài khoản là CUSTOMER, SELLER, ADMIN. PublicConfig chỉ trả capability được phép, không lộ token. URL/cổng tại [SERVICE_URLS](SERVICE_URLS.md), cấu hình network tại [NGROK_GUIDE](NGROK_GUIDE.md), credential/provider tại [SALEOR_INTEGRATION](SALEOR_INTEGRATION.md).


## Fuzcake email account

Khi FUZCAKE_ENABLED=true, đăng ký yêu cầu email và phải bật trường email trong policy. Đây là tài khoản local của nền tảng với nhãn fuzcake account, không phải role mới hay dịch vụ SSO đã được bật. publicConfig.registration.emailRequired và accountLabel trả điều kiện/tên cho UI; không cấp quyền từ nhãn hoặc domain email. [Danh tính nền tảng](modules/PLATFORM_ACCOUNT_IDENTITY.md) mô tả ranh giới mở rộng.

## SMTP và điều kiện xác minh email

Runtime hỗ trợ EMAIL_HOST_USER/EMAIL_HOST_PASSWORD riêng tư, EMAIL_USE_TLS cho STARTTLS hoặc EMAIL_USE_SSL cho TLS ngay từ kết nối, mặc định rỗng/false để giữ Mailpit development. Hai flags chỉ nhận true/false, không được bật đồng thời và không tắt kiểm certificate. Đổi sender/host/port theo provider thật trước dùng thương mại; không đưa credential vào browser hoặc bộ dữ liệu fuzcake. Cấu hình và cách kiểm hộp thư ở [ACCOUNT_ACCESS](modules/ACCOUNT_ACCESS.md#cấu-hình-email).

Bắt xác minh email thì phải bật trường email khi đăng ký và cung cấp email cho tài khoản mới. Backend từ chối cấu hình trái nhau để tránh tạo tài khoản không thể đăng nhập. Luồng trước đăng nhập cần mật khẩu hiện tại và mã email, không cấp session bỏ qua policy. Nếu deployment bắt xác minh điện thoại nhưng chưa có phương thức thật, người dùng vẫn bị chặn; OTP mô phỏng không phải giải pháp thay thế.

## Giới hạn tìm kiếm giá

CATALOG_SEARCH_PRICE_DIGITS và CATALOG_SEARCH_PRICE_DECIMALS là biến tùy chọn trong .env, mặc định 18/6 khi không khai báo. Digits nhận 1..24; decimals nhận 0..6 và phải nhỏ hơn digits. Cặp 18/6 cho 12 chữ số nguyên và sáu chữ số thập phân. Backend từ chối cấu hình không hợp lệ khi khởi động; client đọc cùng giới hạn qua publicConfig.catalogBrowsing.priceDigits/priceDecimals.

Các biến không chọn currency, channel hoặc quyền. Currency được đọc từ giá sản phẩm public theo channel server; null không được mặc định VND. .env.fuzcake.template cung cấp cặp tương ứng: khi người vận hành chủ động xác nhận fuzcake setup, configurator chỉ sao chép giá trị profile có khai báo, không ghi đè biến runtime nếu profile bỏ qua. Giữ credential và verification policy qua lần chạy lại. Không cần chạy setup hoặc đổi schema để xem trang tìm kiếm; xem [CUSTOMER_SEARCH](frontend/CUSTOMER_SEARCH.md).

## Điều phối fuzcake Delivery

Cấu hình điều phối hãng nội bộ có nhóm POLICY_FUZCAKE_DELIVERY_*; bootstrap mặc định tắt, fuzcake setup bật theo lựa chọn profile. Xem [FUZCAKE_DELIVERY](modules/FUZCAKE_DELIVERY.md) để biết bounds, phụ thuộc, biểu phí và hành vi khi tắt chức năng. Không tự nhập phí vào tiền checkout.

## Đánh giá sản phẩm sau mua

Nhóm POLICY_PRODUCT_REVIEWS_* điều khiển review, trang, độ dài body/reply và giới hạn lịch sử ở cả bootstrap/fuzcake. Mặc định enabled=true giữ hành vi API cũ; profile có thể đặt false. Xem [PRODUCT_REVIEWS](modules/PRODUCT_REVIEWS.md) về giới hạn, hành vi tắt và migration.

## Mua hàng bằng credit fuzcake

POLICY_WALLET_PAYMENTS_* cấu hình cổng checkout, quét giải ngân, waiting period riêng, amount/page/batch và điều khoản. Root mặc định tắt, fuzcake setup có thể bật/override; không tự tạo tiền/consent. [WALLET_ORDER_PAYMENTS](modules/WALLET_ORDER_PAYMENTS.md) giải thích điều kiện, gate khi tắt, migration và phục hồi.


## Cấu hình nhắn tin riêng

Nhóm POLICY_DIRECT_MESSAGING_* điều khiển gửi/upload, phân trang, text, quota, thời lượng video, pixel budget và cleanup. MEDIA_MAX_FILE_SIZE_MB cùng MESSAGE_MEDIA_RETENTION_DAYS tiếp tục là nguồn giới hạn file/thời hạn dùng chung; MEDIA_STORAGE_ROOT tùy chọn chọn thư mục tuyệt đối có volume bền vững. Xem [DIRECT_MESSAGES](modules/DIRECT_MESSAGES.md) cho defaults/bounds, ffmpeg/ffprobe, proxy multipart và quyền riêng tư.

## Cấu hình credit auction và native reservation

Các giới hạn evidence, pagination và batch của marketplace_auctions được khai báo trong manifest và .env.template, có kiểm bounds khi khởi động. Cập nhật file env hiện có qua devctl init trước migrate hoặc dựng image mới.

Đường credit cần ví persona fuzcake, SALEOR_ORDERS_APP_TOKEN hợp lệ và native SiteSettings.reserve_stock_duration_anonymous_user lớn hơn 0. Operator cấu hình thiết lập native bằng quyền settings phù hợp. Thời lượng checkout thường không thay thời gian giữ của auction. Channel cần tắt tự confirm/gift-card fulfillment, với expireOrdersAfter=null cho order đấu giá. Command backend check_saleor --auction-stock là phép kiểm chỉ đọc, xem [STARTUP_RECOVERY](../STARTUP_RECOVERY.md).

Native API, worker và beat phải nạp cùng fuzzy_saleor.settings và package được phân phối. Dừng writer, backup phối hợp hai database, áp migration và cấu hình đồng bộ rồi mở lại. Các record có nghĩa vụ, consent hoặc ledger mới chặn reverse gây mất dữ liệu. Xem [hợp đồng đấu giá](modules/MARKETPLACE_AUCTIONS.md).

## Phân trang sổ ví credit

FUZCAKE_WALLET_STATEMENT_PAGE_SIZE mặc định 50, giới hạn 1..100 cho các trang giao dịch, nghĩa vụ và event trong [WALLET_STATEMENT](modules/WALLET_STATEMENT.md). Bỏ first dùng mặc định này; client không thể vượt giới hạn. Đây là cấu hình đọc, không bật ví, tạo credit hoặc thay điều kiện thanh toán.

## GradeSubmit policy

`backend/config/modules/grading_journey.toml` khai hai flags, giới hạn page/fanout/events/text/lookback và per-event retention/cleanup. Bootstrap mặc định tắt; template fuzcake khai bật enabled và fuzcake_delegation_enabled, không tự cấp permission hoặc xác nhận owner. Setup chỉ áp dụng key được khai và kiểm toàn bộ trước khi ghi; giữ overrides runtime khác/credential. Bảng env/default/range và quy trình migration nằm ở [GRADESUBMIT](modules/GRADESUBMIT.md).

[Điều hướng tài liệu](../NAVIGATION.md)

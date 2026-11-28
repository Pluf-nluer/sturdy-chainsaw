[Navigation](NAVIGATION.md)

# Chẩn đoán và khôi phục dịch vụ

## Xác định dịch vụ và lỗi cần xử lý

Chạy tại root source của đúng deployment. Giữ nguyên env, credential, database, activity và media. Không dùng destroy, db-clear, xóa volume hoặc đổi namespace để bỏ qua lỗi.

| Lệnh | Thông tin dùng để quyết định |
|---|---|
| `bash scripts/devctl.sh status` | Service đang chạy/dừng, health và trạng thái job một lần |
| `bash scripts/devctl.sh diagnostics` | Log migration/init và DB/cache; đọc lỗi đầu tiên làm command kết thúc |
| `bash scripts/devctl.sh logs api` | Lỗi API và requestId; dùng Ctrl+C để dừng theo dõi |
| `bash scripts/devctl.sh logs saleor-migrate` | Lỗi khi nạp settings hoặc migrate database Saleor |
| `bash scripts/devctl.sh urls` | Cổng được Docker gán cho các service có HTTP |

Trên Windows, thay tiền tố `bash scripts/devctl.sh` bằng `.\scripts\devctl.cmd`. Job migration/init ở trạng thái exited với exit code 0 là hoàn tất; nó không cần chạy thường trực. Warning không tự giải thích lỗi kết thúc. Khi chia sẻ thông tin chẩn đoán, bỏ token, mật khẩu, cookie, mã xác minh và dữ liệu khách hàng.

## Chọn đúng thao tác phục hồi

| Tình huống | Thao tác |
|---|---|
| Container runtime có sẵn bị dừng | Dùng start cho đúng service hoặc toàn runtime, rồi kiểm status và smoke |
| Áp dụng source hoặc env được sửa | Chạy init để bổ sung khóa còn thiếu, rồi up để build/migrate/recreate theo cấu hình |
| Khởi tạo backend không có dữ liệu mẫu | Dùng bootstrap; không gọi fuzcake-setup như một lệnh sửa lỗi chung |
| Chủ động chuẩn bị profile và dữ liệu hư cấu | Chỉ dùng fuzcake-setup khi đã chọn đúng deployment và chấp nhận các bước provisioning/seed |

Init giữ credential đã có; start/restart không nạp env mới hoặc chạy migration/init. Không chạy lại một lệnh ghi native khi kết quả trước đó chưa rõ. [SCRIPTS](SCRIPTS.md) mô tả toàn bộ option và tác dụng của từng lệnh.

## Settings, database và activity không sẵn sàng

- Nếu settings không nạp được, xử lý tên khóa và điều kiện trong lỗi cấu hình trước. Grading intake bật cần POLICY_GRADING_SUBMISSIONS_INTAKE_INSTRUCTIONS và POLICY_GRADING_SUBMISSIONS_RESPONSIBILITY_NOTICE có nội dung phù hợp. Không bật thêm chức năng hoặc dùng chuỗi tùy ý để che yêu cầu này.
- Nếu DB báo sai credential, đối chiếu env với database/volume đang dùng. Không reset mật khẩu, tạo lại database hoặc xóa volume để làm cấu hình khớp. Lỗi kết nối cần kiểm trạng thái DB, service DNS và cổng nội bộ theo [SERVICE_URLS](documents/SERVICE_URLS.md).
- Nếu activity báo namespace hoặc file không khớp, giữ file và ACTIVITY_ACCOUNT_NAMESPACE của deployment; khôi phục từ bộ backup tương ứng. Không sinh namespace mới để đọc một database thuộc namespace khác.
- Nếu hết dung lượng hoặc không ghi được file, kiểm đĩa/volume và quyền của tài khoản chạy service. Dọn đúng artifact tạm hoặc cache đã xác định; giữ database, file đang được tham chiếu và backup cần phục hồi. [DATABASE_GUIDE](documents/DATABASE_GUIDE.md) mô tả bộ dữ liệu phải giữ cùng nhau.

## Saleor, app và shipping

`bash scripts/devctl.sh saleor-check --channels` đọc app/version/quyền và channel mà không tạo dữ liệu. Khi nhận SALEOR_APP_PERMISSION hoặc INTEGRATION_NOT_CONFIGURED, kiểm app token phía server, quyền cần cho operation và pin/settings native theo [SALEOR_INTEGRATION](documents/SALEOR_INTEGRATION.md). Không đưa token staff/app vào browser hoặc thay app đang dùng bằng một token mới không có căn cứ.

Staff Saleor là danh tính riêng với tài khoản marketplace. Khi provisioning báo email/credential/trạng thái không khớp, dừng để đối soát. Không promote tài khoản customer, reset password hoặc chiếm app namespace để vượt qua lỗi.

Với lỗi shipping, đối chiếu warehouse/channel/zone/method của đúng channel theo [SELLER_DELIVERY](documents/modules/SELLER_DELIVERY.md). Giữ các binding và giá đã được người vận hành sửa. Resource hoặc giá có dấu hiệu trùng/mâu thuẫn cần được giải quyết trước thao tác ghi tiếp; mất phản hồi không đủ để tạo bản sao.

Auction credit cần cấu hình native reservation/channel và app permissions theo [MARKETPLACE_AUCTIONS](documents/modules/MARKETPLACE_AUCTIONS.md). Kiểm kết nối/cấu hình trước khi công bố phiên bằng lệnh chỉ đọc sau; lệnh không giữ hàng:

```bash
docker compose --env-file .env -f backend/compose.yaml exec -T api python manage.py check_saleor --auction-stock
```

## Checkout, đơn hàng và khoản tiền chưa rõ kết quả

Nếu chưa đặt được đơn, đọc missing fields, phương thức đang bật, điều khoản và lựa chọn vận chuyển trong response. Bootstrap không tự tạo ví credit fuzcake. Không sửa client để bỏ qua gate hoặc biến trạng thái thiếu dữ liệu thành đã thanh toán.

Nếu request tạo đơn mất phản hồi, giữ clientReference và dùng đối soát theo [ORDER_PLACEMENT](documents/modules/ORDER_PLACEMENT.md). UNKNOWN/SUBMITTING tiếp tục giữ binding và nghĩa vụ; không xóa cart/record hoặc đổi nonce để gửi create lần hai. Chỉ bỏ reference khi server xác nhận ORDER_REQUEST_NOT_SUBMITTED. Native checkout không còn đọc được vẫn phải dùng đường đối soát của intent.

Giá và tiền tệ lấy từ snapshot đã được chứng minh. Không lấy giá catalog mới để thay tổng đơn hoặc cộng các nguồn COD, credit và sandbox như các khoản thu độc lập. [PAYMENT_OVERVIEW](documents/modules/PAYMENT_OVERVIEW.md) phân biệt availability và nguồn xác nhận; [WALLET_ORDER_PAYMENTS](documents/modules/WALLET_ORDER_PAYMENTS.md) quy định khoản giữ, giải ngân và hoàn đủ.

## Seller/Admin bị từ chối thao tác

Với NOT_FOUND hoặc AUTH_FORBIDDEN, kiểm đúng tài khoản, quyền chuyên biệt và phần đơn thuộc shop lịch sử. Role ADMIN hoặc URL Dashboard không tự cấp quyền đọc dữ liệu khách hàng. Với CONFLICT, tải lại revision và quyết định mới từ dữ liệu đang có; không ghi đè yêu cầu chưa biết kết quả.

Khi seller slice/mapping không khớp, dừng bước ghi và đối chiếu native order với binding theo [SELLER_ORDERS](documents/modules/SELLER_ORDERS.md). Không suy chủ hàng từ SKU, sửa entitlement hoặc tạo lại order để bỏ qua khác biệt. Mã vận đơn và handoverReference dùng đúng kiểu/giới hạn của API; không nhập mã thông thường vào field UUID.

Danh sách quản trị cần dùng page size trong policy và cursor của đúng bộ lọc. Việc duyệt cancellation không tự hủy native hoặc hoàn tiền; xử lý theo [ORDER_CANCELLATIONS](documents/modules/ORDER_CANCELLATIONS.md) và [ORDER_GOVERNANCE](documents/modules/ORDER_GOVERNANCE.md).

## Xác nhận sau phục hồi

Chạy status, check và smoke. Kiểm thêm hành trình bị lỗi với đúng chủ dữ liệu, bao gồm reference, revision và nguồn xác nhận. Với phục hồi backup, đối chiếu database, activity và media trước mở writer. Dịch vụ health tốt không tự xác nhận khoản tiền, giao hàng hoặc custody đã hoàn tất.

[Navigation](NAVIGATION.md)

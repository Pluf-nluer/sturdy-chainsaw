[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# VNPAY sandbox payment demonstration

`apps.commerce.sandbox_payments` tạo URL thanh toán **chỉ sandbox** và ghi nhận kết quả thử nghiệm IPN vào bảng riêng. Mọi kết quả trả `isDemo=true`, `provider=VNPAY_SANDBOX`. Đây là luồng thử trên một order local đã liên kết, **không thanh toán đơn Saleor/COD thật**, không ghi native transaction, fulfillment, receipt, thu COD hoặc activity. Cờ online_payments của tính năng thật không được tự bật bởi demo.

Hợp đồng theo [VNPAY PAY 2.1.0](https://sandbox.vnpayment.vn/apis/docs/thanh-toan-pay/pay.html) và [quy tắc checksum](https://sandbox.vnpayment.vn/apis/docs/chuyen-doi-thuat-toan/changeTypeHash.html): sorted parameters, form encoding và HMAC-SHA512. URL quay về và server IPN có vai trò riêng; kết quả sandbox không xác nhận tiền thật đã được chuyển.

## Thiết lập

1. Đăng ký merchant thử tại [VNPAY sandbox](https://sandbox.vnpayment.vn/devreg/), lấy TmnCode/HashSecret sandbox của mình. Không sử dụng credential production hoặc key từ ví dụ công khai.
2. Merge template vào env hiện hữu qua `devctl init`; giữ secrets/data. Khai báo `VNPAY_SANDBOX_TMN_CODE`, `VNPAY_SANDBOX_HASH_SECRET` trong env server, không commit/source/share client.
3. Đặt `POLICY_VNPAY_SANDBOX_RETURN_URL=https://<public-host>/api/payments/vnpay-sandbox/return/`, bật `POLICY_VNPAY_SANDBOX_ENABLED=true`, chạy `devctl up` để áp dụng migration commerce 0004. Không để hostname example.invalid khi bật.
4. Khai báo IPN URL `https://<public-host>/api/payments/vnpay-sandbox/ipn/` trong cấu hình merchant theo hướng dẫn VNPAY. IPN cần HTTPS public có thể tới API, không phải localhost/Docker service DNS.
5. Dùng tài khoản/thẻ **test** do VNPAY cung cấp trên môi trường sandbox. Không nhập dữ liệu thẻ thật vào API fuzzy-pancake.

Không có credential được seed sẵn, không có fake-success callback public. Chỉ người giữ sandbox signing key tạo được callback hợp lệ. Local-only admin vẫn theo quy tắc session/tunnel của dự án, không tự được mở truy cập remote bởi module này. Việc ngrok/gateway có thể truy cập callback cần kiểm tra trong môi trường demo thực.

## Tạo yêu cầu và xem trạng thái

Caller active phải sở hữu order local ở CREATED/CREATED_REVIEW_REQUIRED; history và sandbox cùng bật. Native cached status phải UNCONFIRMED/UNFULFILLED, isPaid=false, gross total VND nguyên dương và không vượt max_amount. Caller gửi updatedAt của order đã xem; số tiền không lấy từ client. Có thể gọi refreshMyOrder trước khi thử; module dùng snapshot hiện có, không khóa giá native hoặc gọi Saleor khi khởi tạo demo.

| Input `startMyVnpaySandboxPayment` | Kiểu / yêu cầu | Giới hạn, null/default và ví dụ |
| --- | --- | --- |
| orderId | ID! / req | Local positive signed-64-bit ID thuộc caller; ví dụ `"12"` |
| clientReference | UUID! / req | Giữ đúng UUID khi retry; ví dụ `"a90fbb1a-cf41-4a9f-8bc5-fe01710b662f"` |
| expectedOrderUpdatedAt | DateTime! / req | Timestamp có timezone từ myOrder.updatedAt; đúng snapshot đang lưu |
| demoAccepted | Boolean! / req | Phải true, chủ động chấp nhận thử sandbox |

Không có mặc định; thiếu/null bị GraphQL từ chối. Mutation trả `ok`, `changed`, `payment`, `errors`; payment=null khi không lưu được. URL trả sau khi attempt commit thành công trong transaction local. Request cần session/CSRF. IP lấy từ REMOTE_ADDR đã validate, không tin X-Forwarded-For tùy ý; sau proxy có thể là IP proxy, phù hợp giới hạn demo này.

```graphql
mutation DemoPayment($updated: DateTime!) {
  startMyVnpaySandboxPayment(
    orderId: "12"
    clientReference: "a90fbb1a-cf41-4a9f-8bc5-fe01710b662f"
    expectedOrderUpdatedAt: $updated
    demoAccepted: true
  ) {
    ok changed
    payment { id orderId reference provider isDemo status amount { amount currency } paymentUrl expiresAt }
    errors { code field message }
  }
}
```

Mở paymentUrl trên trình duyệt để thao tác tại VNPAY sandbox; ứng dụng không tự chuyển hướng hoặc gửi tiền. URL có hostname cố định `sandbox.vnpayment.vn`; cấu hình gateway production bị từ chối. Giá VND chuyển thành vnp_Amount nhân 100 bằng số nguyên, không float. Thời gian giao thức dùng múi giờ Việt Nam, định dạng yyyyMMddHHmmss, version 2.1.0. OrderInfo chỉ chứa nhãn DEMO, local order ID và random reference, không email/địa chỉ/native ID.

`mySandboxPayments(orderId: ID!)` chỉ trả attempts của owner, mới nhất trước; tối đa max_attempts/order. Trường trả: id/orderId/reference/provider/isDemo/status, amount{amount,currency}, createdAt/expiresAt/expired, callbackAt/paidAt/responseCode/transactionStatus/bankCode nullable, paymentUrl nullable. Các trường còn lại không null; chưa callback trả các quan sát nullable. List rỗng nghĩa chưa thử, không phải đã trả tiền. Không trả raw callback, native capability, key, BankTranNo hoặc card details.

paymentUrl chỉ trả khi PENDING và chưa hết hạn. URL ký đã lưu chứa request IP và callback URL, chỉ owner được đọc; không log/chia sẻ URL hoặc lưu vào nơi công khai. Attempt và observation được giữ cùng dữ liệu demo order, không có job xóa tự động. Mã IPN transaction number được giữ riêng server, không coi là số chứng từ thanh toán thật.

## Callback

| Endpoint GET | Trách nhiệm | Cập nhật dữ liệu |
| --- | --- | --- |
| `/api/payments/vnpay-sandbox/return/` | Kiểm tra MAC/merchant, trả JSON RETURN_ONLY | Không ghi trạng thái; signatureValid không đồng nghĩa giao dịch thành công |
| `/api/payments/vnpay-sandbox/ipn/` | Kiểm tra MAC trước lookup, validate attempt/merchant/amount/OrderInfo/codes/time, trả RspCode/Message | Chỉ ghi SandboxPayment, không Saleor |

Callback là server protocol không dựa vào session customer. GET không cần CSRF; mutation GraphQL vẫn bảo vệ CSRF. Return không redirect tới URL tùy ý, không hiển thị HTML hoặc echo query. Callback response có no-store/no-referrer. Gunicorn access format của dự án bỏ query/referrer để không ghi chữ ký và bank reference; reverse proxy/tunnel bên ngoài cũng cần cấu hình không lưu query nhạy cảm.

Canonicalization loại vnp_SecureHash/vnp_SecureHashType, sort theo key, encode form RFC1738 và HMAC-SHA512 với key server; dùng compare_digest. Callback trùng key, sai thuật toán/signature/merchant, field control/oversize bị từ chối trước database lookup. Tham số mở rộng vnp_* nếu có cũng được đưa vào chữ ký. Đối chiếu merchant snapshot, random TxnRef, đúng số tiền và OrderInfo của attempt.

| Kết quả callback | Sandbox status |
| --- | --- |
| ResponseCode=00 và TransactionStatus=00, PayDate hợp lệ trong cửa sổ tạo/hết hạn | SUCCEEDED |
| TransactionStatus=02, ResponseCode khác 00/07 | FAILED |
| TransactionStatus=01 | Giữ PENDING, trả 99 để provider có thể gửi lại |
| Các code khác, ví dụ nghi vấn/đảo/hoàn/không nhất quán | REVIEW_REQUIRED, không coi thành công |

PayDate là thời điểm do sandbox ký báo về, không phải proof thanh toán thực. IPN đến sau expiry vẫn được nhận nếu signed success PayDate nằm trong cửa sổ. Expired=true không tự chuyển thành FAILED, vì chưa có IPN cuối. Sau FAILED hoặc hết hạn PENDING có thể chủ động tạo attempt mới trong quota; sau SUCCEEDED không cho tạo mới cho cùng order. REVIEW_REQUIRED không được coi là success và chặn tạo lượt mới cho order đó; operator kiểm tra merchant sandbox, dùng order demo riêng khi cần kịch bản khác. Pending cũ có thể có IPN đến muộn, nhưng tất cả vẫn là demo độc lập, không tạo khoản thu trùng ở Saleor.

| RspCode của fuzzy-pancake | Ý nghĩa |
| --- | --- |
| 00 | Đã commit observation sandbox |
| 01 | Không có reference phù hợp |
| 02 | Đã xử lý cùng normalized observation, không ghi lại |
| 04 | Sai số tiền hoặc binding order/merchant snapshot |
| 97 | MAC/query/merchant không hợp lệ |
| 99 | Chưa hoàn tất, payload chưa xử lý được, callback terminal mâu thuẫn, feature/config unavailable hoặc lỗi DB; không báo thành công |

Terminal callback đầu tiên được giữ; callback khác sau đó không ghi đè, trả 99 để cần kiểm tra, không tự downgrade/upgrade hoặc hoàn tiền. Cùng observation replay trả 02. Thông tin ký không hợp lệ không tạo attempt mới. Lỗi database rollback và trả 99; provider retry có thể ghi sau. Module không có querydr/refund hoặc xử lý tranh chấp production.

## Retry và cấu hình

Cùng owner/clientReference/payload trả attempt cũ, changed=false, kể cả đã terminal/hết hạn; không sinh URL/giao dịch mới. ClientReference khác trong khi còn pending chưa hết hạn trả CONFLICT; cùng reference nhưng thay order/timestamp trả CONFLICT. Cổng/quyền/session kiểm tra lại trước replay. Owner mất hoạt động không đọc/tạo mới; signed IPN vẫn được ghi cho attempt đã tồn tại, không thực hiện nghiệp vụ khác.

| Biến | Mặc định template / giới hạn |
| --- | --- |
| VNPAY_SANDBOX_TMN_CODE | Rỗng; khi dùng cần 8 ký tự alphanumeric sandbox |
| VNPAY_SANDBOX_HASH_SECRET | Rỗng; khi dùng tối thiểu 16 ký tự; chỉ server |
| POLICY_VNPAY_SANDBOX_ENABLED | false / boolean |
| POLICY_VNPAY_SANDBOX_GATEWAY_URL | HTTPS sandbox URL cố định; không cho production |
| POLICY_VNPAY_SANDBOX_RETURN_URL | https://example.invalid/api/payments/vnpay-sandbox/return/; phải đổi hostname khi bật, tối đa 255 ký tự; không userinfo/query/fragment |
| POLICY_VNPAY_SANDBOX_EXPIRY_MINUTES | 15 / 1..60 |
| POLICY_VNPAY_SANDBOX_MAX_ATTEMPTS | 5 / 1..20 mỗi order |
| POLICY_VNPAY_SANDBOX_MAX_AMOUNT | 9999999999 / 1..9999999999 VND |
| POLICY_VNPAY_SANDBOX_MAX_CALLBACK_BYTES | 8192 / 1024..16384 byte query |

Policy tại `backend/config/modules/vnpay_sandbox.toml`; biến policy bắt buộc có trong env, không rỗng/null. Credentials đọc qua settings riêng; publicConfig.vnpaySandbox chỉ xuất enabled/isDemo/expiryMinutes. Tắt sandbox không làm thay đổi bản ghi nhưng chặn API và IPN; nên giữ bật đến khi kết thúc lượt thử. Xoay secret/TmnCode có thể làm callback pending cũ không xác thực được; hoàn tất/kiểm tra lượt thử trước thay credential.

SANDBOX_ACK_REQUIRED: thiếu chấp nhận demo. SANDBOX_PAYMENT_UNSUPPORTED: quote/currency/state không phù hợp. SANDBOX_PAYMENT_LIMIT: hết quota. INTEGRATION_NOT_CONFIGURED: thiếu key/TmnCode hoặc gateway sai. CONFLICT/NOT_FOUND/FEATURE_DISABLED/AUTH_REQUIRED theo registry chung. Không đổi lỗi thành paid=true hoặc tạo thành công giả.

Module sandbox lưu attempt và xác thực callback, không thực hiện settlement production, bank reconciliation, refund hoặc payment hooks Saleor. Đối chiếu gateway, credential và callback theo cấu hình trước kết nối merchant sandbox; sandbox SUCCEEDED không là bằng chứng chuyển tiền thật.

[COD_COLLECTIONS](COD_COLLECTIONS.md) là sổ admin ghi nhận tiền mặt thực tế riêng. Sandbox SUCCEEDED không tạo bút toán thu tiền mặt hoặc xác minh collection; hai nguồn không được tự hợp nhất thành native paid.

[PAYMENT_OVERVIEW](PAYMENT_OVERVIEW.md) hiển thị metadata/counts sandbox cạnh native/cash với isDemo=true và source availability riêng; không trả signed URL hoặc biến sandbox SUCCEEDED thành paid thật.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

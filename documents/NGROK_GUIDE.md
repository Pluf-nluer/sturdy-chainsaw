[🧭 Điều hướng](../NAVIGATION.md)

# 🌐 Test API with ngrok

`NGROK_ENDPOINT` là tùy chọn kết nối một tunnel HTTPS **đã được người deploy tạo và trỏ tới API fuzzy-pancake**. Bỏ trống biến này để không dùng ngrok. Khi có endpoint, backend tự cấu hình host, CSRF origin, HTTPS và cookie; không cần sửa danh sách host bằng tay.

## Khởi chạy

1. Khởi chạy backend theo [QUICK_START](../QUICK_START.md), dùng `devctl urls` để lấy cổng API do Docker cấp phát. Bộ active qua builtin-setup có thể tạo trước hoặc sau khi bật tunnel, luôn cần xác nhận; công cụ local-only cũ vẫn phải dùng trước tunnel.
2. Dùng ngrok agent đã được xác thực trên máy deploy, forward tới URL API loopback. Ví dụ với cổng API 49171:

   ```powershell
   ngrok http http://127.0.0.1:49171
   ```

   Giữ nguyên Host header của request. Không cấu hình rewrite Host về localhost, không bỏ hoặc thay đổi `X-Forwarded-Proto`. Không trỏ tunnel này vào port Saleor, PostgreSQL, Valkey hoặc Mailpit.

3. Copy origin HTTPS do ngrok trả về vào `.env`:

   ```dotenv
   NGROK_ENDPOINT=https://example.ngrok-free.app
   ```

4. Recreate dịch vụ để đọc `.env` và kiểm tra cấu hình có hiệu lực:

   ```powershell
   .\scripts\devctl.cmd up
   .\scripts\devctl.cmd access
   ```

   Linux/macOS dùng `./scripts/devctl.sh` với cùng tham số. Nếu Docker cấp phát cổng API khác sau khi recreate, lấy lại `devctl urls` rồi cập nhật đích forward của agent. Endpoint được ngrok cấp phát phụ thuộc agent/tài khoản; khi endpoint đổi, cập nhật `.env` và chạy `up` lại.

Ứng dụng không tự tạo tunnel, đăng nhập ngrok, tìm URL bằng API agent hoặc lưu authtoken ngrok. Việc bạn cung cấp URL của tunnel đang chạy là điều kiện đầu vào; ngoài điều kiện đó, phía cxtra chỉ cần một biến `NGROK_ENDPOINT`. Với domain đã được tài khoản ngrok cấp, có thể chạy agent bằng `ngrok http http://127.0.0.1:49171 --url https://example.ngrok-free.app`.

## Hợp đồng cấu hình

| Thông tin | Kiểu | Mức | Giá trị / hành vi |
|---|---|---|---|
| NGROK_ENDPOINT | HTTPS origin | opt | Mặc định rỗng = tắt; dùng host DNS public, không IP/local |
| Scheme | String | req khi bật | Chỉ https |
| Host | DNS hostname | req khi bật | Một host chính xác; hỗ trợ domain ngrok hoặc custom domain gắn với tunnel |
| Port | Int | opt | Bỏ qua hoặc 443; được chuẩn hóa bỏ :443 |
| Path | String | opt | Rỗng hoặc `/`; không đặt `/graphql/` vào biến |
| Credentials/query/fragment/wildcard | — | Không chấp nhận | Dừng khởi động với ImproperlyConfigured |
| DJANGO_ALLOWED_HOSTS | Danh sách host | def | Giữ host local và thêm đúng hostname endpoint; tunnel mode từ chối wildcard/suffix wildcard |
| DJANGO_CSRF_TRUSTED_ORIGINS | Danh sách origin | def | Giữ origin cấu hình rõ và thêm đúng origin endpoint; từ chối wildcard khi bật |
| SESSION_COOKIE_SECURE / CSRF_COOKIE_SECURE | Boolean | def | Tự true khi bật tunnel, kể cả `.env` ghi false |
| DEBUG / GraphiQL | Boolean | def | Tự false trong backend fuzzy-pancake khi bật tunnel |
| USE_X_FORWARDED_HOST | Boolean | def | false; chỉ Host thực tế được dùng |
| SECURE_PROXY_SSL_HEADER | — | def | Không bật tin cậy proxy toàn cục; middleware xử lý theo host chính xác |

Các giá trị `.env` như `DJANGO_DEBUG=true` được giữ nguyên trên đĩa, nhưng tunnel mode áp dụng cấu hình hiệu lực an toàn hơn trong tiến trình backend. Vì DEBUG hiệu lực false, command seed demo sẽ từ chối chạy khi tunnel đang bật. Tắt tunnel để seed dữ liệu trong môi trường phát triển, rồi bật lại.

## HTTPS và ranh giới tin cậy

Middleware `apps/core/access.py` chỉ nhận `X-Forwarded-Proto` khi Host khớp endpoint hoặc endpoint:443. Theo hợp đồng ngrok, giá trị cuối trong danh sách là scheme do ngrok thêm; ví dụ `http, https` được nhận là HTTPS, `https, http` bị từ chối. Không dùng `X-Forwarded-Host` hoặc `X-Forwarded-For` để cấp quyền, đổi Host, nhận diện user hoặc thay IP dùng cho throttle.

Request mang Host endpoint mà không có protocol HTTPS hợp lệ trả HTTP 400, code `TUNNEL_HTTPS_REQUIRED`, severity `ERROR`. Host không thuộc allowlist bị Django từ chối HTTP 400. Cấu hình endpoint sai hoặc wildcard không phù hợp làm tiến trình dừng trước khi nhận request, thay vì cho phép tất cả host.

Các header này không phải chứng thư xác thực ngrok. Kết nối trực tiếp local vẫn có thể tự đặt Host/header; mô hình deploy yêu cầu chỉ agent tin cậy được forward vào API loopback và không có proxy không kiểm soát sửa header sau ngrok. Binding host của Compose giữ `127.0.0.1`. Quyền truy cập API luôn dựa vào session và CSRF, không dựa vào header tunnel. Cấu hình một hostname không chứng minh domain thuộc sở hữu người deploy; người deploy chịu trách nhiệm dùng đúng endpoint ngrok của mình.

## Gọi API và CSRF

Dùng cùng origin HTTPS cho GET token và POST GraphQL, cùng cookie jar. Sau login lấy lại CSRF token vì Django rotate secret. Ví dụ:

```bash
API_URL=https://example.ngrok-free.app
curl -c cookies.txt "$API_URL/auth/csrf/"
# Copy csrfToken from the response into CSRF_TOKEN.
curl -b cookies.txt -c cookies.txt "$API_URL/graphql/" \
  -H 'Content-Type: application/json' \
  -H "Origin: $API_URL" \
  -H "X-CSRFToken: $CSRF_TOKEN" \
  --data '{"query":"{ publicConfig { cart { maxLines maxQuantityPerLine } } }"}'
```

Nếu ngrok hiển thị trang cảnh báo trước nội dung HTML, xử lý theo hướng dẫn của ngrok; trang đó không phải response GraphQL của backend.

Cookie Secure không được browser gửi qua HTTP local thông thường khi tunnel đang bật; dùng endpoint HTTPS xuyên suốt phiên test. Khi tắt tunnel, xóa cookie test hoặc đăng nhập lại qua URL local. Cookie gắn với host; khi hostname ngrok đổi, cần lấy token và đăng nhập lại. API không tự mở wildcard CORS hoặc cho một frontend origin bất kỳ gửi cookie.

`access` xuất JSON không có secret: `tunnelEnabled`, `endpoint`, `graphqlUrl`, `csrfUrl`, `secureCookies`, `debug`. Khi tắt tunnel, các URL public là null.

## Tắt tunnel

Đặt `NGROK_ENDPOINT=` trong `.env`, chạy `devctl up`, rồi dừng agent ngrok do bạn quản lý. Backend trở về host/origin/cookie/debug theo cấu hình local gốc. Các dịch vụ Saleor, database và email không được thay cấu hình public bởi biến này. `destroy --yes` của fuzzy-pancake không dừng agent ngrok bên ngoài Docker project.

Tài liệu tham khảo: [ngrok HTTP endpoints và upstream headers](https://ngrok.com/docs/gateway/endpoints/http), [ngrok CLI](https://ngrok.com/docs/gateway/agent/cli), [Django 5.2 settings](https://docs.djangoproject.com/en/5.2/ref/settings/).

[🧭 Điều hướng](../NAVIGATION.md)

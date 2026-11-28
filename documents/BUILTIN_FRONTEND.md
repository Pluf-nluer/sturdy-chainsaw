[Điều hướng tài liệu](../NAVIGATION.md)

# Giao diện builtin

## Bộ giao diện tùy chọn và tài liệu chính thức

`frontend-builtin-v1/` là bộ marketplace có sẵn có copyright, giữ AGPL-3.0-only; backend không phụ thuộc vào bộ UI.
Có thể dùng frontend khác với cùng API. `fuzcake-setup --api-only` tạo bộ dữ liệu mà không khởi động UI.

- [Danh mục tài liệu frontend](frontend/BUILTIN_FRONTEND.md)
- [Màn hình, thao tác và giới hạn](frontend/WORKBENCH.md)
- [Material Symbols, animation và browser controls](frontend/DESIGN_SYSTEM.md)
- [Migration source, credential và lệnh cũ](frontend/MIGRATION.md)
- [API organization](frontend/API_ORGANIZATION.md)

## Chọn phiên bản

FUZCAKE_FRONTEND_VERSION trong `.env.fuzcake` để trống thì chọn thư mục frontend-builtin-vN có N lớn nhất, hoặc pin giá trị vN. Không chạy thư mục legacy frontend-builtin/. Cách kiểm file và xử lý lỗi được mô tả tại [FUZCAKE](FUZCAKE.md).

## Mục đích và cách hoạt động

`frontend-builtin-v1/` là giao diện marketplace React + Ant Design: trang khám phá với lưới sản phẩm, tìm kiếm,
category, shop/chi tiết sản phẩm, giỏ hàng, checkout, account/địa chỉ và theo dõi đơn. Seller có studio quản lý
listing, chuẩn bị/bàn giao và shop; admin có account list, moderation shop, queue/review hồ sơ seller.
Người dùng thao tác bằng form nghiệp vụ; GraphQL nằm ở lớp API phía sau, không hiển thị operation editor.


Browser gửi request same-origin tới `/auth/csrf/`, `/graphql/` và `/api/`. Khi chạy Docker, Nginx phục vụ
bản Vite build và proxy tới `api:18471` trong mạng Compose; không phụ thuộc cổng API được publish trên host.
Ảnh Saleor local/relative `/media/` đi qua `/saleor-media/`: Nginx đọc volume `saleor-media` ở chế độ chỉ đọc
(vì WSGI Saleor production không phục vụ file upload). `/thumbnail/` đi qua `/saleor-thumbnail/` tới Saleor,
chỉ GET/HEAD, không gửi cookie/token. Thumbnail lỗi sẽ thử ảnh gốc trong gallery. External HTTPS giữ URL nguồn.
Proxy API giữ Host gồm cổng và Origin thật để Django kiểm CSRF. Session cookie/CSRF và quyền backend vẫn áp dụng;
giao diện không tự cấp quyền, bật policy hoặc giả kết quả API. Không đưa token Saleor hoặc `.env.fuzcake` vào image/browser.

## Trung tâm thông báo

Chuông header hiển thị số chưa đọc; `/notifications` có Inbox, Following, Preferences và form tin shop cho
seller. Danh mục ORDERS/SELLER_NEWS/AUCTIONS/PRODUCTS/ACCOUNT được lấy từ API, có count và tùy chọn nhận.
Các nút follow xuất hiện ở shop, sản phẩm và chi tiết auction. Favorite cũng nhận cập nhật sản phẩm.
Xem [hợp đồng, nguồn sự kiện và lịch worker](modules/NOTIFICATIONS.md). Mọi role dùng inbox của chính mình;
API quyền nguồn vẫn áp dụng khi mở link. Polling UI giữ nội dung, không refresh toàn trang.

## Auction và tương tác tại chỗ

Seller có thể tạo auction; customer bid, nhận kết quả, thanh toán mô phỏng và phản hồi SCO qua
[module Marketplace auctions](modules/MARKETPLACE_AUCTIONS.md). Preview/simulator cũ giữ nguyên ý nghĩa.
Giỏ, favorites và các form dùng cập nhật React/API tại chỗ, giữ nội dung khi revalidate. Auction polling 5 giây
khi tab hiển thị. Nav sticky có indicator; nội dung cần đăng nhập dùng cùng gate; input opt out autocomplete.

## Khởi động cùng bộ dữ liệu

Từ root `fuzzy-pancake/`, chạy một trong hai entry point:

```powershell
.\scripts\devctl.cmd fuzcake-setup
```

```bash
bash scripts/devctl.sh fuzcake-setup
```

`fuzcake-setup` là alias cùng chức năng. Sau cảnh báo và xác nhận, lệnh init, chạy stack, tạo/tiếp tục bộ
100 sản phẩm/20 customer/5 seller/1 admin, build frontend bằng Docker và chờ container healthy. Cuối cùng in:

```text
frontend-builtin: http://127.0.0.1:<assigned-port>/
```

Lệnh mở URL bằng trình duyệt mặc định nếu môi trường hỗ trợ. Máy headless/SSH có thể mở link thủ công.
Cổng là giá trị Docker cấp thực tế; không mặc định là 5173. Xem lại bằng `devctl urls` hoặc `devctl status`.
Bước liệt kê URL bỏ qua service chưa chạy: frontend chưa có trong lần up stack nền đầu tiên là bình thường,
không phải lý do dừng bootstrap. Sau bước build/up frontend, thiếu URL hợp lệ vẫn là lỗi cần xử lý.
Nếu build frontend lỗi sau seed, dữ liệu đã tạo được giữ; sửa lỗi rồi chạy `devctl frontend-builtin` để thử lại
giao diện mà không seed thêm. Không cần Node/npm trên host cho chế độ Docker.

## Khởi động riêng và quản lý

API phải chạy trước (`devctl up` nếu cần). Dùng `devctl frontend-builtin` để build/start, in URL và mở giao diện;
lệnh này không tạo account/product. Khi sửa source frontend, chạy lại lệnh để rebuild. `bootstrap` và full
`up` chỉ khởi động stack nền; service frontend dùng profile riêng và do fuzcake-setup hoặc lệnh riêng bật.

| Tác vụ | Lệnh qua entry point devctl |
|---|---|
| Build/start và mở giao diện | `frontend-builtin` |
| URL / log | `urls` / `logs frontend-builtin` |
| Dừng / bật container đã có | `stop frontend-builtin` / `start frontend-builtin` |
| Restart process, không rebuild | `restart frontend-builtin` |
| Gỡ container/network, giữ dữ liệu | `down` |

Sau `down`, dùng `up` rồi `frontend-builtin` hoặc chạy lại fuzcake-setup để phục hồi toàn bộ demo.
`stop` không có tên service chỉ dừng stack nền; dừng giao diện bằng tên service như bảng trên.

## Cấu hình và giới hạn truy cập

| Biến / nơi đặt | req/opt/def | Mặc định / tác dụng |
|---|---|---|
| `BUILTIN_FRONTEND_HOST_PORT` trong `.env` | def, port 0..65535 | `0`: Docker cấp cổng trống; số cụ thể giữ cổng cố định nếu còn trống |
| `NODE_IMAGE` trong `.env` | def, image | `node:24-alpine`: build theo package-lock.json |
| `FRONTEND_WEB_IMAGE` trong `.env` | def, image | `nginx:stable-alpine`: phục vụ static/proxy; operator có thể pin tag/digest theo môi trường |
| `CXTRA_NO_BROWSER` trong môi trường shell | opt, `1` | Không mở browser; vẫn khởi động và in URL, dùng cho CI/headless |

Ví dụ Windows: `$env:CXTRA_NO_BROWSER='1'`; Unix: `CXTRA_NO_BROWSER=1 bash scripts/devctl.sh fuzcake-setup --yes`.
Biến này không đọc từ `.env` bởi host shell. Bind luôn là `127.0.0.1`, không tự public qua ngrok.
Backend phải cho phép host `127.0.0.1` trong `DJANGO_ALLOWED_HOSTS` (mặc định đã có). Cấu hình cookie
Secure/TLS vẫn giữ nguyên; deployment yêu cầu HTTPS cần một origin HTTPS và proxy phù hợp trước khi dùng
session. Lệnh không hạ cookie security hoặc tự triển khai HTTPS/tunnel cho giao diện.

## Đăng nhập và thử nghiệp vụ

Mở Sign in, dùng tài khoản ứng dụng trong bộ dữ liệu; username/password được hướng dẫn ở
[BUILTIN_SETUP](BUILTIN_SETUP.md), credential nằm ở `.env.fuzcake`. Customer, seller và admin nên dùng browser profile
riêng để có session độc lập. Saleor staff không phải tài khoản ứng dụng.

Mở Discover / All collectibles để mua sắm; Independent shops xem từng shop. Add to bag → Checkout sử dụng
địa chỉ đã lưu, delivery option, quote và điều khoản hiện tại. My orders cho xem trạng thái, yêu cầu hủy,
xác nhận đồng thuận và khiếu nại. Seller studio và Administration được điều hướng theo tài khoản; quyền
thực tế vẫn do backend kiểm. Xem [các màn hình](frontend/WORKBENCH.md) để biết phạm vi hiện có.

Khi mất response đặt đơn, UI chỉ giữ UUID đối chiếu theo user trong sessionStorage, chặn submit mới và cung
cấp Check order status. Không giữ password, địa chỉ hoặc request body. Các khu vực grading, kho, auction preview, tìm mua, yêu thích và hỗ trợ có route riêng.
Phạm vi thao tác và các công cụ vận hành chuyên sâu được mô tả tại [màn hình](frontend/WORKBENCH.md).
Không suy diễn menu là toàn bộ contract backend.

## Hướng dẫn chi tiết

- [Cài trên host, Vite hot reload, proxy và CSRF](frontend/QUICK_START.md)
- [Sử dụng form, response, lỗi và retry](frontend/WORKBENCH.md)
- [Các luồng demo](frontend/USAGE_FLOWS.md)
- [Tổ chức file gọi API và đồng bộ schema](frontend/API_ORGANIZATION.md)
- [Dependency và giấy phép](frontend/DEPENDENCIES.md)

[🧭 Điều hướng tài liệu](../NAVIGATION.md)

## Điều hướng và checkout

Header bỏ search toàn cục; tìm sản phẩm tại Discover/All collectibles. Bag nằm bên phải nav sticky; Start selling/Seller studio trong account dropdown và Sign out màu đỏ. Floating bag luôn có trên catalog và chi tiết sản phẩm. Guest Auctions chỉ có gate đăng nhập theo ngữ cảnh; CTA tạo auction chỉ cho SELLER. Storage giữ thông điệp “Your collection starts here.”. Pagination trên/dưới có số trang, quick jump và chevron không thân; ánh xạ opaque cursor được giữ trong phiên, nhảy tối đa 100 trang và reset theo filter. Checkout cho quay lại Bag/Delivery và mở Review khi đủ email, địa chỉ, native delivery/payment và lựa chọn seller. Xem [Seller delivery](modules/SELLER_DELIVERY.md).

[Navigation](../NAVIGATION.md)

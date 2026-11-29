[Điều hướng tài liệu](../NAVIGATION.md)

# URL, cổng và process của builtin setup

## Một lệnh, đầy đủ dịch vụ

`devctl builtin-setup` chuẩn bị stack, tài khoản và hai UI, rồi in một bảng địa chỉ cuối. `devctl urls` đọc lại cổng hiện tại; `devctl status` liệt kê cả process không có HTTP. Các placeholder HOST_PORT dưới đây là cổng Docker cấp cho từng service, không phải cùng một số. Chỉ dùng URL được lệnh in ra.

| Service | URL host / giao thức | Cổng nội bộ và mục đích |
|---|---|---|
| frontend-builtin | http://127.0.0.1:HOST_PORT/ | 8080; Nginx phục vụ React, proxy /graphql/, /api/, /auth/ tới fuzzy-pancake |
| dashboard | http://127.0.0.1:HOST_PORT/dashboard/ | 80; Saleor Dashboard, /graphql/ proxy tới native Saleor |
| api | http://127.0.0.1:HOST_PORT/graphql/ | 18471; GraphQL fuzzy-pancake, /health/live/, /health/ready/, /auth/csrf/, /api/ và activity |
| saleor | http://127.0.0.1:HOST_PORT/graphql/ | 18472; GraphQL native Saleor |
| mailpit | http://127.0.0.1:HOST_PORT/ | UI 18476; SMTP nội bộ mailpit:18475 |
| db | Không có URL web/cổng host mặc định | PostgreSQL db:18473; database cxtra và saleor |
| cache | Không có URL web/cổng host mặc định | Valkey cache:18474; cache/broker/queue theo cấu hình |

Tất cả cổng web publish mặc định trên loopback, không tự công khai Dashboard qua tunnel. Thay cổng trong .env cần `up` để reconcile. Không đưa password/token vào URL dùng để chia sẻ.

## Process chạy nền

| Process | Vai trò và truy cập |
|---|---|
| worker / beat | Celery worker và lịch fuzzy-pancake; không HTTP riêng |
| saleor-worker / saleor-beat | Celery worker và lịch native Saleor; không HTTP riêng |
| db-check | Job xác minh TCP credential và hai database |
| migrate | Job migration database fuzzy-pancake |
| saleor-migrate | Job migration native Saleor |
| activity-init | Job khởi tạo SQLite activity riêng; không phải server web |
| builtin-saleor-setup | Job trong Saleor image: kiểm/tạo native apps và staff được cấu hình |
| builtin-sync-env | Job ghi lại token thiếu hoặc URL Dashboard đã xác nhận |
| builtin-dataset | One-off job dùng bởi fuzcake-setup để tạo persona, ví test, hội thoại, carrier choices, nhập catalog/ảnh và seed tám gói grading/năm phiên đấu giá qua các command; tên service cũ được giữ |

Job kết thúc exit 0 là trạng thái thành công; không cần giữ job chạy. Số 8000/18471 hiện trong metadata image worker không đồng nghĩa worker có HTTP endpoint.

## Thứ tự và đăng nhập

Init/migrate cấu hình → backend check → DB/cache/Mailpit và preflight → migration/khởi tạo activity → API/Saleor/workers → native apps/staff → sync integration → dữ liệu builtin → Dashboard và URL proxy → marketplace → bảng URL cuối. Account provisioning không xác nhận thanh toán, vận đơn, grading hoặc custody.

Marketplace dùng fuzzy-pancake customer/seller/admin. Dashboard dùng BUILTIN_SALEOR_ADMIN_EMAIL/PASSWORD trong .env.fuzcake. Mailpit là công cụ thư thử nghiệm, không thay nhà cung cấp email production. `--api-only` bỏ Dashboard và marketplace; các process backend vẫn được mô tả đầy đủ ở đây. Lệnh frontend-builtin bật lại cả hai UI cho stack đã có mà không seed.


## Các đường dẫn mới trên cùng origin

`/api/platform/` trả tên nền tảng và cấu hình hiển thị được cho phép công khai. `/api/community/` là bài viết công khai, có tìm kiếm và phân trang 10 bài. `/api/product-reviews/` là đánh giá theo sản phẩm. `/api/fuzcake/wallet/` chỉ đọc ví của người đang đăng nhập khi fuzcake được bật. Các endpoint không có cổng riêng và không thay thế kiểm quyền tại backend. Hợp đồng request/response ở [PUBLIC_COMMUNITY_AND_REVIEWS](modules/PUBLIC_COMMUNITY_AND_REVIEWS.md).

## Public fuzcake brand information

When the fuzcake profile is enabled, `GET /api/fuzcake/brands/` lists fictional brand identities and `GET /api/fuzcake/brands/<brand-id>/` returns one identity. These read-only routes do not load accounts or contact financial/delivery providers. See [FUZCAKE_BRANDS](modules/FUZCAKE_BRANDS.md) for fields, errors and profile behavior.

## Công bố chính sách và đăng ký

Setup fuzcake chạy `seed_fuzcake_policies --yes` sau `seed_fuzcake_accounts`, trước catalog/UI; lỗi công bố làm dừng các bước sau. Chạy lại giữ bộ đang hiệu lực, không tạo consent cho tài khoản. Bootstrap không công bố chính sách hư cấu. Deployment thông thường dùng `python manage.py publish_policies --source PATH --scope DEPLOYMENT --actor USERNAME --expected-revision N --yes` sau khi rà nội dung và migration; actor phải có role ADMIN và permission `legal.publish_policies`.

`GET /api/legal/policies/`, `/api/legal/policies/<slug>/` và `/api/legal/policies/<slug>/versions/<version>/` là các route công khai; `/api/legal/acceptance/` chỉ trả biên nhận của session. Chúng không có cổng riêng. Frontend mới có `/policies`, `/register`, `/sign-in` và trang đọc điều khoản đã chấp nhận; chưa chuyển launcher marketplace. [Hợp đồng và cách nâng cấp](modules/LEGAL_POLICIES.md) giải thích định dạng JSON, revision, quyền, lưu phiên bản và argument mới bắt buộc của đăng ký.

## Mua hàng bằng credit fuzcake

Credit fuzcake dùng GraphQL hiện có; không thêm cổng hoặc service mạng. Task apps.core.tasks.settle_fuzcake_wallet_orders chạy trên worker queue cxtra từ lịch beat 60 giây, có profile/feature gates và batch giới hạn. Xem [WALLET_ORDER_PAYMENTS](modules/WALLET_ORDER_PAYMENTS.md).

Task `apps.core.tasks.advance_credit_auction_deadlines` chạy cùng queue mỗi 60 giây, tối đa 50 phiên credit mỗi lượt. Xem [MARKETPLACE_AUCTIONS](modules/MARKETPLACE_AUCTIONS.md).


## Upload và đọc file tin nhắn

API backend hiện hành phục vụ POST /api/messages/uploads/ (multipart, session+CSRF) và GET/HEAD /api/messages/media/<UUID>/ (thành viên, hạn file, byte range). Không thêm port hoặc static media root. GraphQL có owner inbox/message/action-status; xem [DIRECT_MESSAGES](modules/DIRECT_MESSAGES.md).

## Media sản phẩm và đóng gian hàng

Backend phục vụ POST /api/products/uploads/, POST /api/products/media/actions/, GET/HEAD /api/products/media/UUID/ và GET/POST /api/stores/ID/closure/. Các endpoint dùng cổng API hiện hành. Task maintain_product_media dùng worker hiện hành. Xem [PRODUCT_MEDIA](modules/PRODUCT_MEDIA.md).

## GradeSubmit background cleanup

GradeSubmit sử dụng API GraphQL hiện có, không thêm cổng web. Celery beat lên lịch `apps.core.tasks.prune_gradesubmit_events` mỗi 300 giây trên queue compatibility `cxtra`; worker xử lý bounded private-detail redaction. Giữ queue identifier khi nâng cấp. Có thể chạy management command riêng theo [SCRIPTS](../SCRIPTS.md).

[Điều hướng tài liệu](../NAVIGATION.md)

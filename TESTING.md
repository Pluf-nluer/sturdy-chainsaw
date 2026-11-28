[Điều hướng tài liệu](NAVIGATION.md)

# Kiểm thử và xác minh

## Các lớp kiểm thử

| Vùng | Kiểm tra chính và vị trí |
|---|---|
| accounts | Auth/session/consent/CSRF, role/customer upgrade, địa chỉ, identity/review/evidence/admin tại backend/apps/accounts/tests/ |
| stores | Ownership/onboarding/status/logo và permission tại backend/apps/stores/tests/ |
| catalog | Native SDL/documents, product CRUD/binding/images/reviews/highlights và shipping setup tại backend/apps/catalog/tests/ |
| commerce | Cart/availability/checkout/placement/idempotency, cancellation, seller entitlement/progress/delivery, receipt/governance/payment reporting tại backend/apps/commerce/tests/ |
| auctions | Preview, simulator, marketplace auction, bid/SCO, expired payment và provenance tại backend/apps/auctions/ |
| notifications | Private inbox/categories/filter/preferences/subscriptions/outbox và event recipients tại backend/apps/notifications/ |
| activity | Consent, scope, namespace, quota, SQLite isolated init/backup và unavailable metrics tại backend/apps/activity/tests/ |
| grading | Guide/submissions/intake/batches/results/manual operations/cases/returns/listings và revision/provenance tại backend/apps/grading/ |
| warehouse | Storage terms, intake/custody/release, extension và retention tại backend/apps/warehouse/ |
| buying_requests / conversations | Owner/seller access, proposal/message/moderation tại app tương ứng |
| moderation / reporting | Scope, evidence/context, private review và observations tại app tương ứng |
| core | Policy/access/readiness/builtin profile/dataset/proxy và environment boundary tại backend/apps/core/tests/ |
| API client | Generated operation documents, GraphQL variables, session/CSRF handling tại frontend-builtin/tests/ |
| UI | Guest gate, catalog, cart/checkout, roles, notifications, seller/admin workflows, dynamic updates tại workbench.test.jsx |
| scripts | Canonical commands, typed confirmation, init/migration, safe destroy/lifecycle và URL summary tại scripts/test_*.py |

## Lệnh kiểm thử

Docker backend: `devctl check`, `devctl test`, `devctl smoke`. Check chạy Django và migration drift; test dùng database test, không phải seed production; smoke cần stack thật. Phát triển trực tiếp: Python 3.12 + backend requirements, cấu hình test hợp lệ rồi chạy `python manage.py test apps --noinput`. SQLite test không xác minh row locks/advisory locks hoặc native Saleor business validation.

Host scripts: `python -m unittest discover -s scripts -p 'test_*.py'`. Docker CLI được stub trong contract tests; tmp project có đường dẫn chứa dấu cách. Compose model tests chỉ resolve config trong thư mục riêng và bị skip nếu không có Docker. PowerShell tests trích hàm thật qua AST và được skip nếu không có PowerShell. Test bị skip không được ghi là integration pass.

Frontend: tại frontend-builtin/, chạy npm ci, npm test, npm run test:ui và npm run build theo Node engines trong package.json. UI suite dùng jsdom/mock API; build chỉ xác minh bundle, không chứng minh layout trên browser thật hoặc native checkout hoàn tất.

## Nâng cấp và credential

Builtin migration tests kiểm canonical value priority, nhập customer/platform admin/native Saleor staff/token/cổng từ cấu hình cũ, giữ secret, archive riêng sau ghi đích, reject duplicate keys và chạy lại không xoay credential. Account/customer migration dùng dữ liệu lịch sử để kiểm ID/password hash/FK và cancellation inquiry vẫn nguyên khi đổi role/kind. Local-only identity chỉ chuyển khi chính profile đã xác minh; account khác giữ auth guard.

Native app provisioning tests kiểm đúng grants, token/identifier mismatch, không tự cấp lại credential bị mất. Native staff tests dùng manager giới hạn không có create_superuser để kiểm lệnh native createsuperuser sau password validation, xác minh account được tạo, khôi phục biến môi trường password cả khi lỗi, retry không tạo lại và reject sai password/customer collision thay vì promote/reset. Đây là stub ORM, cần Saleor image thật để xác minh full ORM/token-cache behavior.

## Các invariant quan trọng

Django chính sách/CSRF/owner/revision vẫn là nguồn quyền; UI không tự bỏ guard. Lost response của order placement giữ client reference và reconcile, không tạo lại order mù. Shipping seeder đọc lại từng quan hệ trước khi tiếp tục; stateful provider buộc channel–warehouse và zone–channel đã lưu trước warehouse–zone, kể cả response mất sau mỗi native mutation. SDL-only tests không đủ kiểm ràng buộc này.

Kiểm dữ liệu fuzcake theo namespace/provenance và danh sách 200 persona hiện hành; catalog lấy từ JSON nguồn, giá theo card_idx × 10 VND. Chạy lại phải giữ credential, role, số dư, trạng thái và chỉnh sửa hợp lệ; không xóa dữ liệu ngoài namespace hoặc bịa verification/consent/payment/shipment/custody. Address/options chỉ bổ sung theo hợp đồng khi thiếu; giá native đã sửa được giữ. Fixture kiểm API tương thích cũ không phải dataset dùng cho fuzcake setup. Native image hashes/attribution và giới hạn fetch có các bài kiểm riêng.

## Xác minh tích hợp trước phát hành

Trên project Docker biệt lập có thể chủ động xóa dữ liệu, chạy fuzcake-setup mới, chạy lại, xác minh customer/seller login và native staff Dashboard; kiểm tất cả URL/process theo SERVICE_URLS. Thử stop/start/restart/down/up với các UI được cấu hình. Backup/restore dữ liệu vào môi trường khôi phục riêng; kiểm role migration trên bản sao database cũ. Khi đã chấp nhận xóa project thử nghiệm, chạy destroy --yes hai lần rồi fuzcake-setup lại. Không dùng chuỗi destructive này trên dữ liệu cần giữ.

Kiểm riêng PostgreSQL concurrency, worker/outbox, native checkout/creation, carrier tracking links, browser desktop/mobile và proxy/media/CSRF. Không coi snapshot native status hoặc mô phỏng auction là tiền/chứng từ/physical custody thật. Khi ghi kết quả kiểm, nêu công cụ nào không có, test nào skip và provider nào dùng fixture.


Seller-order provider fixture bỏ variant khỏi core CREATE/READ/FIND và chỉ trả identity proof cho PROOF_READ, tương ứng selection thực. Seller refresh regression kiểm chứng dùng document đầy đủ và vẫn chặn thay đổi mapping thật. Inbox tests kiểm counts/search riêng từng store, không gọi native từ read-only list, cùng UI default inbox, cursor/filter, refreshed confirmation, mapping-error recovery và polling pause khi mở form.


Seller handover regression gửi chính generated mutation qua Django GraphQL endpoint với trackingNumber="425636", handoverReference="3456"; kiểm HTTP 200, tiền gross trả đầy đủ và hãng tự lấy từ checkout snapshot. Tests chặn đổi hãng, thiếu reference, đổi payload cùng nonce và duplicate shipment; client contract tests kiểm amount/currency của unitPrice/totalPrice trong cả list và mutation selections.

## Kiểm công cụ tài liệu và source ZIP

Từ root, chạy regression theo phạm vi tooling:

```bash
python -m unittest discover -s scripts -p 'test_documentation.py'
python -m unittest discover -s scripts -p 'test_source_package.py'
python scripts/check_docs.py
```

Documentation regressions kiểm phạm vi tài liệu sản phẩm, đường dẫn alias và tài nguyên liên kết. Release export phải tự đầy đủ, không có link đến file bị loại; output cũ không được dùng để che thiếu tài liệu. Source-package tests kiểm member set/bytes/CRC, giữ template/migration/lockfile/giấy phép và loại env thật/database/upload/cache. Đây là kiểm tooling, không thay suite nghiệp vụ hoặc native runtime.


## Kiểm mô-đun Brand Library

Tại frontend-fuzcake-v1, chạy `npm test`, `npm run build`, `npm run check:assets`; khi có API fuzcake thật và server frontend thì chạy `npm run test:browser`. `npm run export:namecards` tái xuất ảnh sau khi thay typography/bố cục. [Hướng dẫn](frontend-fuzcake-v1/BRAND_LIBRARY.md) nêu phiên bản Node, proxy, browser và cách kiểm bản production preview. Browser kiểm API thật cho luồng bình thường, chỉ intercept rõ các ca lỗi/tải; không suy test UI thành kiểm chứng thanh toán hoặc toàn marketplace.

## Kiểm catalog và giỏ hàng mới

Tại frontend-fuzcake-v1, `npm test`, `npm run build` và `npm run check:assets` bao gồm API/state/UI của catalog và giỏ. Chúng không thay kiểm trình duyệt hoặc Saleor thật. Backend chạy `python manage.py test apps.commerce apps.core.tests --noinput` trong môi trường kiểm đã cấu hình; test_cart_boundary có bài hai connection cần PostgreSQL, còn test_cancellation_migration chỉ nâng/hạ schema của database test do Django tạo.

Hai suite browser backend là `apps.catalog.tests.test_public_browser` và `apps.commerce.tests.test_cart_browser`. Mặc định chúng skip. Bật riêng RUN_FUZCAKE_CATALOG_BROWSER=1 cho đọc công khai và RUN_FUZCAKE_CART_BROWSER=1 cho thao tác giỏ; truyền FUZCAKE_NATIVE_CATALOG_FIXTURE là đường manifest JSON từ native_public_fixture.py. Suite tự mở Django LiveServer và Vite 5180, dùng Node/dependencies của frontend mới và Chromium. Không chạy đồng thời hai Vite test trên cùng port.

Native fixture nằm tại backend/apps/catalog/tests/native_public_fixture.py, chỉ chạy trong image Saleor pin hiện hành với PostgreSQL/Redis riêng. Script yêu cầu database URL có tên fuzcake_native_catalog, đọc JSON nguồn tại /checks/cards.json và tạo channel studio-vnd cùng các sản phẩm mới. Nếu muốn kiểm artwork gốc, đặt ảnh nguồn được phép dùng ở /checks/card.webp; ảnh chỉ ở media của container kiểm. Chạy fixture đúng một lần trên database mới, lưu stdout JSON thành manifest. API Saleor phục vụ tại 127.0.0.1:18544/graphql/ theo cấu hình cố định của suite; không gắn cổng đó vào Saleor deployment đang dùng.

Suite giỏ có native checkout create/update/delete thực, bao gồm giữ phản hồi sau commit rồi cắt kết nối để kiểm recovery. Vì vậy chỉ bật với môi trường có thể xóa và không chứa người dùng/đơn/tiền cần giữ. Nó không tạo order/payment hoặc dùng credential app để bỏ qua stock. Account/store/binding thuộc database test Django mới; không gọi fuzcake setup và không lấy dữ liệu builtin cũ.

CATALOG_UI_SCREENSHOTS và BAG_UI_SCREENSHOTS chọn thư mục ảnh đầu ra, nên trỏ vào thư mục kiểm riêng khi chạy regression để giữ bằng chứng cũ. Ảnh tham chiếu che artwork nguồn nếu có; không suy ảnh fixture một pixel ở pha gallery kiểm có nhãn thành ảnh thẻ thật. Báo cáo từng lần chạy phải phân biệt browser/native cart, provider stub của cancellation và PostgreSQL migration/row lock.

## Kiểm tìm kiếm nâng cao Customer

Backend apps.catalog.tests.test_advanced_search và apps.stores.tests.test_directory_search kiểm bounds/Decimal, query native theo SDL pin, currency công khai, visibility/country/display name, sort và cursor gắn điều kiện với count toàn tập. Quy tắc CountryCode dùng chung ở apps/core/countries.py; commerce/checkout_countries.py giữ import tương thích. Kiểm checkout/cart khi thay vùng dùng chung này.

Bật RUN_FUZCAKE_SEARCH_BROWSER=1 và truyền FUZCAKE_NATIVE_CATALOG_FIXTURE để chạy apps.catalog.tests.test_search_browser trên cùng Saleor/PostgreSQL/Redis cô lập được mô tả ở phần native fixture bên trên. Suite tự mở Vite 5180/LiveServer và kiểm giá/stock/sort/filter thật, URL/back/reload, form lỗi, panel trong viewport, Escape/focus và phục hồi chỉ đọc. Không chạy đồng thời các suite Vite trên cùng port. SEARCH_UI_SCREENSHOTS chọn đầu ra; mặc định documents/references/search-ui. CATALOG_UI_SCREENSHOTS và BAG_UI_SCREENSHOTS nên trỏ ra thư mục riêng khi hồi quy để giữ bằng chứng cũ. Pha lỗi kết nối được intercept có nhãn; không thay catalog bằng fixture khi native lỗi.

## Kiểm backend dùng chung và lệnh phục hồi

apps.core.tests.test_builtin_profile tạo env tạm từ template, nạp bootstrap và fuzcake bằng process mới, dùng settings/policy/schema thật và Django check. Không kế thừa policy từ process kiểm để che lỗi profile. Suite không seed deployment hoặc chứng minh đã chạy toàn bộ stack Docker. scripts/test_fuzcake_configuration.py kiểm profile thiếu/hỏng/trùng key, một lần thay atomic, lỗi filesystem giữ file gốc, secret/permission và rerun giữ nguyên byte.

scripts/test_cli.py kiểm bootstrap không tự đổi profile/seed, alias và --api-only, option sai bị chặn, cùng các lệnh phục hồi frontend không phụ thuộc selector hỏng. Docker trong suite này là stub; các bài Compose khác chỉ resolve model. PowerShell cần shell tương ứng để chạy tests AST/lifecycle. Chạy toàn backend bằng PostgreSQL riêng theo lệnh test apps; ghi rõ opt-in browser nào skip và provider/native nào dùng fixture. Không lấy test pass làm bằng chứng mọi chức năng đích đã có backend.

## Kiểm API sổ địa chỉ

Chạy `python manage.py test apps.accounts.tests.test_address_book apps.accounts.tests.test_default_address apps.accounts.tests.test_address_concurrency --noinput` trong môi trường kiểm riêng. Bộ kiểm gồm owner/profile/credential, filter/count/cursor theo phạm vi, default độc lập với trang, guard timestamp và rollback khi dữ liệu không hợp lệ. Bài hai editor cần PostgreSQL với hai connection thật; SQLite skip bài này. Đọc addressBook không được tạo cart/order/activity hoặc thay địa chỉ mặc định.

Khi xuất gói phân phối, dùng --release theo [SCRIPTS](SCRIPTS.md) và chạy checker trên cây đã xuất. Kiểm đủ nội dung và link sau khi loại file; không lấy việc link có thật trong checkout làm bằng chứng gói đã tự đủ. Dùng thư mục output mới/trống thay vì xóa một output không rõ nguồn.

## Nghiệm thu đấu giá và SCO

Bộ tests auctions kiểm cả ba policy, stock intent, owner/revision/digest, deadline, SCO, chuyển bảo đảm sang order, unknown/replay, evidence, bồi thường, phí và refund. PostgreSQL kiểm các khóa cạnh tranh và migration. Adapter fixtures có selection đúng SDL pin, không thay bằng chứng chạy native.

Trên stack Docker biệt lập có thể xóa dữ liệu, kiểm thêm Saleor pin giữ 1 trên kho 3, mua thường tối đa 2, tranh lượng cuối, giữ qua tuổi cleanup, đổi người nhận checkout và chuyển reservation sang allocation. Cố ý làm mất phản hồi sau native commit rồi reconcile cùng reference. Kiểm native price thay đổi sau preflight, giữ credit trong review, hủy có đồng thuận và hoàn khoản gốc cùng phần dư. Các mốc giao nhận dùng dữ liệu kiểm thử phải ghi rõ nguồn giả lập.

Backup phối hợp app/Saleor khi writer đã dừng, restore sang hai database riêng và kiểm cùng UUID/checkout/order/ledger trước mở writer. Reverse migration không được xóa lịch sử mới để ép test hoặc hạ phiên bản.

[Navigation](NAVIGATION.md)

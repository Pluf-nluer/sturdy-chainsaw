[🧭 Điều hướng tài liệu](../NAVIGATION.md)

# Module, function and API map

Bản đồ ranh giới nghiệp vụ và điểm tra cứu. GraphQL là endpoint `/graphql/` của fuzzy-pancake; Saleor là endpoint
riêng chỉ server gọi bằng app token phù hợp. API được khai báo không đồng nghĩa integration bên ngoài đã
được xác thực. Giới hạn của mỗi module và quyền riêng vẫn áp dụng dù field có trong SDL.

## Tham chiếu đầy đủ từ mã nguồn

| Nội dung | Nguồn |
|---|---|
| Mọi query, argument, default và selection ví dụ | [GRAPHQL_QUERY_REFERENCE](GRAPHQL_QUERY_REFERENCE.md) |
| Mọi mutation, argument, default và selection ví dụ | [GRAPHQL_MUTATION_REFERENCE](GRAPHQL_MUTATION_REFERENCE.md) |
| Mọi object, input, enum và scalar GraphQL | [GRAPHQL_TYPE_REFERENCE](GRAPHQL_TYPE_REFERENCE.md) |
| Schema fuzzy-pancake dạng máy đọc | [schema.graphql](graphql/schema.graphql) |
| Models, attributes, relations, constraints, permissions | [MODEL_REFERENCE](MODEL_REFERENCE.md) |
| Từng module policy, env và default template | [POLICY_REFERENCE](POLICY_REFERENCE.md) |
| Mã lỗi domain và thông báo mặc định | [ERROR_REFERENCE](ERROR_REFERENCE.md) |
| Session/CSRF/transport | [API_GUIDE](API_GUIDE.md) |
| HTTP không phải GraphQL | [HTTP_API_REFERENCE](HTTP_API_REFERENCE.md) |

## Module và chức năng

| Namespace | Đối tượng / chức năng | Contract chính |
|---|---|---|
| accounts | Account, session, profile, password/email, address, admin account status, identity submission/evidence | [ACCOUNTS](modules/ACCOUNTS.md), [ACCOUNT_ACCESS](modules/ACCOUNT_ACCESS.md), [PLATFORM_ACCOUNT_IDENTITY](modules/PLATFORM_ACCOUNT_IDENTITY.md), [ADDRESS_BOOK](modules/ADDRESS_BOOK.md), [ACCOUNT_ADMINISTRATION](modules/ACCOUNT_ADMINISTRATION.md), [IDENTITY_REVIEW](modules/IDENTITY_REVIEW.md), [IDENTITY_EVIDENCE](modules/IDENTITY_EVIDENCE.md) |
| stores | Store profile/logo/visibility, seller application/review/history, pause và suspension độc lập | [STORES](modules/STORES.md), [SELLER_ONBOARDING](modules/SELLER_ONBOARDING.md), [SELLER_APPLICATION_HISTORY](modules/SELLER_APPLICATION_HISTORY.md), [STORE_STATUS](modules/STORE_STATUS.md), [STORE_LOGOS](modules/STORE_LOGOS.md) |
| catalog | Native product browsing/discovery, favorites, managed product/variant/price/image/stock, review/reply | [CATALOG](modules/CATALOG.md), [PRODUCT_MANAGEMENT](modules/PRODUCT_MANAGEMENT.md), [PRODUCT_HIGHLIGHTS](modules/PRODUCT_HIGHLIGHTS.md), [FAVORITES](modules/FAVORITES.md), [SELLER_REVIEWS](modules/SELLER_REVIEWS.md) |
| commerce.cart/checkout | Native checkout capability, delivery quote, address selection, cart availability guards | [SHOPPING_CART](modules/SHOPPING_CART.md), [CHECKOUT_PREPARATION](modules/CHECKOUT_PREPARATION.md), [CART_AVAILABILITY](modules/CART_AVAILABILITY.md) |
| commerce.orders | Durable placement intent, native order binding/history, unknown outcome reconciliation | [ORDER_PLACEMENT](modules/ORDER_PLACEMENT.md) |
| commerce.seller_orders/delivery | Seller slice, preparation, handover, native shipment observation và customer receipt | [SELLER_ORDERS](modules/SELLER_ORDERS.md), [ORDER_DELIVERY](modules/ORDER_DELIVERY.md), [MANUAL_OPERATIONS](modules/MANUAL_OPERATIONS.md) |
| commerce.cancellations | Customer/seller inquiry, admin review, durable native cancellation execution | [ORDER_CANCELLATIONS](modules/ORDER_CANCELLATIONS.md), [ORDER_GOVERNANCE](modules/ORDER_GOVERNANCE.md) |
| commerce.order_governance | Counterparty consent, private complaints/replies, custody ledger và release/refund conditions | [ORDER_GOVERNANCE](modules/ORDER_GOVERNANCE.md), [HELD_TRANSFERS](modules/HELD_TRANSFERS.md) |
| commerce.cod/payments | Cash entry/correction, native manual COD accounting, payment overview, VNPAY sandbox | [COD_COLLECTIONS](modules/COD_COLLECTIONS.md), [COD_NATIVE_POSTING](modules/COD_NATIVE_POSTING.md), [PAYMENT_OVERVIEW](modules/PAYMENT_OVERVIEW.md), [VNPAY_SANDBOX](modules/VNPAY_SANDBOX.md) |
| conversations | Public product comments/replies, block preferences và moderation | [PRODUCT_COMMENTS](modules/PRODUCT_COMMENTS.md), [COMMENT_BLOCKING](modules/COMMENT_BLOCKING.md) |
| buying_requests | Public buying request, private seller proposal, source moderation/report | [BUYING_REQUESTS](modules/BUYING_REQUESTS.md), [BUYING_MESSAGE_REPORTS](modules/BUYING_MESSAGE_REPORTS.md), [BUYING_MESSAGE_MODERATION](modules/BUYING_MESSAGE_MODERATION.md) |
| moderation | Private allegations, decisions và scoped source context | [VIOLATION_REPORTS](modules/VIOLATION_REPORTS.md), [CONTEXT_REPORTS](modules/CONTEXT_REPORTS.md) |
| grading | Package guide, submission, intake images/versions, outbound/return batches, results/decisions, domestic return, support/progress | [GRADING_SERVICE_GUIDE](modules/GRADING_SERVICE_GUIDE.md), [GRADING_SUBMISSIONS](modules/GRADING_SUBMISSIONS.md), [GRADING_RECEIPTS](modules/GRADING_RECEIPTS.md), [GRADING_BATCHES](modules/GRADING_BATCHES.md), [GRADING_RETURN_BATCHES](modules/GRADING_RETURN_BATCHES.md), [GRADING_RESULTS](modules/GRADING_RESULTS.md), [GRADING_RETURNS](modules/GRADING_RETURNS.md), [GRADING_CASES](modules/GRADING_CASES.md), [GRADING_SHIPMENT_CASES](modules/GRADING_SHIPMENT_CASES.md), [GRADING_PROGRESS](modules/GRADING_PROGRESS.md) |
| warehouse | Holding terms, custody intake, extension review, handover và owner confirmation | [WAREHOUSE](modules/WAREHOUSE.md) |
| grading.listings | Owner intent, manual review và draft product cho thẻ grading | [GRADING_LISTINGS](modules/GRADING_LISTINGS.md) |
| auctions | Seller configuration/review/publication/follow; isolated local bid/guarantee simulator và withdrawal inquiry | [AUCTION_PLANS](modules/AUCTION_PLANS.md), [AUCTION_PREVIEWS](modules/AUCTION_PREVIEWS.md), [AUCTION_SIMULATION](modules/AUCTION_SIMULATION.md), [BID_WITHDRAWALS](modules/BID_WITHDRAWALS.md) |
| activity | Explicit consent/events/history/statistics, SQLite riêng, không tracking ngầm | [ACTIVITY](modules/ACTIVITY.md), [ACTIVITY_API_DESIGN](modules/ACTIVITY_API_DESIGN.md) |
| reporting | Read-only owner/store/platform cached aggregates | [ORDER_REPORTING](modules/ORDER_REPORTING.md) |
| legal | Công bố chính sách, archive bất biến, consent đúng version khi đăng ký và biên nhận riêng | [LEGAL_POLICIES](modules/LEGAL_POLICIES.md) |
| core | Error registry, config/public policy, health, access/CSRF, maintenance/provisioning commands | [CONFIGURATION](CONFIGURATION.md), [ERRORS](ERRORS.md), [LOCAL_DEVELOPMENT](LOCAL_DEVELOPMENT.md), [SALEOR_INTEGRATION](SALEOR_INTEGRATION.md) |
| payments, fulfilment, grading_ai | Namespace dành cho adapter hoặc ranh giới riêng; không suy có API từ thư mục package | Chỉ operation được khai báo trong schema mới có contract; online-payment/AI feature gate trả lỗi rõ khi không khả dụng |

## Đọc thuộc tính và tác dụng phụ

GraphQL `!` chỉ kiểm nullability. req/opt/def, default và field type ở bộ tham chiếu được sinh từ schema;
bounds, consent, state machine, ownership, secret projections và retry retention ở contract module.
Các trường ID công khai là ID local/public handle đã quy định, không mặc định là native capability.
GenericScalar là JSON có cấu trúc domain, không mở quyền gửi field bất kỳ để thay cấu hình server.

Query chỉ đọc không được tự gọi thao tác ghi tiền/custody/grade. Các refresh có tên mutation có thể đọc
native và cập nhật cache cục bộ; không suy refresh là native mutation. Module MANUAL/DEMO/sandbox giữ
source và isDemo riêng. Audit nghiệp vụ không phải collector activity.

Mọi thay đổi API cần cập nhật schema Python, contract module và chạy `scripts/export_contracts.py` để đồng
bộ SDL/tham chiếu/API modules. Không sửa tài liệu sinh tự động như một cách thêm API không có implementation.

## Điều phối fuzcake Delivery

Luồng courier riêng: [FUZCAKE_DELIVERY](modules/FUZCAKE_DELIVERY.md) cấp mã/phí, lấy hàng và ghi nhận hành trình bởi Admin fuzcake.

## Đánh giá sản phẩm sau mua

[PRODUCT_REVIEWS](modules/PRODUCT_REVIEWS.md) là hợp đồng backend đánh giá sản phẩm theo receipt, phản hồi seller và quản trị hiển thị; các API này dùng chung cho hai profile.

## Mua hàng bằng credit fuzcake

[WALLET_ORDER_PAYMENTS](modules/WALLET_ORDER_PAYMENTS.md) nối order native với khoản giữ credit fuzcake riêng; không trộn vào sổ held transfer hoặc native charges.

[WALLET_STATEMENT](modules/WALLET_STATEMENT.md) mô tả các API đọc giao dịch, khoản giữ của ví, liên kết order/auction/SCO và đối soát local cùng command operator chỉ đọc.


## Nhắn tin riêng và media

[DIRECT_MESSAGES](modules/DIRECT_MESSAGES.md) mô tả hội thoại hai bên, nguồn liên hệ, sửa/trích dẫn, hộp thư/read/block, upload filesystem, quyền đọc file, retention và phục hồi kết quả gửi.

## GradeSubmit

Namespace `grading.journey`, `journey_owner`, `journey_publication` giữ timeline, signed preview, scoped Persona delegation, anonymous publication observation và cleanup. Models GradeSubmitJourney/Command/Event có migration và permission riêng; [GRADESUBMIT](modules/GRADESUBMIT.md) là hợp đồng scope, consent, cap và nâng cấp.

[🧭 Điều hướng tài liệu](../NAVIGATION.md)

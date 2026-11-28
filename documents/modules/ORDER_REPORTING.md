[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Cached order and store sales overviews

`apps.reporting` cung cấp tổng quan đơn cho admin và thống kê theo thời gian cho chính gian hàng. Báo cáo chỉ đọc cache nghiệp vụ fuzzy-pancake, không gọi Saleor/ngân hàng/carrier khi query, không refresh ngầm hoặc ghi activity. `source=CACHED_SALEOR_ORDER_OBSERVATIONS`, `settlementVerified=false`: đây không phải báo cáo đối soát ngân hàng, tiền đã về tài khoản, lợi nhuận hoặc payout người bán.

## Phạm vi và thời gian

Admin active cần role ADMIN và permission riêng `commerce.view_order_reports`; quyền manage products/orders/cancellations không tự cấp quyền này. Seller active cần role SELLER và Store của chính mình. Không nhận userId/storeId tùy chọn, không có API public/anonymous, không cho admin dùng seller query để chọn store bất kỳ. Seller vẫn được xem lịch sử store tạm nghỉ/suspended; account inactive bị chặn. Contacts/địa chỉ, customer ID, order ID, native capabilities, tên sản phẩm hoặc dữ liệu store khác không xuất trong report.

| Query | Input req | Kết quả |
| --- | --- | --- |
| `adminOrderOverview` | dateFrom:Date!, dateTo:Date! | Cohort local intents/orders toàn fuzzy-pancake trong quyền admin |
| `myStoreSalesOverview` | dateFrom:Date!, dateTo:Date! | Chỉ native-proven historical entitlements của seller/store hiện tại |

dateFrom inclusive, dateTo **exclusive**, tính theo reporting.time_zone. Ví dụ 2026-11-01 → 2026-12-01 là các ngày tháng 11 ở múi giờ report. Cả hai bắt buộc, không mặc định/null; dateTo phải sau dateFrom, phạm vi không vượt max_days. Timezone do server cấu hình, client không override. Ngày rỗng vẫn có daily item với currencyGroups=[]; không tạo tiền giả cho currency không có order.

`timeBasis=LOCAL_ORDER_INTENT_CREATED_AT`: cohort dùng OrderPlacement.created_at (lúc ghi intent local), không phải native creation/payment/refund/handover event time. Các giá trị phản ánh **snapshot mới nhất đã được cxtra đọc** của những đơn trong cohort đó. Đơn tháng trước được thanh toán hôm nay không trở thành dòng tiền tháng này trong report này. Demo/cancellation counts cũng gắn với cohort đơn, không phải số sự kiện phát sinh đúng ngày đó.

Không scan toàn bộ order của Saleor: đơn tạo ngoài fuzzy-pancake/chưa có local link không nằm trong báo cáo. Seller chỉ có entitlements đã prove; unknown/legacy/native-unmanaged store ownership không được đoán hoặc tự backfill. `ONLY_CXTRA_ORDER_COHORT` luôn được trả, seller còn có `ONLY_PROVEN_STORE_ORDERS`.

## Currency groups và định nghĩa tiền

Không có tổng gộp tiền khác currency hoặc FX ngầm. `currencyGroups` chứa một item/currency, sort mã tiền tệ; `daily[].currencyGroups` cùng định nghĩa. Số tiền là GraphQL Decimal (serialize string), tính bằng Decimal và trap inexact, không float. Dữ liệu cache invalid/precision không thể cộng chính xác trả REPORT_DATA_UNAVAILABLE, không tự làm tròn hoặc trả 0.

| Trường group | Định nghĩa |
| --- | --- |
| currency / orderCount | Currency của native-bound order / số order đã biết tồn tại, không intent UNKNOWN/REJECTED |
| observedGrossValue | Admin: tổng current native order.total.gross, **gồm shipping**, kể cả các order canceled/returned để mô tả giá trị cohort. Seller: tổng own line.totalPrice.gross, **không phân bổ shipping**, chỉ khi line snapshot cùng native version |
| fullyPaidOrderCount | isPaid=true, chargeStatus FULL/OVERCHARGED và native status UNCONFIRMED/UNFULFILLED/PARTIALLY_FULFILLED/FULFILLED |
| fullyPaidOrderGrossValue | Tổng gross value theo basis trên của subset fullyPaidOrderCount; không phải net revenue, số tiền phân bổ partial payment hoặc payout |
| observedNativeChargedAmount | Chỉ admin: tổng order.totalCharged native đang quan sát cho cohort; seller luôn null để tránh phân bổ/shared-money sai |
| lineQuantity | Tổng quantity native hiện đang quan sát; seller chỉ own slice. Bao gồm canceled/returned quantities theo statusCounts, **không phải net số lượng đã bán sau return** |
| partiallyChargedOrderCount | chargeStatus PARTIAL, không tự chia tiền cho store hoặc coi là fully paid |
| returnedOrderCount | Native RETURNED/PARTIALLY_RETURNED |
| paymentReviewOrderCount | Native return, chargeStatus không biết hoặc isPaid/chargeStatus không nhất quán |
| statusCounts | List {status,count} theo native status; không đồng nhất với seller demo stage |
| staleOrderCount | observedAt cũ hơn max_snapshot_age_hours lúc sinh report |
| missingLineSnapshotCount | Seller order thiếu own current line snapshot |
| missingPaidLineSnapshotCount | Trong subset fully paid, thiếu own current line snapshot |

Native charged amount của canceled/returned order vẫn là quan sát do Saleor trả, không suy đã hoàn tiền/tiền đã về ngân hàng. isPaid=true nhưng chargeStatus NONE/PARTIAL không tính fully paid. FULL/OVERCHARGED nhưng isPaid=false cần review. Returned/partially returned/canceled/expired/draft không vào fully-paid gross subset, kể cả cờ isPaid còn true. Không tính net refunds, fees, commissions, taxes payable, lợi nhuận hoặc số tiền thực nhận.

`grossValueBasis` admin là ORDER_TOTAL_GROSS_INCLUDING_SHIPPING, seller là OWN_LINE_TOTAL_GROSS_EXCLUDING_SHIPPING. Không so trực tiếp seller sum với admin total để suy tiền shipping hoặc payout. Order discount/tax/line values lấy từ cache native, không tự tính lại giá theo catalog hiện tại.

## Store slice cache và thiếu dữ liệu

Native order create/explicit refresh đã có trong [ORDER_PLACEMENT](ORDER_PLACEMENT.md) và các cache writer giữ một own-line observation trên entitlement, gồm lineSnapshot và lineSnapshotUpdatedAt private. Quan hệ historical store/seller/quantity vẫn không đổi. Chỉ ghi line facts khi product/variant/quantity khớp checkout snapshot; khi mapping native thay đổi hoặc mất variant thì bỏ current line facts, giữ entitlement lịch sử.

Reports dùng line facts tại đúng native updatedAt của OrderPlacement.snapshot. Với dữ liệu cũ, có thể dùng SellerOrderWork snapshot đã prove nếu cùng version. Không có hoặc version lệch: missingLineSnapshotCount tăng, **observedGrossValue và lineQuantity của cả currency group thành null**, không cộng phần biết rồi gọi là tổng đầy đủ. Fully-paid gross chỉ thành null nếu thiếu line của một fully-paid order; nếu cohort không có fully-paid order, giá trị 0 vẫn là đúng.

Đơn cũ sau migration không tự có line facts. Dùng refreshMyOrder/refreshMySellerOrder theo scope hiện có để đọc native tường minh; report query không làm thay bước đó. Giới hạn current facts và backend native visibility cần kiểm tra khi triển khai thực. Không ghi dữ liệu user activity khi đọc/refresh nghiệp vụ.

## Metadata, nghiệp vụ demo và chất lượng

Report trả scope PLATFORM/MY_STORE, storeId nullable, dateFrom/dateTo/timeZone/timeBasis/source/grossValueBasis, generatedAt, observedFrom/observedTo nullable (min/max order observedAt), orderCount và currencyGroups/daily/warnings. Không có data: orderCount=0, currencyGroups=[], observation range=null, daily vẫn đủ các ngày yêu cầu.

| Trường tổng quan | Ý nghĩa |
| --- | --- |
| intentCount | Admin: toàn bộ local intents trong cohort; seller null |
| unresolvedIntentCount | Admin: SUBMITTING/UNKNOWN, không khẳng định đã thất bại hay chưa có order native; seller null |
| rejectedIntentCount | Admin: intent REJECTED, không cộng tiền/order count; seller null |
| demoHandoverCount | Số SellerOrderWork HANDED_OVER thuộc cohort; seller chỉ own store, admin gồm mọi slice |
| sandboxSucceededAttemptCount | Admin: số SandboxPayment SUCCEEDED thuộc cohort; seller null; **không cộng vào bất kỳ monetary total native nào** |
| ordersOnCancellationHold | Số order distinct có active inquiry; seller chỉ customer hold hoặc own entitlement hold, không xem inquiry của store khác |
| coverageComplete | Không unresolved native intent (admin) và không thiếu own line snapshot (seller) trong scope đã chọn; không chứng minh freshness/marketplace completeness/settlement |
| settlementVerified | Luôn false; không có bank reconciliation hoặc real-settlement verification |

Warnings: ONLY_CXTRA_ORDER_COHORT, ONLY_PROVEN_STORE_ORDERS, UNRESOLVED_ORDER_INTENTS, STALE_NATIVE_OBSERVATIONS, MISSING_CURRENT_STORE_LINES, PAYMENT_OR_RETURN_REQUIRES_REVIEW. Đây là metadata của kết quả đã tính được, không giả lập dữ liệu chưa có. Native facts có thể stale dù coverageComplete=true; đọc staleOrderCount/observation range/warnings riêng.

Demo shipment picked-up/delivered, seller HANDED_OVER và VNPAY sandbox success không thay native payment/fulfillment. Native order status/charges chỉ đến từ native snapshot. Query report cũng không chạy cleanup/cancel/settlement hoặc tạo notification ngoài hệ thống.

## Ví dụ

```graphql
query {
  adminOrderOverview(dateFrom: "2026-11-01", dateTo: "2026-12-01") {
    scope timeZone timeBasis source grossValueBasis
    orderCount intentCount unresolvedIntentCount rejectedIntentCount
    coverageComplete warnings observedFrom observedTo settlementVerified
    demoHandoverCount sandboxSucceededAttemptCount ordersOnCancellationHold
    currencyGroups {
      currency orderCount observedGrossValue fullyPaidOrderCount
      fullyPaidOrderGrossValue observedNativeChargedAmount lineQuantity
      staleOrderCount paymentReviewOrderCount statusCounts { status count }
    }
    daily { date currencyGroups { currency orderCount observedGrossValue } }
  }
}
```

```graphql
query {
  myStoreSalesOverview(dateFrom: "2026-11-01", dateTo: "2026-12-01") {
    storeId source grossValueBasis coverageComplete warnings
    currencyGroups {
      currency orderCount lineQuantity observedGrossValue
      fullyPaidOrderGrossValue missingLineSnapshotCount
    }
    daily { date currencyGroups { currency orderCount lineQuantity } }
  }
}
```

## Giới hạn, quyền và triển khai

Một query chỉ đọc tối đa max_orders local intents (admin) hoặc entitlements (seller) trong date window. Đọc thêm một record để phát hiện vượt cap rồi trả REPORT_SCAN_LIMIT: không truncate âm thầm hoặc làm báo cáo thiếu vẫn báo thành công. Chọn khoảng ngắn hơn khi vượt cap. Index created_at/id phục vụ cohort query; chưa có materialized analytics, data warehouse hoặc scheduled synchronization.

Monetary aggregates dùng một batch order snapshot đã load; auxiliary demo/hold counts là query khác tại lúc request. Không hứa một global repeatable-read snapshot xuyên các hệ thống. Output generatedAt không biến cache thành live Saleor data. PostgreSQL concurrency, Docker và native payment adapter thật cần được kiểm chứng riêng; tests SQLite/key giả không chứng minh settlement.

Merge template qua devctl init, giữ env/secrets/data, devctl up áp dụng commerce migration 0008. Migration thêm permission/index và nullable seller line facts; không gọi native để backfill hoặc tạo giao dịch. Quyền mới không tự gán account cũ. App reporting chỉ có service/schema/tests, không tạo ledger tài chính hoặc frontend.

| Biến POLICY_REPORTING_* | Mặc định template | Giới hạn |
| --- | --- | --- |
| ENABLED | true | boolean |
| MAX_DAYS | 366 | 1..366 |
| MAX_ORDERS | 2000 | 1..10000 |
| MAX_SNAPSHOT_AGE_HOURS | 24 | 1..8760; chỉ là cảnh báo, không tự refresh |
| TIME_ZONE | Asia/Ho_Chi_Minh | UTC, Asia/Ho_Chi_Minh hoặc Asia/Bangkok |

Biến policy phải có và không rỗng/null. backend/config/modules/reporting.toml ánh xạ env qua validated policy; publicConfig.orderReporting xuất các trường trên; publicConfig.reporting hiện có vẫn dành cho báo cáo vi phạm và giữ nguyên hợp đồng. Client không override max/permission/timezone/source và không chọn store khác.

REPORT_SCAN_LIMIT: range vượt cap, không có partial success. REPORT_DATA_UNAVAILABLE: cache/amount/currency/quantity/precision không thể tính đúng, cần explicit refresh hoặc operator kiểm tra. AUTH_REQUIRED/AUTH_FORBIDDEN/NOT_FOUND/FEATURE_DISABLED/VALIDATION_INVALID theo registry chung; không dùng số 0 để che một lỗi dữ liệu hoặc quyền.

## Không gian báo cáo shop của Admin fuzcake

Khi FUZCAKE_ENABLED bật, active ADMIN có bản ghi Persona do seed fuzcake tạo có thể đọc báo cáo MY_STORE cho Store thuộc chính mình. Kiểm Persona lấy từ database, không suy từ email, username hoặc role UI. Bộ lọc owner và historical entitlement giữ nguyên; không mở tham số chọn shop/người bán khác. Ngoài profile hoặc khi thiếu Persona, đường này vẫn yêu cầu SELLER như hợp đồng trước. Báo cáo PLATFORM tiếp tục yêu cầu ADMIN và permission commerce.view_order_reports riêng; Persona không cấp permission đó.

[Navigation](../../NAVIGATION.md)

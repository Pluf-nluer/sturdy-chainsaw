[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Tổng hợp nguồn trạng thái thanh toán của người mua

`apps.commerce.payment_overview` trả một view riêng tư của order owner, gồm native Saleor snapshot, sổ thu COD và VNPAY sandbox. Đây là API đọc dữ liệu hiện hữu; không cộng ba nguồn thành “tổng đã trả”, không tự tính số tiền còn nợ, không ghi paid/refund/cash correction hoặc tạo payment. Sandbox thành công không trở thành thanh toán thật; cash RECORDED không thay isPaid của Saleor.

## Quyền và nguồn dữ liệu

Caller active, orders.history_enabled và payment_overview.enabled bật, order phải thuộc chính caller và state CREATED/CREATED_REVIEW_REQUIRED. Role ADMIN/SELLER, seller entitlement và các quyền xem COD của admin không mở quyền truy vấn order người khác qua API `my*` này. Không nhận native order ID, checkout ID hay user ID từ client.

| Thành phần | source | Ý nghĩa |
| --- | --- | --- |
| native | SALEOR_CACHED_ORDER | isPaid, chargeStatus, orderStatus, total và totalCharged được quan sát từ Saleor |
| codCash | ADMIN_COD_CASH_RECORD | Admin đã ghi thu tiền mặt hoặc đã sửa một entry nhập sai; không phải xác nhận ngân hàng |
| vnpaySandbox | VNPAY_SANDBOX | Thống kê các lượt thử sandbox của order owner, luôn isDemo=true |

Root có orderId/placementState/originalTotal/source=OWNER_PAYMENT_OVERVIEW/asOf và các cờ hướng dẫn. originalTotal là tổng COD gốc của placement, **không phải balanceDue**. Hai nguồn thực tế có isDemo=false nhưng thể hiện các quan sát độc lập, không bảo đảm chúng tương ứng hai lần thu tiền khác nhau.

Owner view không có email/địa chỉ, native IDs, chứng từ UUID, actor, staff note, cash message, tracking, signed payment URL, merchant/bank/PSP transaction reference hoặc callback payload. Muốn xem message/history đã lược bỏ staff fields, dùng [COD_COLLECTIONS](COD_COLLECTIONS.md) hoặc [VNPAY_SANDBOX](VNPAY_SANDBOX.md) với gate/scope riêng.

## Availability và thời gian

| availability | Ý nghĩa và dữ liệu |
| --- | --- |
| AVAILABLE | Nguồn được phép đọc và projection hợp lệ; cash NOT_RECORDED hoặc sandbox attemptCount=0 chỉ xuất hiện khi thực sự đã đọc không thấy record |
| STALE | Chỉ native: cache quá max_snapshot_age_seconds, vẫn trả quan sát cũ có timestamp |
| DISABLED | Gate nguồn tắt; không đọc/xuất status, amount, ID hoặc count của nguồn đó |
| UNCONFIGURED | Sandbox bật nhưng credentials/gateway chưa đạt cấu hình; không giả không có attempt |
| SCAN_LIMIT | Lịch sử sandbox vượt cap; không trả count/tổng một phần |
| INVALID_DATA | Projection nguồn không hợp lệ; không trả financial fields suy đoán |

Source lỗi không làm mất source khác còn hợp lệ. GraphQL financial fields là nullable: khi nguồn không khả dụng, client không chuyển null thành unpaid, NOT_RECORDED hoặc count=0. DISABLED không nói rằng chưa từng thu tiền hay chưa từng có sandbox attempt. Cash gate dùng cod_collections.enabled; tắt manual_operations chỉ dừng ghi/sửa nên không giấu lịch sử cash. Sandbox gate dùng cùng kiểm tra enabled/credentials/gateway như sandbox API, không chỉ dựa vào một flag.

Native observedAt là lúc server đọc Saleor gần nhất, nativeUpdatedAt là lúc Saleor sửa order. Chỉ observedAt quyết định freshness: order lâu không thay đổi vẫn có thể vừa được đọc và AVAILABLE. Quan sát native có observedAt tương lai hoặc sai cấu trúc bị INVALID_DATA. RefreshRecommended=true khi native STALE/INVALID_DATA; không tự polling hoặc gọi provider trong query.

Cash collectedAt là thời điểm nhập trong record đã thu; updatedAt là lúc entry được ghi/sửa, voidedAt có khi VOIDED. Các giá trị đó không phải timestamp quyết toán ngân hàng. Sandbox observedAt là callbackAt của attempt mới nhất hoặc createdAt nếu chưa có callback. latestExpired chỉ cho biết cửa sổ attempt đã hết, **không** tự chuyển SUCCEEDED thành FAILED hoặc làm mất kết quả cũ.

## API

```graphql
query {
  myOrderPaymentOverview(orderId: "12") {
    orderId source asOf placementState
    originalTotal { amount currency }
    native {
      availability isDemo isPaid chargeStatus orderStatus
      total { amount currency }
      totalCharged { amount currency }
      observedAt nativeUpdatedAt
    }
    codCash {
      availability isDemo status revision
      amount { amount currency }
      collectedAt updatedAt voidedAt
    }
    vnpaySandbox {
      availability isDemo attemptCount
      pendingCount expiredPendingCount succeededCount failedCount reviewRequiredCount
      latestId latestStatus latestExpired latestAmount { amount currency } observedAt
    }
    refreshRecommended requiresReview reviewReasons attentionReasons
  }
}
```

Query chỉ đọc DB, không ghi cache, payment, event/audit hoặc activity. Actor/order được khóa trong transaction ngắn như các writer hiện hữu để đọc native/cash nhất quán; sandbox rows được khóa sau order. IPN chỉ khóa chính sandbox row, không khóa ngược order. Đây là local locking, không transaction phân tán hoặc bảo đảm PostgreSQL đã được kiểm chứng.

```graphql
mutation {
  refreshMyOrderPaymentOverview(orderId: "12") {
    ok
    overview {
      orderId refreshRecommended requiresReview reviewReasons
      native { availability isPaid chargeStatus observedAt }
    }
    errors { code field message }
  }
}
```

Mutation refresh là thao tác native-read tường minh: kiểm tra owner/gates → query đúng server-bound order → kiểm tra lại identity/gate dưới actor/order lock → xác thực checkout/channel/order/timestamp và cập nhật snapshot → project. Không gửi native mutation, không tạo transaction, không sửa cash hoặc sandbox, không tự hủy/correct khi thấy nguồn chồng nhau. Native response cũ hơn cache bị CONFLICT; provider failure hoặc sai binding không ghi đè quan sát trước đó. Client vẫn có thể query snapshot cũ và thấy STALE. Session/CSRF hiện hữu tiếp tục áp dụng.

Sandbox đếm tất cả retained attempts đúng owner/order trong cùng cap, không chỉ PENDING. pendingCount gồm cả expiredPendingCount; succeeded/failed/reviewRequired giữ đúng trạng thái đã lưu. latest theo local ID giảm dần. Nguồn vượt cap hoặc có dữ liệu sai không trả thống kê một phần. Một kết quả demo SUCCEEDED, kể cả nhiều lần, không tác động requiresReview của tiền thật hoặc native isPaid.

## Cờ cần đối chiếu

| reviewReasons | Diễn giải |
| --- | --- |
| ORDER_PLACEMENT_REQUIRES_REVIEW | Placement đã có trạng thái review-required, không được view này tự xóa |
| ORDER_TOTAL_CHANGED | Tổng native quan sát được khác tổng gốc; không tự tạo nghĩa vụ số tiền mới |
| CASH_AND_NATIVE_PAYMENT_OBSERVED | Có cash RECORDED và native quan sát có isPaid/charge/totalCharged; cần kiểm tra hai nguồn có đang phản ánh cùng tiền hay hai lần thu |
| CASH_RECORD_FOR_CLOSED_OR_RETURNED_ORDER | Có cash RECORDED trên native CANCELED/EXPIRED/RETURNED/PARTIALLY_RETURNED; cần kiểm tra quy trình ngoài hệ thống |
| CASH_AMOUNT_REQUIRES_REVIEW | Cash record không khớp tổng gốc |

requiresReview chỉ là bool tổng hợp reviewReasons, không phải tranh chấp đã xác minh hoặc kết luận thu trùng. Không auto-void cash, cộng hai nguồn hoặc thực hiện refund dựa vào cờ. Correction vẫn phải qua quy trình admin thứ hai và bằng chứng nhập sai của COD module. Native chargeStatus được giữ theo enum Saleor; không suy số dư bằng total trừ totalCharged vì còn các ngữ nghĩa refund/granted refund ngoài phạm vi.

attentionReasons phản ánh chất lượng nguồn: NATIVE_SNAPSHOT_STALE, NATIVE_DATA_UNAVAILABLE, CASH_DATA_UNAVAILABLE, SANDBOX_DATA_UNAVAILABLE. Native cũ vẫn có thể tạo reviewReasons từ quan sát cũ; client luôn hiển thị availability/timestamps cùng cờ. Không biến thiếu dữ liệu thành khoản tiền 0 hoặc kết luận người mua chưa trả.

## Cấu hình và giới hạn

`.env.template` → `backend/config/modules/payment_overview.toml` → strict policy. `devctl init` bổ sung biến mới, giữ secrets/data. Không có migration hoặc permission mới cho view owner này; các record nguồn vẫn cần migration/gates của module tương ứng.

| POLICY_PAYMENT_OVERVIEW_* | Mặc định | Giới hạn |
| --- | --- | --- |
| ENABLED | true | boolean, vẫn cần orders.history_enabled |
| MAX_SNAPSHOT_AGE_SECONDS | 300 | 1..86400 |
| MAX_SANDBOX_ATTEMPTS | 100 | 1..100, retained records mỗi order |

Không có frontend mới, admin reconciliation queue, settlement/payout, balance calculator hoặc provider webhooks mới. Refresh dùng SALEOR_ORDERS_APP_TOKEN hiện hữu; không đưa credentials ra client. Kiểm thử dùng pinned Saleor SDL/stateful adapter và SQLite, chưa kiểm chứng live Saleor/PostgreSQL hoặc VNPAY thực.

[COD_NATIVE_POSTING](COD_NATIVE_POSTING.md) bổ sung codCash.postingState/postingConfirmedAt/postingMatchesObservation. Owner refresh lấy native transaction proof cho intent đã có, có thể cập nhật trạng thái đối chiếu/audit local, nhưng không gửi payment. Chỉ bỏ cờ CASH_AND_NATIVE_PAYMENT_OBSERVED khi cash revision và đúng nativeUpdatedAt/observedAt của snapshot hiện tại đã được xác thực. UNKNOWN/SUBMITTING có COD_NATIVE_POSTING_UNRESOLVED; CONFIRMED nhưng snapshot mới chưa khớp proof có COD_NATIVE_POSTING_REQUIRES_RECHECK. Hai cờ này bật refreshRecommended; historical CONFIRMED không khẳng định native chưa bị thay đổi/refund sau đó.

## Held-transfer source

Tổng hợp Saleor/COD/VNPAY sandbox không phải sổ custody chuyển khoản. Đọc myHeldOrderFunds và lịch sử theo
[HELD_TRANSFERS](HELD_TRANSFERS.md) để biết verified-by-operator custody/obligation/disposition; không cộng
ledger này vào native paid hoặc sandbox totals. paymentMethod trên order giúp chọn contract đúng nguồn.


## Nguồn credit trong ví fuzcake

myOrderPaymentOverview và refreshMyOrderPaymentOverview thêm walletCredit: WalletOrderPaymentView hoặc null. Chỉ owner đơn có payment FUZCAKE_WALLET nhận trạng thái RESERVED/HELD/VOIDED/REFUNDED/RELEASED, số tiền, điều khoản, releaseAt, cờ hồ sơ và audit theo [WALLET_ORDER_PAYMENTS](WALLET_ORDER_PAYMENTS.md). Null nghĩa không có nguồn wallet cho đơn, không là số dư 0 hoặc chứng nhận chưa trả tiền. Projection không trả số dư toàn ví hoặc wallet ID; đọc/refresh overview không giữ, chuyển, hoàn credit hoặc tạo buyer receipt. Các trường native paid, cash và sandbox giữ nguyên nguồn; một order native unpaid vẫn có thể đã chuyển credit nội bộ. Giới hạn freshness và reviewReasons native không thay nghĩa vụ trong ledger wallet.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

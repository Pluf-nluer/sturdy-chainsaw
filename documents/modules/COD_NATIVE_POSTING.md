[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Ghi nhận tiền mặt COD vào Saleor

`apps.commerce.cod_native_posting` đưa bút toán tiền mặt COD đã thực thu vào sổ giao dịch native của đúng order. Một admin khác người ghi thu phải kiểm tra chứng từ và xác nhận trước thao tác. Đây là workflow chính thức, không phải demo và không nâng cấp kết quả VNPAY sandbox thành tiền thật.

Module gọi `transactionCreate` với **amountCharged cố định bằng tiền trong CodCollection**, currency đúng order, tên COD và availableActions=[]; không gọi cổng ngân hàng, transactionRequestAction, charge/capture/refund hoặc payout. pspReference là mã đối chiếu server tạo `cxtra-cod:<UUID>`, không phải chứng từ ngân hàng hoặc idempotency key của Saleor. Native amount không lấy lại tổng order ở thời điểm ghi; giá đổi sau preflight không khiến app ghi số tiền chưa từng thu. Nếu kết quả không còn khớp đủ tiền/order, intent vẫn UNKNOWN để đối chiếu.

## Điều kiện và quyền

Caller active, role ADMIN, permission `commerce.post_cod_collections_to_saleor`; cả cod_collections.enabled, manual_operations.enabled và cod_collections.native_posting_enabled bật. Native posting mặc định tắt. Người ghi cash record hiện tại và người mua của order không được phê duyệt/posting chính bút toán đó. Permission thu COD, vận chuyển hoặc view không tự cấp quyền posting.

Order local CREATED; cash RECORDED, expectedCollectionRevision khớp; customer receipt đúng owner còn tồn tại. Không active cancellation hoặc cancellation execution unresolved/confirmed. Native preflight phải đúng order/checkout/channel, FULFILLED, metadata COD, chưa paid/charged/authorized, transactions/payments/giftCards đều rỗng; tổng gross native, tổng gốc placement và tiền cash phải bằng nhau. Module chỉ hỗ trợ channel cấu hình TRANSACTION_FLOW; không tự đổi cấu hình native hoặc fallback PAYMENT_FLOW.

SALEOR_ORDERS_APP_TOKEN phải là active app, có MANAGE_ORDERS để đọc và HANDLE_PAYMENTS để ghi transaction, đồng thời đọc được channel.orderSettings. Preflight kiểm tra app/permissions trước tạo intent; không cấp quyền app qua module này. Đối chiếu chỉ đọc vẫn dùng MANAGE_ORDERS khi quyền ghi bị thu hồi.

Thêm `.env.template` qua `devctl init`, giữ secrets/data, áp dụng commerce migration 0013, cấp permission cho reviewer phù hợp rồi bật `POLICY_COD_COLLECTIONS_NATIVE_POSTING_ENABLED=true`. Các gate/manual setting hiện hữu tiếp tục áp dụng. Không tự tạo cash record, tự post record cũ, chạy scheduler hoặc gửi lệnh từ query.

## Preview và gửi lệnh

```graphql
mutation {
  adminPreviewCodNativePosting(orderId: "12") {
    ok
    quote {
      orderId collectionId collectionRevision
      amount { amount currency }
      orderUpdatedAt observedAt
    }
    errors { code field message }
  }
}
```

Preview đọc native mới và kiểm tra điều kiện, khóa actor/order/cash rồi cache snapshot hợp lệ; không tạo intent hoặc gửi native mutation. Nó trả quote để admin kiểm tra đúng bút toán, số tiền và timestamp. Preview không giữ reservation/CAS ở Saleor; POST luôn đọc và kiểm tra lại.

```graphql
mutation PostCollectedCash($updated: DateTime!) {
  adminPostCodCollectionToSaleor(
    orderId: "12", expectedCollectionRevision: 1
    clientReference: "276d33cc-19e6-4251-969b-b22d6af789b1"
    expectedOrderUpdatedAt: $updated
    evidenceReference: "0dbe088e-655d-468b-ad53-e0594c621720"
    operationsConfirmed: true, recordVerified: true
    internalNote: "Cash evidence independently reviewed."
  ) {
    ok changed
    posting { id state revision confirmationSource confirmedAt lastObservedAt }
    errors { code field message }
  }
}
```

Không có amount/currency/native ID/transaction reference do client nhập: server lấy chúng từ cash record và order binding. evidenceReference là UUID chứng từ review riêng, internalNote private và bounded bởi message_max_length. Hai boolean phải true, timestamp có timezone, expectedCollectionRevision là số nguyên dương.

Trình tự: kiểm tra quyền/nonce → native preflight → transaction **durable** khóa actor → order → cash, kiểm tra lại quyền/gates/revision/quote → lưu intent SUBMITTING + event → commit → gửi đúng một transactionCreate → xác thực native order/payment proof → cache và lưu outcome/event. Source cash không được VOID trong lúc intent đã tồn tại, nên payload amount được giữ cố định. Bao ngoài bằng ATOMIC_REQUESTS/GraphQL atomic mutation bị từ chối trước native write; không chuyển service sang transaction có thể rollback intent sau khi đã gửi.

| state | Ý nghĩa |
| --- | --- |
| SUBMITTING | Intent đã commit; tiến trình có thể chưa gửi, đang gửi hoặc chưa lưu kết quả |
| UNKNOWN | Kết quả chưa chứng minh được: timeout, lỗi provider, payload sai, validation error hoặc số liệu không khớp |
| CONFIRMED | Response hoặc native read chứng minh giao dịch đúng mã đối chiếu và đúng cash/order |

ok=true không đồng nghĩa đã thanh toán thành công: xem state. Nếu không lưu được cả UNKNOWN sau native call, API trả COD_NATIVE_POSTING_UNKNOWN; intent SUBMITTING đã commit vẫn bảo vệ lần gửi. Không dựa vào exception/HTTP timeout để coi lệnh chưa chạy.

Mỗi order giữ **một latch lâu dài**, gồm cả client UUID/digest, actor/cash revision và mã đối chiếu. Replay đúng actor/UUID/payload chỉ đọc state hiện tại, changed=false; thay payload/revision bị CONFLICT. UUID mới không tạo lần gửi thứ hai cho order, kể cả lỗi xảy ra trước native commit hoặc Saleor trả validation error. Không có auto-retry, force reset, xóa intent hoặc fallback qua legacy payment.

## Chứng minh và đối chiếu

CONFIRMED cần đúng native order/checkout/channel, status FULFILLED, isPaid=true, chargeStatus=FULL, totalCharged và total gross bằng cash/original total. Cash vẫn RECORDED với revision đã reviewer duyệt. Native có **đúng một TransactionItem** có pspReference bằng mã server của intent, chargedAmount bằng tiền cash và currency đúng; các amount refunded/canceled/pending đều zero, không có legacy payment hoặc gift card. isPaid=true, amount bằng nhau nhưng mã giao dịch khác, nhiều transaction hoặc refund pending không đủ chứng minh intent này.

```graphql
mutation {
  adminRefreshCodNativePosting(orderId: "12") {
    ok changed
    posting { state revision confirmationSource confirmedAt lastObservedAt transactionReference }
    errors { code field message }
  }
}
```

Admin refresh cần commerce.view_cod_collections, chỉ query native; không gửi lại transactionCreate. Không có transaction khớp thì UNKNOWN vẫn unresolved. changed chỉ phản ánh chuyển state, không phải việc cập nhật thời điểm/cache. Tắt native posting hoặc manual write gate không chặn đối chiếu chỉ đọc khi COD/history/view scope còn được phép.

`myOrderCodNativePosting(orderId)` trả metadata của owner; `adminOrderCodNativePosting(orderId)` cần view permission. Owner không nhận actor/evidence/internalNote/transactionReference/native IDs. Staff được xem mã đối chiếu server để điều tra ở Saleor; đó không phải credential hoặc cam kết native deduplication. Không tự thực hiện lại lệnh chỉ vì không tìm thấy transaction ngay; operator cần kiểm tra tiến trình/instance theo quy trình tài chính trước mọi thao tác ngoài hệ thống.

[PAYMENT_OVERVIEW](PAYMENT_OVERVIEW.md) thêm codCash.postingState/postingConfirmedAt/postingMatchesObservation. Owner refresh dùng native read có transaction proof nếu order đã có intent, nên có thể xác nhận kết quả của **intent đã được admin phê duyệt** mà không có quyền ghi tiền. Owner không khởi tạo native payment hoặc tự phê duyệt record.

Cash/native overlap chỉ được xem là đã liên kết khi **chính snapshot đang hiển thị** có cả nativeUpdatedAt và observedAt khớp observation đã được kiểm chứng, và cash revision không đổi. Refresh order bằng API không lấy proof, hoặc native tiền/refund thay đổi sau đó, làm link cần kiểm tra lại. Trạng thái CONFIRMED vẫn là lịch sử lần posting đã xảy ra, không bị sửa thành chưa từng thanh toán; postingMatchesObservation=false và review flag mới thể hiện bằng chứng hiện tại chưa khớp.

## Cash correction và giới hạn

Ngay từ khi có intent, không cho VOID cash record qua API sửa entry cục bộ, kể cả state UNKNOWN hoặc khi posting gate đã tắt. Xóa entry sau một native write chưa rõ kết quả có thể làm mất dấu tiền thực; sửa/refund sau native posting cần quy trình tài chính riêng. Latch và audit giữ cùng order, không bị cleanup inquiry hoặc reset quota xóa đi. Event chỉ lưu state/revision/source/actor/time, không copy payload ngân hàng hoặc nội dung chứng từ.

SDK không gửi refund, yêu cầu thu tiền qua PSP, seller payout hoặc bank settlement; nó ghi lại tiền mặt **đã thu** được hai admin kiểm tra. Sandbox không tham gia điều kiện paid proof. Tiền chính thức trong Saleor không có nghĩa một ngân hàng đã quyết toán hoặc seller đã nhận tiền.

Native API không có expected-version/CAS hoặc khóa mọi writer bên ngoài. Amount ghi được cố định theo cash giúp giữ đúng số thực thu, nhưng race với giá, transaction khác hoặc refund vẫn có thể dẫn tới UNKNOWN/review; không cam kết exactly-once cho toàn instance. Kiểm thử dùng pinned SDL Saleor 3.23.44/stateful adapter và SQLite, chưa kiểm chứng instance Saleor/PostgreSQL thật. Hợp đồng tham khảo: [transactionCreate](https://docs.saleor.io/api-reference/payments/mutations/transaction-create), [TransactionItem](https://docs.saleor.io/api-reference/payments/objects/transaction-item).

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Ghi nhận thu tiền COD thực tế

`apps.commerce.cod_collections` là sổ admin ghi nhận **đã thực sự thu đủ tiền mặt COD**, có bằng chứng tham chiếu, revision và lịch sử. Đây là workflow thực tế do admin thực hiện, không phải demo. Receipt của người mua và trạng thái giao hàng không tự tạo bút toán thu tiền; admin phải xác nhận việc thu tiền và nhập evidenceReference riêng.

Sổ này tách biệt với trạng thái thanh toán native và [VNPAY sandbox](VNPAY_SANDBOX.md). Không gọi orderMarkAsPaid, transaction/payment/refund/PSP mutation, không giả isPaid=true và không khẳng định ngân hàng đã quyết toán. API luôn trả source=ADMIN_COD_CASH_RECORD, isDemo=false, nativePaymentUpdated=false. Giao diện cần ghi rõ “Admin ghi nhận đã thu COD”, không gộp với “Saleor/PSP đã xác nhận thanh toán”.

## Quyền và cấu hình

Admin cần active, role ADMIN và permission đúng thao tác; role/is_staff hoặc quyền quản lý vận chuyển không đủ. Cấm ghi thu tiền hoặc sửa bút toán cho đơn do chính admin mua.

| Thao tác | Permission |
| --- | --- |
| Xem record/history/queue của mọi order | commerce.view_cod_collections |
| Ghi nhận thu tiền thực tế | commerce.record_cod_collections |
| Vô hiệu bút toán nhập sai của admin khác | commerce.void_cod_collections |

Các quyền độc lập; permission ghi không tự cấp permission xem queue hoặc sửa. Mutation trả record của thao tác đã được cấp quyền. Owner customer được xem riêng record/history của đơn mình khi orders.history_enabled bật; seller entitlement không tự cấp quyền xem tiền của order không thuộc mình. Không thêm quyền hoặc broadcast thông báo cho tài khoản cũ.

`.env.template` → `backend/config/modules/cod_collections.toml` → validated policy. `devctl init` bổ sung biến mới và giữ secrets/data; áp dụng commerce migration 0012. Operator cấp permission cho admin phù hợp. Cả COD gate và manual_operations.enabled phải bật để ghi/sửa. Tắt manual operations vẫn cho xem lịch sử; tắt COD gate chặn API nhưng không xóa sổ hoặc bỏ cancellation guard.

| POLICY_COD_COLLECTIONS_* | Mặc định | Giới hạn |
| --- | --- | --- |
| ENABLED | false | boolean |
| PAGE_SIZE | 20 | 1..100 |
| MAX_EVENTS | 20 | 2..100 / order, lifetime |
| MESSAGE_MAX_LENGTH | 1000 | 1..3000 |
| LOOKBACK_DAYS | 365 | 1..3650 |

Đây là dữ liệu tài chính gắn với order: không tự purge ledger/audit và không reset quota bằng cleanup inquiry. Không lưu raw provider payload, địa chỉ, email hoặc ảnh chứng từ trong sổ. evidenceReference chỉ là UUID tham chiếu chứng từ do operator quản lý; không phải bằng chứng đã được hệ thống ngân hàng xác minh. Không nhập PII hoặc thông tin chứng từ riêng vào message mà người mua được đọc.

## Điều kiện ghi nhận

Order local phải CREATED, native ID lấy từ server mapping, không nhận native capability từ client. Đã có [OrderReceiptConfirmation](ORDER_DELIVERY.md) của đúng owner customer, native mới đọc phải FULFILLED. Demo delivered hoặc ghi nhận admin giao hàng không thay cho customer receipt/native fulfillment. Do các ledger vận chuyển MANUAL không tự ghi native fulfillment, chỉ ledger DELIVERED vẫn chưa đủ điều kiện ghi thu tiền trong module này.

Chỉ COD có metadata native `cxtra.payment_method=COD`, isPaid=false, chargeStatus/authorizeStatus=NONE, totalCharged/totalAuthorized=0, transactions/payments/giftCards đều rỗng. Missing fields cũng từ chối. Không thu thêm qua sổ này khi native đã ghi tiền hoặc có giao dịch/ủy quyền pending. Không nhận order CANCELED/RETURNED/EXPIRED, state review-required, active cancellation inquiry hoặc native cancellation SUBMITTING/UNKNOWN/CONFIRMED.

Amount là chuỗi decimal chính xác, dương, tối đa 14 chữ số nguyên và 6 chữ số thập phân; không float, số mũ, NaN/Infinity. Phải khớp **cả** tổng gross native mới đọc và tổng tiền COD gốc đã được chấp nhận; currency phải đúng order. Không hỗ trợ thu từng phần, tiền thừa, thay đổi giá sau nhận hàng hoặc quyết toán cho từng seller. Các trường hợp đó cần quy trình tài chính riêng, không sửa con số để ép bút toán qua gate.

collectedAt phải có timezone, không tương lai, không trước thời điểm tạo local order và không quá lookback_days. Đây là thời điểm admin xác nhận tiền thực sự được thu, không phải createdAt của bút toán hoặc thời điểm customer bấm nhận hàng. Bằng chứng tham chiếu và operationsConfirmed=true bắt buộc; admin không được dùng customer receipt làm khẳng định đã trả tiền.

Server kiểm tra quyền và nonce trước native read; query chỉ đọc được xác thực theo checkout/channel/order ID. Sau đó transaction khóa actor → order → collection, đọc lại quyền/policy/receipt/cancellation/revision và quote, cache native snapshot rồi lưu record + event cùng transaction. Lỗi audit rollback cả bút toán và cache. Không có distributed CAS với Saleor: writer/payment automation khác vẫn có thể thay đổi sau preflight. Khi có writer hoặc automation ngoài backend, phải đối chiếu lại quan sát trước quyết định ghi tiền.

## API

| Query | Tham số | Phạm vi |
| --- | --- | --- |
| myOrderCodCollection | orderId: ID! | Record của owner hoặc null khi chưa có |
| myOrderCodCollectionHistory | orderId: ID!, first, beforeId | Audit đã lược bỏ staff fields |
| adminOrderCodCollection | orderId: ID! | Record đầy đủ cho admin có view permission |
| adminOrderCodCollectionHistory | orderId: ID!, first, beforeId | Audit có staff fields |
| adminCodCollections | status, first, beforeId | Queue mới nhất trước, status RECORDED/VOIDED |

Page trả items/hasNextPage/endId. first mặc định page_size, 1..page_size; beforeId là local ID dương của lần trước, cursor id giảm dần. Không native calls trên các query này. Customer sai owner nhận NOT_FOUND, không dùng null để tiết lộ order người khác.

Owner record gồm id/orderId/status/revision/amount/collectedAt/message/voidedAt/createdAt/updatedAt/source/isDemo/nativePaymentUpdated. Staff có thêm recordedById/evidenceReference/receiptId/nativeUpdatedAt. Owner event chỉ gồm id/status/revision/amount/collectedAt/message/createdAt/source; staff thêm actorId/evidenceReference/internalNote/nativeUpdatedAt. Owner GraphQL type không có các field riêng của staff, không trả checkout/native order IDs, contacts, tracking hoặc khoản tiền của đơn không thuộc mình.

```graphql
mutation RecordCash($updated: DateTime!, $when: DateTime!) {
  adminRecordCodCollection(
    orderId: "12", expectedRevision: 0
    clientReference: "6b86442a-ed89-4eb4-b3fe-0d7ba26b7ea9"
    expectedOrderUpdatedAt: $updated
    amount: "200000", currency: "VND", collectedAt: $when
    message: "Full COD cash collection recorded."
    evidenceReference: "cd2edb44-71b0-41f3-91bb-fb13b785de40"
    operationsConfirmed: true
    internalNote: "Private cash desk reference."
  ) {
    ok changed collection { id status revision amount { amount currency } source nativePaymentUpdated }
    errors { code field message }
  }
}
```

expectedRevision=0 khi chưa có record. Sau VOIDED, có thể ghi lại bằng UUID mới và đúng revision hiện tại, vẫn phải kiểm tra fresh native/receipt/amount. RECORDED không thể ghi lần hai. UUID cũ replay đúng payload trả record hiện tại, changed=false, không native read hoặc event mới; thay payload/revision của UUID bị CONFLICT. Gate/permission/active vẫn được kiểm tra khi replay. Không tự chuyển sandbox payment thành cash record.

## Điều chỉnh bút toán nhập sai

`adminVoidCodCollectionEntry(orderId, clientReference, expectedRevision, message, evidenceReference, operationsConfirmed, incorrectEntryConfirmed, internalNote)` trả cùng envelope ok/changed/collection/errors. Tất cả ngoài internalNote đều bắt buộc; hai xác nhận boolean phải true.

Chỉ một admin **khác người ghi record hiện tại**, có void permission, mới được chuyển RECORDED → VOIDED với revision đúng và lý do/evidence riêng. Không gọi native hoặc PSP, nên vẫn sửa được bút toán sai khi provider mất kết nối. Không xóa record gốc, amount/collectedAt/evidence lịch sử hoặc các event. Có thể ghi lại sau VOIDED, tạo revision mới; không chỉnh đè event cũ.

VOIDED có nghĩa “bút toán trước bị nhập sai”, **không có nghĩa đã hoàn tiền hoặc tiền đã thu được trả lại**. Không dùng correction để mô phỏng refund, xóa khoản tiền thực có, giải quyết chargeback hoặc quyết toán seller. Requester xác nhận incorrectEntryConfirmed=true và admin thứ hai chịu trách nhiệm review chứng từ.

Mỗi lần ghi/sửa tăng revision một đơn vị. Luôn dành slot event cuối cho VOID: với max_events=20, lần RECORD cuối chỉ tới revision 19, vẫn có thể VOID revision 20; không cho ghi tiếp. Cap lifetime không reset khi VOIDED hoặc đổi actor. Cancellation eligibility có MANUAL_COD_COLLECTION_RECORDED nếu record RECORDED, độc lập việc tắt COD API; correction không làm mất customer receipt hold hay đảo native state.

COD_COLLECTION_STATE: order/ledger chưa đủ điều kiện hoặc transition sai. COD_COLLECTION_LIMIT: hết slot audit. CONFLICT: revision/UUID/quote/amount không khớp. Các lỗi auth/input/gate/provider theo registry chung. Module không thực hiện chuyển tiền, native payment settlement, cash reconciliation với carrier hoặc seller payout.

[PAYMENT_OVERVIEW](PAYMENT_OVERVIEW.md) cung cấp owner view gộp ba nguồn về mặt hiển thị: native snapshot, cash ledger và sandbox. Không cộng tiền, không suy balance hoặc tự sửa record khi có cờ đối chiếu.

[COD_NATIVE_POSTING](COD_NATIVE_POSTING.md) bổ sung thao tác riêng do admin thứ hai phê duyệt để ghi tiền cash đã thu vào Saleor qua transactionCreate, amount cố định theo record. Record/VOID API tại đây không tự gửi native payment; nativePaymentUpdated=false ở cash projection mô tả riêng thao tác ghi sổ cash. Khi đã có posting intent, VOID cash bị chặn và phải dùng quy trình tài chính riêng thay cho xóa dấu tiền đã ghi native.

## Payment-method isolation

COD recording chỉ nhận OrderPlacement.paymentMethod=COD. HELD_TRANSFER dùng sổ custody riêng tại
[HELD_TRANSFERS](HELD_TRANSFERS.md); không ghi chuyển khoản tạm giữ thành tiền mặt COD hoặc cộng hai nguồn.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

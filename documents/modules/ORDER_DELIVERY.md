[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Order shipments and customer receipt confirmation

`apps.commerce.delivery` cung cấp các kiện hàng, mã vận đơn và lời xác nhận đã nhận hàng của chính người mua cho đơn đã liên kết qua [ORDER_PLACEMENT](ORDER_PLACEMENT.md). Saleor là nguồn fulfillment; cxtra không tạo/sửa fulfillment, trạng thái tiền, thu COD, hoàn tiền, tự activity hoặc gọi hãng vận chuyển trong luồng này.

## Quyền và nguồn dữ liệu

Mọi query/mutation cần session đang hoạt động, local order ID thuộc caller và placement ở CREATED hoặc CREATED_REVIEW_REQUIRED. Staff/superuser không được vượt owner scope qua API này. Không suy owner từ email; native order/checkout/channel phải khớp mapping server trước khi công bố dữ liệu. Native order, order-line và fulfillment ID không trả về client. Shipment reference là HMAC theo local order/native mapping/secret; đổi SECRET_KEY có thể đổi reference.

`FULFILLED` là trạng thái fulfillment native, **không phải bằng chứng hãng vận chuyển đã giao đến người mua**. `trackingNumber` chỉ là chuỗi do Saleor cung cấp, có thể rỗng; không suy hãng vận chuyển, không tạo tracking URL tùy ý và không có webhook/live carrier tracking. Hợp đồng query được kiểm tra với [SDL Saleor 3.23.44](../../backend/apps/catalog/tests/fixtures/saleor-3.23.44.graphql).

## API

| Operation | Input | Kết quả và tác dụng |
| --- | --- | --- |
| `myOrderDelivery(id)` | `id: ID!`, req, ID local dương | Snapshot đã cache hoặc null nếu chưa refresh; không gọi native |
| `refreshMyOrderDelivery(id)` | `id: ID!`, req | Query native, kiểm tra binding/lines, lưu đồng thời order và delivery snapshot; trả `ok`, `delivery`, `errors` |
| `myOrderReceipt(id)` | `id: ID!`, req | Lời xác nhận đã lưu hoặc null; không tự suy từ trạng thái shipping |
| `confirmMyOrderReceived(...)` | Bảng bên dưới | Native read mới, kiểm tra revision rồi ghi lời xác nhận local bất biến; trả `ok`, `changed`, `receipt`, `errors` |

Tất cả input đều req, không có mặc định; bỏ qua hoặc null bị GraphQL từ chối. ID rỗng/sai, quyền, cổng tính năng và dữ liệu native tiếp tục được kiểm tra trong service.

| Input xác nhận | Kiểu | Ràng buộc | Ví dụ |
| --- | --- | --- | --- |
| `id` | ID! | Local order thuộc caller | `"12"` |
| `clientReference` | UUID! | UUID mới cho thao tác; giữ nguyên khi retry | `"e4653b64-e354-4c52-915a-750c52688773"` |
| `expectedDeliveryRevision` | Int! | 1..2147483647, đúng revision vừa xem | `1` |
| `received` | Boolean! | Phải true, người mua chủ động khẳng định đã nhận đủ hàng | `true` |

```graphql
mutation {
  refreshMyOrderDelivery(id: "12") {
    ok
    delivery {
      id revision observedAt orderStatus orderUpdatedAt shippingMethod
      source canConfirmReceipt confirmationIssues
      shipments {
        reference status trackingNumber createdAt
        lines { productName variantName sku quantity shippingRequired }
      }
    }
    errors { code field message }
  }
}
```

Sau khi hiển thị các kiện và người mua xác nhận đã nhận đủ hàng, gửi `confirmMyOrderReceived(id:"12",clientReference:"e4653b64-e354-4c52-915a-750c52688773",expectedDeliveryRevision:1,received:true)`. Mutation không thay thế hành động xác nhận của người mua.

## Snapshot và điều kiện xác nhận

Delivery trả `id` local, `revision`, `observedAt`, `orderUpdatedAt`, `orderStatus`, `shippingMethod` nullable, `source=SALEOR_FULFILLMENTS`, `shipments`, `canConfirmReceipt` và `confirmationIssues`. Các list không null, phần tử không null; sku có thể null, trackingNumber có thể chuỗi rỗng. Mỗi shipment có reference, native status, trackingNumber, createdAt và các line được chiếu từ đúng order. createdAt là thời điểm native tạo fulfillment, observedAt là lúc cxtra đọc; cả hai không phải thời điểm giao thực tế.

Chưa refresh trả null; native không có fulfillment trả snapshot với list rỗng. Refresh lỗi giữ nguyên cache cũ. observedAt đổi sau mỗi refresh thành công; revision chỉ tăng khi payload thay đổi. Native updatedAt cũ hơn snapshot đã biết bị CONFLICT, không ghi lùi. Query order thông thường có thể được refresh riêng; xác nhận từ chối nếu local order đã mới hơn delivery snapshot.

Chỉ cho phép xác nhận khi order cần shipping, native status FULFILLED, quantityFulfilled đủ mọi line và tổng các fulfillment FULFILLED khớp chính xác số lượng shipping line. Historical CANCELED không cộng vào coverage. RETURNED/REFUNDED/REPLACED/REFUNDED_AND_RETURNED/WAITING_FOR_APPROVAL yêu cầu kiểm tra riêng. Lines null hoặc orderLine không còn sẵn có giữ thông tin shipment nhưng không đủ điều kiện xác nhận. Foreign/duplicate line, native status không biết, quantity/tracking/list sai giới hạn bị từ chối toàn bộ snapshot.

| Issue | Ý nghĩa |
| --- | --- |
| ORDER_NOT_SHIPPING | Không có shipping line phù hợp |
| ORDER_NOT_FULFILLED | Native order chưa FULFILLED |
| QUANTITY_NOT_FULFILLED | Quantity fulfilled chưa đủ |
| SHIPMENT_COVERAGE_INCOMPLETE | Fulfillment không phủ đúng shipping quantities |
| FULFILLMENT_STATE_REQUIRES_REVIEW | Có trạng thái trả/hoàn/thay thế/chờ duyệt |
| FULFILLMENT_LINES_UNAVAILABLE | Không đủ mapping fulfillment line |

`canConfirmReceipt` chỉ là điều kiện cho phép lưu **lời người mua khẳng định**, không chứng minh họ đã nhận. Không tự suy DELIVERED từ FULFILLED, không tạo cash collection hoặc quyền refund từ lời xác nhận.

## Bản ghi và retry

Mỗi order có tối đa một OrderReceiptConfirmation, lưu owner, UUID, revision, digest và bản sao delivery payload. Public receipt chỉ trả local order ID, clientReference, deliveryRevision, confirmedAt, orderStatusAtConfirmation và orderUpdatedAt. Snapshot lịch sử không bị sửa khi fulfillment sau đó đổi hoặc trả hàng; API không có thao tác sửa/xóa lời xác nhận.

Cùng owner/order/UUID retry trả bản ghi cũ với changed=false, không gọi native lại. UUID khác cho order đã xác nhận, UUID của owner dùng cho order khác, hoặc revision cũ trả CONFLICT. Owner/account và cổng tính năng luôn được kiểm tra lại, kể cả retry.

Trước ghi nhận mới, server đọc native và commit snapshot mới ngoài transaction cuối. Nếu native thay đổi, mutation trả CONFLICT và client đọc lại snapshot đã cập nhật để xin lời xác nhận mới. Khóa user/order và revision kiểm tra lại trong transaction cuối để chặn local refresh xen kẽ. Đây không phải Saleor compare-and-swap, distributed transaction hoặc bằng chứng giao hàng: native vẫn có thể đổi sau read. Không tuyên bố PostgreSQL concurrency đã được chứng minh bởi SQLite tests.

## Cấu hình và triển khai

Ánh xạ `.env.template` → `backend/config/modules/orders.toml` → policy → publicConfig.orders. Các biến bắt buộc có trong template, không để rỗng/null; không gửi token app trong publicConfig. Delivery/history cần app order đã cấu hình ở ORDER_PLACEMENT.

| Biến | Kiểu / mặc định template | Giới hạn và tác dụng |
| --- | --- | --- |
| POLICY_ORDERS_DELIVERY_ENABLED | bool / true | Cổng toàn bộ delivery/receipt API |
| POLICY_ORDERS_RECEIPT_ENABLED | bool / true | Cổng ghi nhận receipt; đọc receipt vẫn theo delivery/history |
| POLICY_ORDERS_MAX_SHIPMENTS | int / 50 | 1..100, vượt giới hạn native bị fail closed |
| POLICY_ORDERS_TRACKING_MAX_LENGTH | int / 255 | 1..1024, cấm ASCII control trong tracking |

`POLICY_ORDERS_HISTORY_ENABLED` cũng phải bật; max_order_lines hiện có giới hạn lines/fulfillment. Thêm các biến vào `.env` hiện hữu theo template, giữ secrets/data, chạy migration bằng luồng `init`/`up` dự án. Migration commerce 0003 thêm hai bảng, không sửa dữ liệu đơn cũ. Native fulfillment write, API carrier, cancel/refund và thu COD nằm ngoài module này.

## Admin-authored demonstration

[DEMO_SHIPPING](DEMO_SHIPPING.md) thêm timeline mô phỏng riêng do admin nhập. DELIVERED của demo không ghi đè shipment native, không bật canConfirmReceipt native hoặc tạo customer receipt.

## Mua hàng bằng credit fuzcake

[WALLET_ORDER_PAYMENTS](WALLET_ORDER_PAYMENTS.md) có xác nhận nhận từ buyer sau ledger MANUAL DELIVERED và native proof. Receipt có source=FUZCAKE_WALLET_BUYER_RECEIPT; receipt native cũ đọc với source=BUYER_NATIVE_FULFILLMENT_RECEIPT. Chỉ buyer thật sự xác nhận tạo receipt; worker chuyển credit theo thời hạn không tạo receipt. Cả hai giữ review_window_days tại thời điểm xác nhận.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

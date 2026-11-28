[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

Luồng nghiệp vụ chính thức do admin/seller vận hành được mô tả ở [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md), có API canonical và nguồn MANUAL/isDemo=false riêng. Các API có tên/cờ demo trong tài liệu này là luồng thử tương thích, không nâng cấp dữ liệu cũ. Giới hạn, quyền sở hữu, state/revision và retention gốc tiếp tục áp dụng cho luồng chính thức.

# Admin demo shipment journeys

Module `apps.commerce.demo_shipping` mô phỏng đơn vị vận chuyển bằng các cập nhật chủ động của admin. Admin-created shipment trả `source=ADMIN_DEMO`, `storeId=null`; parcel từ seller workbench trả `source=SELLER_DEMO`, đúng storeId. Tất cả `isDemo=true`. Không gọi carrier, không tạo/sửa fulfillment Saleor, không đổi payment, không tự ghi activity và không thay lời xác nhận nhận hàng của customer. Dữ liệu native tại [ORDER_DELIVERY](ORDER_DELIVERY.md) được đọc bằng API riêng, không bị ghi đè bởi demo.

## Quyền và cách bật

Thêm các biến từ `.env.template` vào `.env` hiện hữu qua `devctl init`, giữ secrets/data, chạy `devctl up` để áp dụng migration commerce 0004. Bật `POLICY_DEMO_SHIPPING_ENABLED=true`. API dùng session/CSRF hiện có; không triển khai frontend admin mới.

Admin phải active, role ADMIN và có permission `commerce.view_demo_shipments` để xem danh sách quản trị; `commerce.manage_demo_shipments` để tạo/cập nhật. Role hoặc is_staff đơn lẻ không đủ. Superuser hợp lệ theo cơ chế permission Django vẫn phải có role ADMIN. Không tự cấp quyền cho account đang tồn tại; operator quản lý quyền theo quy trình tài khoản của dự án.

Customer active đọc riêng các shipment của order thuộc mình bằng `myDemoShipments`, khi history và demo shipping đều bật. Customer không chọn owner ID, không xem order khác, không có quyền cập nhật demo. Admin timeline có actorId phục vụ audit; customer nhận actorId=null. Các field location/message là thông tin **hiển thị cho người mua**, không nhập staff notes, địa chỉ cá nhân hoặc thông tin ngân hàng vào đây.

## API và dữ liệu

| Operation | Input | Kết quả |
| --- | --- | --- |
| `adminDemoOrders` | `first: Int` opt/def page_size; `beforeId: ID` opt | Trang order đã CREATED/CREATED_REVIEW_REQUIRED, chỉ local id, number, status, gross total, hasNextPage/endId |
| `adminDemoShipments` | `orderId: ID!` req | Toàn bộ shipment demo của order, có audit actorId |
| `myDemoShipments` | `orderId: ID!` req | Toàn bộ shipment demo của order caller, không actor identity |
| `adminCreateDemoShipment` | Bảng bên dưới | `ok`, `changed`, `shipment`, `errors` |
| `adminUpdateDemoShipment` | Bảng bên dưới | `ok`, `changed`, `shipment`, `errors` |

ID là số dương signed-64-bit local, không phải ID Saleor. first bỏ qua/null dùng page_size, 1..page_size; beforeId bỏ qua/null bắt đầu trang đầu, không chấp nhận chuỗi rỗng. Danh sách shipment/timeline có giới hạn tổng, không pagination ngầm. Order không tồn tại/chưa liên kết native trả NOT_FOUND. Không có shipment trả list rỗng, không tạo dữ liệu mẫu ngầm.

| Input tạo | Kiểu / req-opt-def | Mặc định, giới hạn và null |
| --- | --- | --- |
| orderId | ID! / req | Local order thuộc phạm vi admin; không null |
| clientReference | UUID! / req | UUID retry của actor; không null |
| carrier | String! / req | Trim, 1..carrier_max_length; không null |
| trackingNumber | String / opt-def | Bỏ qua dùng `""`; null không hợp lệ; trim, 0..tracking_max_length |

| Input cập nhật | Kiểu / req-opt-def | Mặc định, giới hạn và null |
| --- | --- | --- |
| id | ID! / req | Local shipment ID; không null |
| clientReference | UUID! / req | UUID mới cho mỗi event, giữ khi retry; không null |
| expectedRevision | Int! / req | 1..2147483646, phải đúng revision đang xem |
| status | String! / req | Một trạng thái trong bảng chuyển tiếp |
| location | String / opt-def | Bỏ qua `""`; null sai; trim, 0..location_max_length |
| message | String / opt-def | Bỏ qua `""`; null sai; trim, 0..message_max_length |
| occurredAt | DateTime / opt-def | Bỏ qua/null dùng server now; nếu gửi phải có timezone, không tương lai, không trước event cuối |

Text không chứa ASCII control/newline. occurredAt là thời điểm **admin mô tả trong demo**, recordedAt là lúc server lưu; không chứng minh dữ liệu GPS hoặc carrier. Tracking number có thể rỗng, không tự tạo URL ngoài.

Shipment trả local id/orderId, source/isDemo, carrier/trackingNumber, status/revision, createdAt/updatedAt và events. Event trả id/revision/status/location/message/occurredAt/recordedAt, actorId nullable như trên. Các field/list khác không null. Không trả native checkout/order/fulfillment ID hoặc PII từ đơn.

## Chuyển tiếp

| Hiện tại | Trạng thái kế tiếp hợp lệ |
| --- | --- |
| CREATED | PICKED_UP, CANCELED |
| PICKED_UP | IN_TRANSIT, EXCEPTION, RETURNED |
| IN_TRANSIT | IN_TRANSIT, OUT_FOR_DELIVERY, EXCEPTION, RETURNED |
| OUT_FOR_DELIVERY | DELIVERED, EXCEPTION, RETURNED |
| EXCEPTION | EXCEPTION, IN_TRANSIT, OUT_FOR_DELIVERY, RETURNED, CANCELED |
| DELIVERED, RETURNED, CANCELED | Terminal, không cập nhật tiếp |

IN_TRANSIT/EXCEPTION được lặp để ghi thêm hub hoặc tình tiết. DELIVERED là **kết quả demo do admin nhập**, không tự đổi native order, bật canConfirmReceipt native, ghi customer receipt hoặc đánh dấu paid. Order có cached native status CANCELED không nhận shipment/progress mới; API không tự query native khi cập nhật demo. Cùng order có nhiều shipment nhưng mỗi shipment chỉ là mô phỏng, không hứa mapping số lượng order line.

API admin tạo shipment và event CREATED commit chung; seller handover tạo store-bound parcel với event PICKED_UP theo SELLER_ORDERS. Update khóa actor → order → shipment, kiểm tra revision, commit event/audit và revision chung. Retry đúng actor/UUID/payload không tạo event mới, changed=false và trả projection hiện tại. UUID dùng lại với payload/actor khác, revision cũ trả CONFLICT. Cổng/quyền được kiểm tra lại trước replay. Không có sửa/xóa event qua API; sửa kịch bản bằng shipment mới trong quota hoặc dữ liệu demo riêng.

## Ví dụ

```graphql
query {
  adminDemoOrders(first: 10) {
    items { id number status total { amount currency } }
    hasNextPage endId
  }
}
```

```graphql
mutation {
  adminCreateDemoShipment(
    orderId: "12"
    clientReference: "6928f783-87dd-4e0a-a422-8461d9f11bb7"
    carrier: "Demo Carrier"
    trackingNumber: "DEMO-TRACK-1"
  ) {
    ok changed shipment { id source isDemo status revision }
    errors { code field message }
  }
}
```

```graphql
mutation {
  adminUpdateDemoShipment(
    id: "3"
    clientReference: "bfe23764-f58c-4864-b8c0-171962ce7192"
    expectedRevision: 1
    status: "PICKED_UP"
    location: "Demo Pickup Hub"
    message: "Simulated pickup completed"
  ) {
    ok changed shipment { id status revision events { status location message occurredAt recordedAt } }
    errors { code field message }
  }
}
```

Gửi tiếp IN_TRANSIT → OUT_FOR_DELIVERY → DELIVERED, mỗi lần UUID mới và revision vừa nhận. Người mua đọc `myDemoShipments(orderId:"12")`. Không chạy các ví dụ bằng ID của order không thuộc môi trường demo được chọn.

## Cấu hình và lỗi

Policy ánh xạ trong `backend/config/modules/demo_shipping.toml`; biến dưới đây bắt buộc tồn tại trong env theo template, không để rỗng/null. publicConfig.demoShipping chỉ xuất enabled/maxShipments/maxEvents.

| Biến POLICY_DEMO_SHIPPING_* | Mặc định template | Giới hạn |
| --- | --- | --- |
| ENABLED | false | boolean |
| PAGE_SIZE | 20 | 1..100 |
| MAX_SHIPMENTS | 10 | 1..25/order |
| MAX_EVENTS | 100 | 1..200/shipment, gồm CREATED |
| CARRIER_MAX_LENGTH | 100 | 1..100 |
| TRACKING_MAX_LENGTH | 255 | 1..255 |
| LOCATION_MAX_LENGTH | 200 | 1..200 |
| MESSAGE_MAX_LENGTH | 1000 | 1..1000 |

DEMO_SHIPMENT_STATE: bước chuyển không hợp lệ/terminal/order đã canceled. DEMO_SHIPMENT_LIMIT: quá shipment/event quota. CONFLICT: UUID hoặc revision; VALIDATION_INVALID: text/time/input; AUTH_REQUIRED/AUTH_FORBIDDEN/FEATURE_DISABLED/NOT_FOUND theo registry chung. Lỗi lưu event rollback cả revision/shipment; không báo thành công giả.

Các khóa là transaction local, không phải Saleor/carrier CAS. Kiểm thử SQLite không chứng minh row-lock concurrency PostgreSQL. Demo không cần credential hãng vận chuyển.

## Seller-bound parcels

[SELLER_ORDERS](SELLER_ORDERS.md) tạo đúng một parcel source SELLER_DEMO/storeId tại local handover. Admin có shipping permission tiếp tục hành trình; active customer inquiry hoặc inquiry đúng seller slice chặn linked parcel updates. Không suy delivery/payment/receipt native từ parcel demo, không gán lại generic admin parcel cho store.

## Điều phối fuzcake Delivery

Kiện MANUAL liên kết [FUZCAKE_DELIVERY](FUZCAKE_DELIVERY.md) chỉ cập nhật qua API courier để phí, trạng thái và lịch sử không tách rời. API tạo MANUAL chung không cấp một kiện FUZCAKE_DELIVERY mới. Lịch sử MANUAL chưa liên kết và replay đã ghi giữ hợp đồng cũ; không chuyển nguồn dữ liệu cũ.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

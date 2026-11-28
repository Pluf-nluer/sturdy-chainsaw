[Navigation](../../NAVIGATION.md)

# fuzcake Delivery: lấy hàng và theo dõi vận chuyển

## Phạm vi sử dụng

fuzcake Delivery là đơn vị vận chuyển thuộc dữ liệu fuzcake, được Admin fuzcake quản lý. Người bán yêu cầu lấy hàng sau khi đóng gói; hệ thống cấp mã vận đơn và dự tính phí. Admin xác nhận lúc đã lấy hàng, điều chỉnh phí và ghi nhận hành trình. Người bán không phải điền mã vận đơn hoặc khai giá cho hãng này. SweetLemon Delivery, UltraFazt Delivery và hãng khác tiếp tục theo luồng [chuẩn bị và bàn giao của người bán](SELLER_ORDERS.md).

Đây là sổ điều phối của fuzcake. `source=FUZCAKE_DELIVERY`, `isFuzcake=true`, `carrierVerified=false`, `nativeFulfillmentCreated=false` giúp bên tích hợp hiểu nguồn ghi nhận. Không gọi API hãng vận chuyển, không mua nhãn, không tạo fulfillment trên Saleor hoặc thu phí vào checkout. Đã giao do Admin ghi nhận không thay việc [người mua xác nhận đã nhận](ORDER_DELIVERY.md), không chứng minh đã thanh toán và không tự giải phóng tiền. Việc trả phí tuân theo phương án người mua đã chấp nhận: RECIPIENT trả trực tiếp cho hãng, SELLER trả hãng; cả hai đều nằm ngoài tiền hàng checkout.

## Từ đóng gói đến lấy hàng

1. Người bán có phần đơn được xác minh và vẫn sở hữu gian hàng; hoàn thành ACCEPTED, PACKING và READY_FOR_HANDOVER qua luồng MANUAL. Chọn địa chỉ lấy hàng trong sổ địa chỉ riêng, có tên liên hệ, đường và thành phố tại Việt Nam.
2. Gửi `requestMyFuzcakePickup` với phiên bản địa chỉ, phiên bản chuẩn bị đơn và phiên bản dữ liệu đơn đang xem. Backend kiểm đơn native, sản phẩm, biến thể, số lượng, trạng thái và các hạn chế hiện hành. Phương án có hiệu lực phải là FUZCAKE_DELIVERY. Đề nghị đổi hãng còn chờ, khiếu nại hoặc hạn chế đang áp dụng chặn lấy hàng.
3. Hệ thống cấp `FZC-` kèm số nội bộ, chụp địa chỉ lấy/giao và bảng phí. Phí dự tính bằng phí cơ bản cộng phí mỗi sản phẩm bổ sung, tính trên tổng số lượng của phần đơn. Không dùng ngẫu nhiên phí hoặc suy phí 0 từ shipping method giá 0 trên Saleor. Đơn vẫn READY_FOR_HANDOVER; yêu cầu lấy hàng chưa có nghĩa đã giao kiện cho hãng.
4. Admin có quyền quản lý vận chuyển mở chi tiết, kiểm địa chỉ và ghi PICKED_UP khi thực sự nhận kiện trong kịch bản fuzcake. Có thể nhập phí xác nhận; nếu bỏ trống, phí dự tính trở thành phí xác nhận. Trong cùng lần lưu, backend tạo kiện MANUAL, liên kết đúng phần đơn và vận đơn, cập nhật HANDED_OVER, phí và lịch sử chuẩn bị. Không yêu cầu người bán nhập lại các dữ liệu do hãng quản lý.
5. Admin tiếp tục ghi tiến trình. Buyer, seller theo dõi bằng API riêng; nội dung địa chỉ không được đưa vào thông báo hoặc projection công khai.

Chỉ hỗ trợ VND và địa chỉ lấy/giao tại Việt Nam. Backend từ chối mức phí vượt giới hạn thay vì tự hạ phí. Sửa sổ địa chỉ không sửa địa chỉ đã chụp. Nếu địa chỉ giao native đã đổi trước lấy hàng, hủy lịch cũ và tạo lịch mới để xác nhận đúng địa chỉ. Không tự tạo vận đơn từ dữ liệu seed hoặc lịch sử cũ.

## Trạng thái và sửa ghi nhận

| Trạng thái hiện tại | Chuyển tiếp thông thường |
|---|---|
| REQUESTED | PICKED_UP, CANCELED; có thể bổ sung ghi nhận REQUESTED |
| PICKED_UP | IN_TRANSIT, EXCEPTION, RETURNED |
| IN_TRANSIT | IN_TRANSIT, OUT_FOR_DELIVERY, EXCEPTION, RETURNED |
| OUT_FOR_DELIVERY | DELIVERED, EXCEPTION, RETURNED |
| EXCEPTION | EXCEPTION, IN_TRANSIT, OUT_FOR_DELIVERY, RETURNED, CANCELED |
| DELIVERED, RETURNED, CANCELED | Không tự mở lại |

`correction=true` dành cho Admin sửa ghi nhận hoặc bổ sung một trạng thái không liền bước khi cần phản ánh đúng thực tế. Không bắt buộc lý do; có thể ghi message và location để người mua/người bán hiểu diễn biến. Vẫn kiểm quyền, revision, giới hạn, thời điểm hợp lệ và lưu thêm sự kiện CORRECTION; không xóa sự kiện trước. Sửa phí đã xác nhận cũng phải dùng correction. Một kiện đã lấy không thể sửa về REQUESTED. Không thể mở lại một vận đơn khi phần đơn đã có vận đơn khác đang hoạt động.

Thời điểm thường phải từ sự kiện trước đến hiện tại. Correction cho phép ghi một thời điểm quá khứ khác thứ tự cũ, nhưng không ở tương lai. `occurredAt` là lúc sự việc diễn ra; `recordedAt` là lúc lưu. Lịch sử sắp theo revision nên vẫn giữ được thứ tự sửa sổ. Sau lấy hàng, cập nhật hành trình không bị chặn vì Saleor mất kết nối, đơn có khiếu nại hoặc feature bị tắt: kiện đã đi vẫn cần ghi nhận tình trạng. Những cập nhật này không giải quyết thay khiếu nại hoặc quyết định tài chính.

Người bán chỉ hủy khi REQUESTED, chưa có kiện được lấy. Sau hủy có thể yêu cầu mới nếu đơn vẫn đủ điều kiện; mã cũ được giữ trong lịch sử. Khi người mua chấp nhận [đổi đơn vị vận chuyển](CARRIER_CHANGES.md), mọi lịch REQUESTED chưa lấy của phần đơn được hủy ngay trong cùng giao dịch chấp nhận. Từ chối/rút đề nghị không tự hủy lịch lấy hàng. Mỗi phần đơn chỉ có một vận đơn chưa kết thúc.

## Quyền và dữ liệu riêng

| Bên sử dụng | Quyền và thông tin được đọc |
|---|---|
| Người mua | Tài khoản còn hoạt động, là chủ đơn; xem vận đơn, phí, trạng thái và sự kiện với display name. Không có địa chỉ lấy, địa chỉ giao hoặc biểu phí trong type này. |
| Người bán | SELLER/ADMIN, đúng người bán đã xác minh của phần đơn và vẫn là chủ shop; thêm địa chỉ lấy do mình cung cấp. Không có địa chỉ giao qua API courier của seller. |
| Admin xem điều phối | ADMIN và `commerce.view_fuzcake_delivery` hoặc quyền quản lý; đọc hàng đợi, thống kê, hai địa chỉ và biểu phí. |
| Admin quản lý điều phối | ADMIN và `commerce.manage_fuzcake_delivery`; thêm ghi nhận/correction, bắt buộc `operationsConfirmed=true`. |

Admin fuzcake mặc định có quyền hệ thống theo cơ chế tài khoản fuzcake. Nếu triển khai phân quyền riêng, phải cấp permission tương ứng; role ADMIN hoặc is_staff đơn lẻ không đủ. Admin đang quản lý hãng được xử lý cả vận đơn của đơn mình mua: đây là ghi nhận vận chuyển, không phải ký thay người mua nhận hàng hoặc thanh toán. Mật khẩu, trạng thái tài khoản, session version, quyền Admin và chủ shop được kiểm lại trước ghi, kể cả khi vừa chờ đọc Saleor. Persona fuzcake không được sử dụng qua bootstrap khi profile fuzcake tắt.

## API và thao tác gửi lại

Các mutation trả `ok`, `recorded`, `delivery`, `errors`. Khi lỗi, không có cập nhật một phần. Các ID trong API là ID nội bộ, không dùng mã order/checkout native.

| Operation | Input và kết quả |
|---|---|
| `myFuzcakeDeliveries`, `mySellerFuzcakeDeliveries`, `adminFuzcakeDeliveries` | Danh sách theo scope; `first`, `beforeId`, `orderId`, `status`, `search` đều tùy chọn. Search tối đa 100 ký tự, theo mã vận đơn hoặc số đơn. Trả items, totalCount, hasNextPage, endId; sắp mới nhất trước. |
| `myFuzcakeDelivery`, `mySellerFuzcakeDelivery`, `adminFuzcakeDelivery` | `id: ID!`; chi tiết và toàn bộ lịch sử trong giới hạn lưu của một vận đơn. |
| `adminFuzcakeDeliverySummary` | Tổng số, chờ lấy, đang giao, gặp trở ngại, đã giao, đã hoàn và hủy theo quyền điều phối. |
| `requestMyFuzcakePickup` | `entitlementId: ID!`, `pickupAddressId: Int!`, `expectedAddressUpdatedAt: DateTime!`, `expectedRevision: Int!`, `expectedSnapshotRevision: Int!`, `clientReference: UUID!`. Không nhận tracking hoặc fee từ seller. |
| `cancelMyFuzcakePickup` | `id: ID!`, `expectedRevision: Int!`, `clientReference: UUID!`. |
| `updateAdminFuzcakeDelivery` | `id: ID!`, `expectedRevision: Int!`, `status: String!`, `clientReference: UUID!`, `operationsConfirmed: Boolean!`; fee tùy chọn là Decimal VND nguyên, không âm. location mặc định rỗng, tối đa 200; message mặc định rỗng, tối đa 1.000; occurredAt bỏ trống dùng lúc lưu; correction mặc định false. Không gửi null thay chuỗi hoặc boolean. |

Mỗi hành động tạo UUID mới và giữ nguyên nếu mất phản hồi. Gửi lại đúng nội dung trả record hiện tại với recorded=false, không thêm kiện, audit hoặc thông báo. Dùng UUID cũ với nội dung khác bị từ chối. Fee `23000`, `23000.00` có cùng nghĩa; DateTime có múi giờ được chuẩn hóa cùng thời điểm. Không tự retry mutation với UUID mới. Khi CONFLICT, tải lại dữ liệu và phiên bản rồi quyết định thao tác tiếp theo.

Hai người thao tác cùng lúc được tuần tự hóa qua khóa tài khoản theo ID, rồi đơn/gian hàng/phần đơn/chuẩn bị/vận đơn. Revision bảo đảm chỉ một thay đổi thắng. Một transaction lưu record, liên kết kiện, phí, lịch sử và notification outbox; lỗi ở phần sau hoàn tác cả phần trước. Các API shipment hoặc handover MANUAL chung không được sửa riêng kiện do fuzcake Delivery quản lý. Kiện MANUAL lịch sử không liên kết courier vẫn theo hợp đồng cũ; không gắn nguồn mới lên dữ liệu cũ.

## Cấu hình

Dùng các key dưới đây trong `.env`; `.env.fuzcake` có thể cung cấp override rõ. Các giới hạn và biểu phí không nhập sẽ giữ runtime hiện hành. Các key được kiểm trước khi ghi profile; sai bounds hoặc phí cơ bản/phí bổ sung lớn hơn trần sẽ giữ nguyên file runtime.

| Key, cùng tiền tố `POLICY_FUZCAKE_DELIVERY_` | Mặc định | Điều kiện |
|---|---|---|
| ENABLED | false; fuzcake setup bật true | Chỉ true/false. Muốn dùng phải có FUZCAKE_ENABLED=true. |
| PAGE_SIZE | 20 | 1–100; first từ 1 đến giới hạn này. |
| MAX_REQUESTS | 20 | 1–100, tính mọi lịch của một phần đơn kể cả đã hủy. |
| MAX_EVENTS | 100 | 5–1.000, tính cả sự kiện tạo; giữ một chỗ để kết thúc. |
| BASE_FEE_VND | 20000 | Số nguyên không âm, không vượt trần. |
| ADDITIONAL_ITEM_FEE_VND | 1000 | Số nguyên không âm, không vượt trần. |
| MAX_FEE_VND | 1000000 | 0–1.000.000.000 VND. |

Phải bật đồng thời POLICY_SELLER_DELIVERY_ENABLED, POLICY_SELLER_ORDERS_ENABLED, POLICY_MANUAL_OPERATIONS_ENABLED và POLICY_DEMO_SHIPPING_ENABLED; dependency cuối là sổ kiện dùng chung, không biến nguồn fuzcake thành một vận đơn demo cũ. Giới hạn số kiện/sự kiện của sổ này cũng áp dụng; courier giữ một chỗ kết thúc trong cả hai sổ. Nếu giảm giới hạn thấp hơn dữ liệu đang có, cần đối soát và nâng lại giới hạn trước khi bổ sung ghi nhận, không xóa lịch sử để tiếp tục.

PublicConfig.fuzcakeDelivery công bố cấu hình và enabled thực tế theo profile. Tắt feature chỉ chặn lịch mới và lần đầu nhận kiện; vẫn đọc lịch sử, hủy lịch chưa lấy, phục hồi thao tác đã ghi và cập nhật kiện đã lấy khi profile fuzcake còn bật. Bootstrap không có dịch vụ courier fuzcake; không dùng cờ này để đưa hãng hư cấu vào một triển khai thực tế.

## Thông báo

Sự kiện ORDERS gửi riêng cho buyer/seller còn đúng quyền; không gửi cho chính người thao tác. Khi tạo lịch, Admin có permission quản lý cũng nhận yêu cầu điều phối. Thông báo không chứa địa chỉ hoặc nội dung ghi chú. Tôn trọng lựa chọn ORDERS và dùng worker/outbox hiện hành; xem [NOTIFICATIONS](NOTIFICATIONS.md). Không phát thêm thông báo shipment hoặc chuẩn bị trùng cho cùng lần cập nhật courier.

## Nâng cấp và khôi phục

Bổ sung cấu hình bằng init hiện hành, đối chiếu `.env.template` và `.env.fuzcake.template`, giữ credential và lựa chọn runtime. Dừng các writer cũ trước khi đổi phiên bản vì chúng chưa biết khóa cập nhật kiện managed. Sao lưu database và cấu hình riêng, chạy migration `commerce.0025_fuzcake_delivery`, cấp quyền điều phối, rồi khởi động writer cùng phiên bản. Không cần xóa volume, chạy destroy, seed lại hoặc chỉnh dữ liệu cũ thành fuzcake.

Migration chỉ tạo schema, permission và constraint; không tạo lịch lấy, nhận kiện hoặc phí cho đơn cũ. Reverse khi chưa có lịch có thể thực hiện; khi đã có lịch, migration từ chối hạ schema để bảo vệ địa chỉ chụp, phí và audit. Khi phải quay về source cũ, giữ bản schema tương thích hoặc khôi phục bản sao lưu phối hợp đã đối soát; không fake migration hay xóa courier history. Triển khai MANUAL/native/shipping provider thực tế cần adapter và quy trình riêng theo [MANUAL_OPERATIONS](MANUAL_OPERATIONS.md).

[Navigation](../../NAVIGATION.md)

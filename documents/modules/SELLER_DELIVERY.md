[Điều hướng tài liệu](../../NAVIGATION.md)

# Seller delivery arrangements

Seller Studio → Delivery options cho seller công bố phương án giao hàng trước khi customer checkout. Policy `POLICY_SELLER_DELIVERY_ENABLED` mặc định false; fuzcake setup sau xác nhận bật policy này; bootstrap giữ cấu hình do người vận hành lựa chọn. Seller/admin chỉ sửa shop thuộc mình, shop phải active và không suspended. Mỗi shop tối đa 20 option; code ổn định 1–64 ký tự lowercase/digit/hyphen, name 1–150 và instructions 1–2000 ký tự. Không đặt phí vận chuyển tùy ý vào tổng native checkout.

## API

Sau khi đặt đơn, người bán chỉ đổi hãng qua đề nghị được chính người mua chấp nhận. Xem [CARRIER_CHANGES](CARRIER_CHANGES.md) về quyền, API, cấu hình, lịch sử và khôi phục. Điều kiện checkout ban đầu giữ nguyên; `myOrderSellerDelivery` trả phương án hiện có hiệu lực, gồm thay đổi đã được chấp nhận nếu có.

Các field JSON sử dụng snake_case; input GraphQL sử dụng camelCase. Mutation trả Result chuẩn ok/errors; đọc lại query sau thành công.

| Operation | Quyền và dữ liệu |
| --- | --- |
| `officialDeliveryCarriers` | Public; registry code/name/tracking_url chính thức |
| `myStoreDeliveryOptions` | Chủ shop; enabled/items, gồm option inactive |
| `myCheckoutSellerDelivery` | Customer hiện tại; enabled/groups/complete, mỗi group có store_id/store_name/options/selected_id |
| `myOrderSellerDelivery(orderId: ID!)` | Chủ order; các snapshot đã chấp nhận lúc đặt hàng |
| `saveMyDeliveryOption(code: String!, expectedRevision: Int!, input: SellerDeliveryInput!)` | Chủ shop; revision 0 để tạo; đúng revision hiện tại để sửa |
| `selectMySellerDelivery(optionId: ID!, expectedRevision: Int!)` | Customer chọn option active của shop thực sự có trong cart |

SellerDeliveryInput bắt buộc name, carrierCode, feePayer (`RECIPIENT` hoặc `SELLER`), instructions, active. Registry lựa chọn phụ thuộc profile: fuzcake công bố FUZCAKE_DELIVERY, SWEETLEMON_DELIVERY và ULTRAFAZT_DELIVERY; ngoài fuzcake giữ GHN/VIETTEL_POST để tương thích deployment hiện hành. Hãng ngoài profile không được tạo mới hoặc chọn checkout. Owner vẫn có thể đọc và vô hiệu lựa chọn cũ khi giữ nguyên các trường khác. Output option có id/code/name/carrier_code/carrier/fee_payer/instructions/active/revision/fee_notice. tracking_url có thể null. Hãng hư cấu không có link hãng thật; giao diện không hiển thị link tracking khi null. Hãng cũ giữ đường tra cứu của lịch sử; record hãng không nhận diện được được đọc bằng nhãn Unavailable delivery service, không tạo URL giả.

## Xác nhận và phí

Customer phải chọn cho từng shop có managed listing trong cart. Lựa chọn gắn với checkout, variant/số lượng, địa chỉ đầy đủ và revision option. Thay đổi địa chỉ, giỏ hoặc điều kiện seller yêu cầu xác nhận lại. Placement khóa/recheck option rồi lưu snapshot bất biến trong terms_snapshot; sửa option sau đó không đổi điều kiện của đơn đã đặt. Shop không công bố option hợp lệ sẽ chặn bước review/placement với thông báo rõ ràng.

Platform checkout delivery method là ràng buộc native Saleor riêng. Bộ builtin tạo warehouse `cxtra-builtin-dispatch`, shipping zone VN và method `Seller-arranged carrier — fees outside checkout` giá native 0. Đây là phí platform checkout; không có nghĩa carrier giao miễn phí. RECIPIENT trả trực tiếp phí thực tế cho carrier ngoài checkout; SELLER tự trả carrier. Seller handover có thể để phí chưa biết là null nếu snapshot chấp nhận RECIPIENT; không giả thành 0. Customer thấy tracking reference và link chính thức trong tiến độ đơn. Không tự đặt vận chuyển, gọi API mua nhãn, xác nhận đã giao hay thu tiền.

## Bootstrap và dữ liệu

Fuzcake content setup tạo ba lựa chọn hư cấu cho từng shop Seller/Admin, recipient trả phí theo điều kiện đã công bố. Không đặt giá chưa biết thành 0. Registry/seed không tự tạo booking hoặc cập nhật vận đơn; yêu cầu lấy và điều phối thực hiện riêng theo [FUZCAKE_DELIVERY](FUZCAKE_DELIVERY.md). Seed dùng get_or_create, giữ sửa đổi/inactive có sẵn. Shipping app riêng dùng `BUILTIN_SHIPPING_APP_TOKEN` và `SALEOR_SHIPPING_APP_TOKEN`, không đưa token ra browser. Bootstrap không overwrite giá method reserved đã bị sửa thành khác 0; cần chủ dự án đối soát. Cấu hình mẫu chỉ có VN; vận chuyển quốc gia khác cần cấu hình native tương ứng.

## Thứ tự native shipping và chạy lại khi gián đoạn

Trước khi gắn warehouse vào shipping zone, phải có quan hệ warehouse–channel và zone–channel đã được lưu. Bootstrap thực hiện lần lượt: tìm/tạo warehouse reserved bằng slug chính xác; đọc channel và bổ sung warehouse nếu thiếu; tìm/tạo zone có channel; bổ sung channel cho zone có sẵn nếu thiếu; gắn warehouse qua shippingZoneUpdate riêng; cuối cùng tạo/kiểm giá method trong channel. Không gửi addWarehouses cùng lần shippingZoneCreate. Quy tắc cùng channel cũng được nêu trong [changelog chính thức Saleor Dashboard](https://github.com/saleor/saleor-dashboard/blob/main/CHANGELOG.md).

Nếu lần chạy cũ dừng với shippingZoneCreate INVALID tại addWarehouses, giữ nguyên database/volume/credential và chạy lại bootstrap sau khi cập nhật source. Warehouse/channel/category đã tạo được dùng lại; zone/method thiếu được bổ sung. Nếu mất phản hồi sau một mutation thành công, lần bootstrap sau đọc trạng thái trước khi tiếp tục; không tự retry mù trong cùng request. Setup đã hoàn tất không ghi lại các liên kết hoặc giá. Nhiều reserved zone/method trùng tên bị từ chối để operator đối soát; không chọn ngẫu nhiên. Giá reserved khác 0 vẫn bị giữ nguyên và báo cần đối soát.

## Kiểm thử

Domain tests kiểm quyền shop, option revision/cart/address invalidation, snapshot bất biến và carrier allowlist. Hợp đồng native shipping được validate với SDL Saleor 3.23.44; SQLite/mocks không thay thế kiểm Docker/PostgreSQL và vận đơn thật.

## Điều phối fuzcake Delivery

Với FUZCAKE_DELIVERY, người bán không nhập tracking/fee; tạo lịch lấy sau READY_FOR_HANDOVER, Admin hãng xác nhận phí và nhận kiện. Xem [FUZCAKE_DELIVERY](FUZCAKE_DELIVERY.md) về quyền, cấu hình, địa chỉ chụp và API. Seed/registry không tự tạo booking hoặc giao hàng.

## Đồng thuận theo checkout

myCheckoutSellerDelivery và selectMySellerDelivery nhận auctionOfferId tùy chọn để dùng checkout của offer thuộc Buyer. Đồng thuận được ràng buộc user, Store và checkout, nên lựa chọn cho offer đấu giá không ghi đè giỏ thường. Sau khi tạo đơn, snapshot được giữ theo cùng hợp đồng giao hàng đã chấp nhận. Xem [đấu giá và SCO](MARKETPLACE_AUCTIONS.md).

[Navigation](../../NAVIGATION.md)

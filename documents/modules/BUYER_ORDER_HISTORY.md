[Navigation](../../NAVIGATION.md)

# Lịch sử đơn hàng của người mua

## Mục đích và quyền truy cập

`myOrders` giúp người đã đăng nhập tìm lại các đơn của chính họ. Seller và Admin khi gọi API này cũng chỉ thấy đơn mà họ đã mua. Muốn xử lý đơn với tư cách quản trị viên phải dùng [API quản lý đơn](ADMIN_ORDERS.md) và quyền riêng của API đó. Không có tham số chọn người mua hoặc mã đơn Saleor.

Server kiểm lại tài khoản còn hoạt động, mật khẩu chưa thay đổi so với phiên đang dùng và điều kiện đăng nhập của profile hiện hành. Tài khoản được tạo từ dữ liệu fuzcake không được dùng qua profile bootstrap khi fuzcake đã tắt. `orders.history_enabled` phải bật. Tắt chức năng tạo đơn COD không tự tắt lịch sử hoặc chức năng đối chiếu đơn chưa rõ kết quả.

Với thao tác chờ Saleor như đặt đơn, đối chiếu hoặc làm mới chi tiết đơn, server kiểm lại phiên sau khi nhận phản hồi trước khi trả dữ liệu riêng tư. Làm mới đơn kiểm lại dưới khóa tài khoản trước khi ghi snapshot mới. Nếu Saleor đã tạo đơn, việc tài khoản bị khóa trong lúc chờ không được làm mất liên kết đơn đã xác minh hoặc biến kết quả đã rõ thành UNKNOWN: backend vẫn giữ kết quả đó, nhưng từ chối trả dữ liệu cho phiên đã bị thu hồi. Đăng nhập lại khi tài khoản được phép hoạt động để xem kết quả; không gửi lại yêu cầu tạo đơn với mã mới chỉ vì phiên cũ bị từ chối.

## Những đơn xuất hiện trong danh sách

Chỉ các lần đặt đã có bằng chứng tạo đơn, với trạng thái local `CREATED` hoặc `CREATED_REVIEW_REQUIRED`, được đưa vào danh sách. Lần đặt `SUBMITTING`, `UNKNOWN` hoặc `REJECTED` không được coi là đơn mua thành công. Dùng `myPendingOrderPlacement` và các thao tác đối chiếu trong [ORDER_PLACEMENT](ORDER_PLACEMENT.md) để xử lý lần đặt chưa có kết luận.

Trạng thái, giá và thông tin sản phẩm được lấy từ dữ liệu đơn đã lưu, không lấy giá sản phẩm hiện tại. `observedAt` cho biết thời điểm quan sát Saleor gần nhất. `myOrders` không tự gọi Saleor, làm mới dữ liệu, ghi activity, gửi thông báo hoặc thay đổi đơn. Dùng `refreshMyOrder` khi cần đọc lại thông tin mới từ Saleor. Không có kết nối Saleor vẫn có thể đọc lịch sử đã lưu nếu database của nền tảng còn hoạt động.

## Tham số

| Tham số | Bắt buộc và mặc định | Cách dùng và giới hạn |
|---|---|---|
| `first: Int` | Không bắt buộc; mặc định `orders.page_size` | Từ 1 đến `orders.page_size`. Đây cũng là giới hạn tối đa, không tự tăng khi có nhiều kết quả. |
| `order: BuyerOrderHistoryOrder` | Không bắt buộc; mặc định `NEWEST` | `NEWEST` hoặc `OLDEST`, theo thứ tự bản ghi đặt đơn local. Truyền null bị từ chối. |
| `after: String` | Không bắt buộc; bỏ qua hoặc null để lấy trang đầu | Dùng `endCursor` của trang trước, tối đa 2.048 ký tự. Chuỗi rỗng hoặc cursor không hợp lệ trả `CONFLICT`. |
| `beforeId: ID` | Không bắt buộc | Giữ tương thích với client cũ; lấy các bản ghi có ID nhỏ hơn ID này khi `NEWEST`. Không dùng cùng `after` hoặc `OLDEST`. Không cần thay đổi các truy vấn cũ chỉ dùng `beforeId` và `endId`. |
| `filter: BuyerOrderHistoryFilter` | Không bắt buộc; null hoặc bỏ qua là không lọc | Các điều kiện được kết hợp: đơn phải đáp ứng tất cả điều kiện được cung cấp. |

Các trường của `filter`:

| Trường | Mặc định và giới hạn | Kết quả |
|---|---|---|
| `search: String` | Bỏ qua, null hoặc chỉ khoảng trắng là không tìm; tối đa `CATALOG_SEARCH_MAX_LENGTH` | Tìm một cụm liên tiếp trong số đơn, tên sản phẩm, tên biến thể hoặc SKU lúc mua. Bỏ khoảng trắng đầu/cuối, chuẩn hóa Unicode NFC, không chấp nhận ký tự điều khiển. Không tìm theo địa chỉ, email, số tiền hoặc nội dung điều kiện mua. |
| `statuses: [BuyerOrderStatus!]` | Bỏ qua hoặc null là mọi trạng thái; danh sách rỗng bị từ chối | Chọn một hoặc nhiều trạng thái Saleor bên dưới. Tối đa 9 phần tử; giá trị trùng được gộp. |
| `isPaid: Boolean` | Bỏ qua hoặc null là không lọc | `true` chỉ các đơn có thông tin đã thanh toán trong dữ liệu đã lưu; `false` chỉ các đơn chưa được đánh dấu như vậy. Đây không phải xác nhận từ ngân hàng. |
| `needsAttention: Boolean` | Bỏ qua hoặc null là không lọc | `true` chỉ các đơn có `attentionReasons`; `false` chỉ các đơn không có cảnh báo đó. Đây là cảnh báo ghi lúc tạo đơn, không phải danh sách khiếu nại hoặc trạng thái tác nghiệp hiện hành. |
| `placedFrom: DateTime` | Không bắt buộc; phải có múi giờ | Bao gồm bản ghi có `createdAt` local bằng hoặc sau mốc này. |
| `placedUntil: DateTime` | Không bắt buộc; phải có múi giờ | Chỉ lấy bản ghi có `createdAt` local trước mốc này. Nếu có cả hai mốc, `placedUntil` phải sau `placedFrom`. Dùng mốc đầu ngày kế tiếp để lọc hết một ngày. |

`BuyerOrderStatus` chấp nhận `DRAFT`, `UNCONFIRMED`, `UNFULFILLED`, `PARTIALLY_FULFILLED`, `PARTIALLY_RETURNED`, `RETURNED`, `FULFILLED`, `CANCELED`, `EXPIRED`. Đây là trạng thái native trong dữ liệu đơn đã lưu. Không tự chuyển `FULFILLED` thành “khách đã nhận hàng”, hoặc coi `CANCELED` là đã hoàn tiền. Các bước nhận hàng, vận chuyển và hủy đơn có hợp đồng riêng trong [ORDER_DELIVERY](ORDER_DELIVERY.md) và [ORDER_CANCELLATIONS](ORDER_CANCELLATIONS.md).

## Kết quả và cách chuyển trang

`items` giữ các trường summary đã có: `id`, `number`, `paymentMethod`, `status`, `isPaid`, `total`, `attentionReasons`, `observedAt`, `createdAt`. Không trả địa chỉ, email, mã checkout hoặc mã đơn Saleor trong summary. Đọc `myOrder(id)` khi cần chi tiết đơn thuộc tài khoản đang đăng nhập.

`totalCount` là tổng số đơn của người gọi khớp bộ lọc, trước khi giới hạn theo cursor. `hasNextPage` cho biết còn bản ghi sau trang này. `endCursor` và `endId` thuộc bản ghi cuối đang trả; cả hai là null nếu trang rỗng. Cursor của trang cuối vẫn có thể được dùng và sẽ trả trang rỗng nếu không có bản ghi mới phù hợp.

Cursor có chữ ký và gắn với tài khoản, mật khẩu hiện hành, bộ lọc đã chuẩn hóa và chiều sắp xếp. Nó chỉ mang ID local và mã kiểm tra phạm vi; không chứa mật khẩu, từ khóa tìm kiếm hay dữ liệu liên hệ. Khi đổi bộ lọc, đổi chiều sắp xếp hoặc đổi tài khoản, bỏ cursor để lấy trang đầu. `first` có thể thay đổi giữa các trang mà không cần lấy lại cursor. Cursor bị chỉnh sửa hoặc không khớp phạm vi trả `CONFLICT` với hướng dẫn mở lại trang đầu.

Danh sách được đọc tại thời điểm mỗi yêu cầu, không phải ảnh chụp cố định qua nhiều trang. Đơn mới hoặc dữ liệu được làm mới có thể làm số kết quả thay đổi. ID dùng để sắp xếp ổn định trong phạm vi từng chiều; lọc thời gian dựa trên `createdAt`, không phải thời điểm vận chuyển hay nhận hàng. Client nên bắt đầu lại từ trang đầu khi muốn xem kết quả hiện hành từ đầu.

```graphql
query Purchases($filter: BuyerOrderHistoryFilter, $after: String) {
  myOrders(first: 10, order: NEWEST, filter: $filter, after: $after) {
    totalCount
    hasNextPage
    endCursor
    items { id number status isPaid total { gross { amount currency } } }
  }
}
```

```json
{
  "filter": {
    "search": "Charizard",
    "statuses": ["UNCONFIRMED", "FULFILLED"],
    "placedFrom": "2026-11-01T00:00:00+07:00",
    "placedUntil": "2026-12-01T00:00:00+07:00"
  },
  "after": null
}
```

## Cấu hình, nâng cấp và phục hồi

Bootstrap và fuzcake dùng cùng API, quyền sở hữu, migration và bộ lọc. Cấu hình phân trang nằm ở `orders.page_size` trong policy, còn giới hạn tìm kiếm là `CATALOG_SEARCH_MAX_LENGTH` trong `.env`. Profile fuzcake không có một backend hoặc quyền đọc đơn người khác riêng.

Migration `commerce.0023_orderplacement_search_text` thêm trường nội bộ `search_text` và điền lại theo số đơn, tên sản phẩm, tên biến thể và SKU trong các bản ghi hiện có. Migration xử lý theo lô 500 bản ghi, không gọi Saleor, không thay snapshot, tiền, người mua, mã tham chiếu hoặc ngày cập nhật của đơn. Những thông tin mới nhận qua quy trình tạo/đọc lại đơn cập nhật trường tìm kiếm cùng transaction của snapshot. Dữ liệu native cũ hơn snapshot đang lưu không được ghi đè cả snapshot lẫn nội dung tìm kiếm.

Sao lưu database trước nâng cấp và chạy migration theo [GUIDE](../../GUIDE.md), rồi khởi động backend mới. Trường này chỉ phục vụ tìm kiếm, không là nguồn giá hay quyền sửa đơn. Khi quay lại mã trước migration, dừng backend mới trước; migration ngược xóa trường tìm kiếm được suy ra và giữ các bản ghi đơn gốc. Không chạy đồng thời bản cũ ghi snapshot với bản mới phục vụ tìm kiếm: bản cũ không biết cập nhật trường mới. Nếu đã xảy ra, dừng các writer, sao lưu và tái tạo trường tìm kiếm từ snapshot trước khi phục vụ lại.

Tìm kiếm dùng phép so khớp chuỗi của database với bộ lọc người mua trước khi phân trang; chưa có chỉ mục tìm toàn văn hoặc kết quả xếp hạng theo mức liên quan. PostgreSQL là môi trường backend chính. SQLite dùng được cho kiểm tra local nhưng quy tắc không phân biệt hoa/thường của một số ký tự ngoài ASCII có thể khác PostgreSQL. Khi lịch sử lớn, đo truy vấn theo quy mô thực tế trước khi mở rộng hệ thống tìm kiếm.

## Lỗi thường gặp

| Kết quả | Người dùng cần làm gì |
|---|---|
| `AUTH_REQUIRED` | Đăng nhập lại bằng tài khoản còn hoạt động trong đúng profile. |
| `FEATURE_DISABLED` | Người vận hành kiểm tra cấu hình lịch sử; không xóa lần đặt chưa rõ kết quả để mở khóa. |
| `VALIDATION_INVALID` | Kiểm số bản ghi mỗi trang, bộ lọc thời gian, từ khóa, danh sách trạng thái và cách kết hợp cursor. |
| `CONFLICT` tại `after` | Bỏ cursor cũ và tải lại trang đầu với bộ lọc hiện hành. |
| Lỗi GraphQL trước khi chạy resolver | Dùng đúng tên enum, kiểu biến và DateTime có múi giờ; trạng thái như `DELIVERED` không nằm trong enum này. |

[Navigation](../../NAVIGATION.md)

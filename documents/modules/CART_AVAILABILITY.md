[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Khả năng mua local trong giỏ hàng

Giỏ hàng và đặt đơn dùng chung điều kiện marketplace đối với sản phẩm có ownership record local.
Khi shop tạm nghỉ, bị suspended, owner inactive, sản phẩm chưa READY hoặc desiredPublished=false,
người mua được cảnh báo ở dòng giỏ, không được thêm/tăng số lượng của variant đã xác định bị chặn,
và bước tạo order intent từ chối sản phẩm đó. Người mua vẫn giảm/xóa dòng để xử lý giỏ của mình.

Saleor giữ quyền quyết định catalog/channel, giá, thuế, shipping, tồn kho và validation native. Không
unpublish từ xa, sửa stock, auto xóa dòng, thu tiền, đóng shop hoặc phát activity khi kiểm tra giỏ.
Tạm nghỉ shop vẫn là thao tác owner qua saveMyStore(input:{isActive:false}); cờ suspended của admin
độc lập. Kiểm tra local bổ sung cho native validation, không biến Store thành nguồn giá/tồn kho.

## Field và issue

CartLine thêm localPurchaseAllowed:Boolean nullable, chỉ server trả, không nhận input. Field xuất hiện
trong myCart.cart và myCheckout.checkout.cart cũng như cart của các mutation liên quan.

| Giá trị | Ý nghĩa |
|---|---|
| true | Có ManagedProduct đúng native product ID và vượt kiểm tra local tại lúc đọc |
| false | Có ManagedProduct nhưng ít nhất một điều kiện local không cho mua |
| null | Chưa có ownership record local; không suy ra được sự cho phép của marketplace |

true không giữ hàng, không đảm bảo product native còn mua được và không bảo đảm quantityAvailable
đủ cho số lượng muốn mua. null không là lỗi hoặc stock=0. quantityAvailable và giá vẫn lấy nguyên từ
Saleor. Field không trả lý do chi tiết về trạng thái tài khoản/shop hoặc contact của seller.

Khi còn ít nhất một dòng false, myCart/setCartLine thành công trả một WARNING CART_ITEMS_UNAVAILABLE
với params.unavailableLineCount là số **dòng** bị chặn, không phải tổng quantity hoặc số shop. Warning
không làm ok=false, không thay tổng tiền và không che lỗi upstream. Cart rỗng/hết hạn không có warning
này; CART_EXPIRED/CART_RECREATED tiếp tục theo vòng đời checkout hiện có.

Checkout thêm preparationIssues=LOCAL_ITEMS_UNAVAILABLE và detailsComplete=false khi một dòng local
bị chặn. Các field thiếu địa chỉ/email/delivery và native issues vẫn được giữ. Chuẩn bị email/địa chỉ
không tự bỏ sản phẩm khỏi cart; người mua cần giảm/xóa dòng hoặc chờ khả năng mua thay đổi. Snapshot
checkout không phải xác nhận đã tạo order hoặc đã thanh toán.

```graphql
query ReviewMyCart {
  myCart {
    ok
    cart {
      updatedAt
      lines { variantId quantity localPurchaseAllowed quantityAvailable }
      totalPrice { gross { amount currency } }
    }
    warnings { code severity message params }
    errors { code field message }
  }
  myCheckout {
    ok
    checkout {
      detailsComplete
      preparationIssues
      cart { lines { variantId localPurchaseAllowed } }
    }
    errors { code field }
  }
}
```

## setCartLine và khả năng sửa giỏ

| Thao tác | Điều kiện local / kết quả |
|---|---|
| Thêm variant mới đã map trong ManagedProduct | Recheck local trước mutation native; bị chặn trả CART_PRODUCT_UNAVAILABLE, field variantId |
| Tăng quantity của dòng đang có | Kiểm tra cả local variant binding và native product ID từ dòng hiện tại trước native write |
| Đặt lại đúng quantity hiện tại | Chỉ đọc snapshot, không mutation; vẫn cảnh báo nếu đang bị chặn |
| Giảm quantity nhưng vẫn >0 | Cho phép gửi absolute quantity update; Saleor còn quyền từ chối theo native rules |
| quantity=0 | Cho phép xóa; không tạo remote checkout rỗng khi chưa có giỏ |

Input không đổi: variantId:ID! và quantity:Int!, giới hạn theo publicConfig.cart. Không có field để
caller override localPurchaseAllowed, giá, channel, owner hoặc quy tắc availability. Cảnh báo không
được dùng làm lý do gửi tăng số lượng qua API khác. Native errors như STOCK_INSUFFICIENT vẫn trả
đúng ERROR ngay cả khi localPurchaseAllowed=true.

Một variant mới **chưa map local** chưa thể gán cho shop trước native response. API không gọi thêm
lookup hoặc suy owner từ SKU/metadata chỉ để đoán mapping: native cart mutation có thể thành công,
sau đó response có localPurchaseAllowed=false khi product ID vừa được native trả khớp record đang
bị chặn. Client phải hiển thị warning; order preparation vẫn recheck mọi product trước tạo intent.
Nếu dòng đã có thì native product ID chặn tăng quantity cả khi local variant binding đã thay đổi.

Đây là giới hạn của kiểm tra local trước mutation, không phải unpublish/lock variant toàn bộ Saleor.
Giỏ/API trực tiếp ở hệ thống khác không tự chịu local Store gate; native order/paid/stock không đổi
chỉ vì operator tạm nghỉ shop trên fuzzy-pancake. Không hứa rollback native cart khi response mất hoặc shop
đổi trạng thái giữa các hệ thống.

## Kiểm tra ở bước đặt đơn

prepare order đọc checkout hiện tại rồi áp cùng predicate với giỏ cho **mọi native product ID** trong
checkout. Dòng có ManagedProduct bị chặn trả CART_PRODUCT_UNAVAILABLE trước khi ghi OrderPlacement
hoặc gọi native order create. Native merchant product không có local owner giữ luồng native.
Đơn đã tạo và các thao tác giao hàng/receipt/lịch sử không bị hủy khi shop tạm nghỉ; gate chỉ áp cho
ý định mua mới. Retry order intent đã lưu tiếp tục theo idempotency/reconciliation của
[ORDER_PLACEMENT](ORDER_PLACEMENT.md), không tạo lại vì trạng thái shop đã đổi.

Shop mở lại chỉ loại bỏ cờ pause khỏi predicate; các điều kiện khác và native validation vẫn phải đạt.
Đọc giỏ re-evaluate local state mỗi lần, không dùng cache cho trạng thái này. Không thêm policy gate
để client tắt điều kiện. Không thay .env hoặc trạng thái shop khi triển khai phần kiểm tra.

## Bảo mật và kiểm chứng

Session và server-bound CartLink vẫn giới hạn dữ liệu về đúng chủ giỏ. Mutation re-read active account
dưới khóa user trước khi ghi; một request mang User object active cũ không vượt kiểm tra account đã
bị khóa. Guard pending/unknown order vẫn chặn mọi cart write theo [ORDER_PLACEMENT](ORDER_PLACEMENT.md),
kể cả thao tác giảm/xóa trong lúc chưa rõ kết quả đặt đơn.

Assessment dùng một query join ownership/store/owner cho các product ID trong snapshot, không query
từng dòng, không privileged token/native request bổ sung. Không sao chép customer PII hoặc moderation
reason vào warning. Bộ kiểm thử kiểm tra các trạng thái local, alias variant, sửa giỏ an toàn, native
stock errors, field null, batch query, stale identity và chặn intent. SQLite/mock không thay kiểm
chứng PostgreSQL locking hoặc môi trường Saleor thật.

## Thay đổi trạng thái shop

[STORE_STATUS](STORE_STATUS.md) cung cấp owner availability và admin suspension có shared revision/audit. Cart local gate đọc hai cờ hiện tại; history cleanup hoặc update gate tắt không xóa hiệu lực pause/suspension, và không tự cập nhật native publication.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

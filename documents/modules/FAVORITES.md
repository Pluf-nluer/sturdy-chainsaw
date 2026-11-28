[🧭 Điều hướng](../../NAVIGATION.md)

# ❤️ Favorites

Danh sách yêu thích là dữ liệu riêng của từng tài khoản. Django lưu tham chiếu sản phẩm; Saleor cung cấp tên, ảnh, giá và khả năng hiển thị tại thời điểm đọc. Danh sách này không ghi nhận hành vi xem hoặc tìm kiếm và không sử dụng API activity.

## Đối tượng

| Thuộc tính | Kiểu | Mức | Null / mặc định | Quyền và ý nghĩa |
|---|---|---|---|---|
| id | Int | def | Không; DB cấp | ID của bookmark, không phải ID sản phẩm |
| user | ForeignKey | def | Không; session hiện tại | Nội bộ, không trả qua API và không nhận từ client |
| productId | ID / String | req | Không | ID opaque Saleor, tối đa `POLICY_FAVORITES_PRODUCT_ID_MAX_LENGTH`, không quá 255 ký tự |
| createdAt | DateTime | def | Không; server cấp | Thời gian UTC có timezone |
| product | Product | opt | Có | Dữ liệu Saleor được đọc khi client chọn trường này |

Ràng buộc duy nhất `(user, product_id)` chống lưu trùng. Xóa tài khoản xóa bookmark liên quan. Không lưu bản sao tên, giá, ảnh hoặc dữ liệu cá nhân trong bookmark.

## API và luồng xử lý

```graphql
mutation {
  setFavorite(productId: "UHJvZHVjdDox", saved: true) {
    ok errors { code field message params severity } warnings { code message }
  }
}
query {
  favorites(first: 20) {
    id productId createdAt
    product { id name thumbnailUrl media { url alt } priceFrom { amount currency } }
  }
}
mutation {
  setFavorite(productId: "UHJvZHVjdDox", saved: false) {
    ok errors { code field message }
  }
}
```

`setFavorite` yêu cầu `productId` và `saved` khác null. `saved=true` kiểm tra sản phẩm nhìn thấy công khai trong `SALEOR_CHANNEL`, rồi khóa hàng tài khoản trong transaction trước khi kiểm tra giới hạn và thêm. Gọi lại cùng trạng thái không tạo bản ghi trùng. `saved=false` chỉ xóa tham chiếu của chủ session, kể cả khi Saleor mất kết nối; bỏ lưu một mục chưa có vẫn thành công.

`favorites(first?, beforeId?)` yêu cầu đăng nhập. `first` bỏ qua dùng `POLICY_CATALOG_DEFAULT_PAGE_SIZE`, tối đa `POLICY_CATALOG_MAX_PAGE_SIZE`. `beforeId` bỏ qua hoặc null bắt đầu trang đầu; số dương chỉ lấy các ID nhỏ hơn cursor, sắp xếp ID giảm dần. Dùng ID cuối trang làm cursor tiếp theo; kết thúc khi trang rỗng. Cursor không cấp quyền đọc dữ liệu của người khác.

`product=null` khi sản phẩm bị xóa/ẩn, bookmark vẫn giữ để chủ tài khoản có thể bỏ lưu. Lỗi mạng không bị chuyển thành “sản phẩm đã xóa”: API trả lỗi upstream cho trường product. Nếu chỉ chọn `id`, `productId`, `createdAt`, truy vấn không gọi Saleor. Mỗi trường `product` được chọn phát sinh một lần đọc Saleor; dùng trang nhỏ để giới hạn số request.

## Cấu hình và lỗi

Module manifest: `backend/config/modules/favorites.toml`; giá trị lấy từ `.env`. `POLICY_FAVORITES_MAX_ITEMS` giới hạn bookmark mỗi người dùng. API cho chọn kích thước trang và cursor, không cho đổi giới hạn hoặc user.

| Code | Vị trí / tình huống | Hành động |
|---|---|---|
| AUTH_REQUIRED | Session thiếu, hết hạn hoặc tài khoản không hoạt động | Đăng nhập |
| VALIDATION_INVALID | productId rỗng/quá dài; first hoặc beforeId ngoài giới hạn | Sửa tham số |
| NOT_FOUND | productId không nhìn thấy khi lưu | Chọn sản phẩm công khai |
| FAVORITES_LIMIT | productId; danh sách đầy | Bỏ một mục rồi lưu lại |
| UPSTREAM_NETWORK | Kết nối Saleor thất bại | Thử lại; không suy ra sản phẩm đã xóa |
| PROVIDER_UNAVAILABLE | Saleor trả HTTP/schema không hợp lệ | Kiểm tra dịch vụ và schema pin |

Lỗi mutation dùng payload `errors` với severity `ERROR`, thành công có `warnings=[]`. Lỗi query dùng GraphQL `errors`. Thiếu tham số và sai kiểu do lớp GraphQL phân loại theo quy ước [ERRORS](../ERRORS.md). POST vẫn yêu cầu cookie/CSRF như [API_GUIDE](../API_GUIDE.md).

[🧭 Điều hướng](../../NAVIGATION.md)

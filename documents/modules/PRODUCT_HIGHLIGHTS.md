[🧭 Điều hướng](../../NAVIGATION.md)

# Product highlights

F024 được biểu diễn bằng `featuredProducts`: danh sách sản phẩm do operator tuyển chọn qua collection native của Saleor. Đây là lựa chọn biên tập, không phải cá nhân hóa hoặc suy ra độ phổ biến từ tracking. Module activity vẫn không thu thập dữ liệu.

## Cấu hình và quyền hiển thị

| Thuộc tính | Kiểu / mức | Default / quy tắc |
|---|---|---|
| POLICY_CATALOG_FEATURED_ENABLED | Boolean / def | true; false trả FEATURE_DISABLED trước khi gọi upstream |
| POLICY_CATALOG_FEATURED_COLLECTION_SLUG | String / def | cxtra-featured; 1..100 ký tự ASCII thường, chữ/số đầu tiên, phần còn lại chữ/số/dấu gạch ngang |
| SALEOR_CHANNEL | String / def | Channel đang dùng chung với public catalog |
| first | Int / opt/def | POLICY_CATALOG_DEFAULT_PAGE_SIZE; từ 1 đến POLICY_CATALOG_MAX_PAGE_SIZE |
| after | String / opt | Cursor Saleor từ endCursor, tối đa 512 ký tự |

Query công khai, không yêu cầu login. Null của first/after như bỏ qua. Client không truyền slug, channel, token hoặc filter mở rộng. Transport không dùng SALEOR_APP_TOKEN; Saleor quyết định collection/product đã publish và có thể nhìn thấy trong channel. Không dùng quyền quản trị để đọc rồi lọc ở phía client. Response sử dụng cùng ProductPage/Product với [CATALOG](CATALOG.md), gồm gallery và price range live.

`publicConfig.featuredProductsEnabled` công khai cờ tính năng để client chọn có hiển thị khu vực này hay không; không cho phép thay đổi cấu hình. Collection không tồn tại, chưa publish hoặc không nhìn thấy công khai thì trả trang rỗng. Lỗi mạng/schema/provider trả lỗi, không giả thành danh sách rỗng. Thứ tự sản phẩm cố định theo NAME tăng dần trong Saleor; không hứa thứ tự kéo thả collection.

```graphql
query {
  publicConfig { featuredProductsEnabled }
  featuredProducts(first:12) {
    edges { cursor node { id name slug thumbnailUrl priceFrom { amount currency } } }
    hasNextPage endCursor
  }
}
```

Trang tiếp theo truyền after=endCursor của trang trước. Bộ sưu tập có thể được operator sửa giữa các lần đọc; đây không phải snapshot pagination. Giá/tồn kho phải xác nhận lại khi thêm giỏ và checkout.

## Thiết lập collection từ dữ liệu mẫu

1. Chạy builtin-setup theo [BUILTIN_SETUP](../BUILTIN_SETUP.md) để có sản phẩm, tài khoản fuzzy-pancake và app token. Staff Saleor/Dashboard được provision riêng nếu cần quản lý collection native.
2. Chạy `devctl dashboard`, mở URL staff Dashboard được in ra và đăng nhập bằng tài khoản staff Saleor, không phải customer/seller cxtra.
3. Trong phần Collections của Dashboard, tạo collection có slug khớp POLICY_CATALOG_FEATURED_COLLECTION_SLUG, ví dụ cxtra-featured, tên "Featured Products".
4. Thêm các sản phẩm cần giới thiệu, ví dụ sản phẩm Demo đã seed. Publish/assign collection vào channel SALEOR_CHANNEL; từng sản phẩm cũng phải published và được assign channel đó.
5. Gọi featuredProducts qua endpoint cxtra. Nếu rỗng, kiểm tra slug, channel và publication của cả collection và products bằng phiên public không có staff token.

Seed catalog không tự thêm mọi sản phẩm vào collection biên tập, không chiếm collection có sẵn và không chỉnh collection khi chạy seed lại. Seller vẫn chỉ quản lý sản phẩm của Store của họ; việc được đưa vào collection do platform staff có MANAGE_PRODUCTS trong Saleor quyết định. Chỉ cung cấp Dashboard link cho admin phù hợp như [SALEOR_INTEGRATION](../SALEOR_INTEGRATION.md).

Mã lỗi: FEATURE_DISABLED, VALIDATION_INVALID, UPSTREAM_NETWORK, PROVIDER_UNAVAILABLE. Lỗi GraphQL syntax/unknown argument tuân theo registry chung. Không tạo bảng highlight, Elasticsearch hoặc công cụ tracking riêng.

Hợp đồng query được kiểm tra với SDL Saleor 3.23.44 đi kèm source. Tham khảo [Saleor collection](https://docs.saleor.io/api-reference/products/queries/collection).

[🧭 Điều hướng](../../NAVIGATION.md)

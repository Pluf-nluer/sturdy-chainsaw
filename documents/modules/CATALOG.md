[🧭 Điều hướng](../../NAVIGATION.md)

# 🃏 Public Catalog

Saleor là nguồn dữ liệu sản phẩm, category, variants và giá. Adapter chỉ thực hiện các operation cố định, không chuyển tiếp GraphQL tùy ý và không gửi SALEOR_APP_TOKEN. Channel do SALEOR_CHANNEL phía server chọn; khả năng public của Saleor quyết định sản phẩm được hiển thị.

| Đối tượng / thuộc tính | Kiểu | Mức | Ý nghĩa |
|---|---|---|---|
| Product.id, name, slug | ID / String | req | Định danh Saleor |
| description | String/null | opt | JSON rich text của Saleor được giữ dạng string |
| category | Category/null | opt | id, name, slug |
| thumbnailUrl, thumbnailAlt | String/null | opt | Ảnh từ upstream |
| priceFrom, priceTo | Money/null | opt | Gross range của channel |
| Money.amount, currency | Decimal / String | req | Không dùng float để tính tiền phía extension |
| variants | List/null | opt | id, name, sku nullable |
| ProductPage.edges | List | def | cursor và node |
| hasNextPage, endCursor | Boolean / String-null | def | PageInfo từ Saleor |

`products(first?, after?, search?, categoryId?, order=NAME_ASC, minimumPrice?, maximumPrice?, stock?, includeTotal=false)` hỗ trợ tìm và kết hợp bộ lọc ở Saleor. first lấy default và max từ policy; after là cursor opaque từ trang trước. search bị giới hạn CATALOG_SEARCH_MAX_LENGTH. Category gồm cả các category con; không lọc một trang local rồi coi là toàn bộ kết quả.

| Tham số | Kiểu/mặc định | Quy tắc |
|---|---|---|
| minimumPrice/maximumPrice | Decimal nullable, mặc định bỏ qua | Số hữu hạn không âm, maximum không nhỏ hơn minimum; gửi chuỗi Decimal để giữ precision |
| stock | ProductStockFilter nullable | IN_STOCK hoặc OUT_OF_STOCK; không có bộ lọc số lượng kho hay Low stock giả |
| order | ProductOrder, NAME_ASC | NAME_ASC, NAME_DESC, PRICE_ASC, PRICE_DESC, RECENTLY_PUBLISHED |
| includeTotal | Boolean, false | Tổng theo tập lọc native nếu có; null không thành 0 |

Adapter dùng ProductWhereInput, search ở root và DecimalRangeInput của Saleor pin; không dùng Float cho khoảng giá. PRICE dùng MINIMAL_PRICE và RECENTLY_PUBLISHED dùng PUBLISHED_AT. Khoảng giá/sort dựa trên giá listing thấp nhất sau discount trong channel, không phải quote checkout hoặc giá của mọi variant. Thuế có thể làm số hiển thị/thanh toán khác; channel vẫn do server chọn.

CATALOG_SEARCH_PRICE_DIGITS/DECIMALS mặc định 18/6, cho 12 chữ số phần nguyên và sáu phần thập phân. Total digits trong 1..24; decimals trong 0..6 và nhỏ hơn digits. Validation diễn ra trước native query, không format một exponent không giới hạn thành chuỗi lớn. `publicConfig.catalogBrowsing.priceDigits/priceDecimals` công bố cùng giới hạn cho client.

`catalogSearchCurrency` là String nullable, đọc một mẫu public product-price có giới hạn default page size để lấy đơn vị tiền của channel. Mẫu không có giá trả null; sai format/nhiều currency trả PROVIDER_UNAVAILABLE. Không lấy currencyCode từ Channel hoặc dùng staff token. Query không tạo activity/checkout. Mẫu thiếu giá không chứng minh toàn bộ catalog không có giá. [CUSTOMER_SEARCH](../frontend/CUSTOMER_SEARCH.md) mô tả UI và cách phục hồi bộ lọc.

`product(id)` đọc chi tiết theo ID Saleor; không có hoặc không public trả null khi upstream trả null. Giá có thể null nếu channel không cung cấp. Không suy ra tồn kho từ số variants.

```graphql
query {
  products(first: 10, search: "card", order: NAME_ASC) {
    edges { cursor node { id name priceFrom { amount currency } } }
    hasNextPage endCursor
  }
}
```

Mỗi request dùng SALEOR_TIMEOUT_SECONDS và giới hạn response SALEOR_RESPONSE_MAX_BYTES. Không retry mutation; catalog chỉ đọc. UPSTREAM_NETWORK là lỗi kết nối API → Saleor; PROVIDER_UNAVAILABLE là HTTP upstream, response lỗi/schema không phù hợp hoặc quá lớn. Không lộ endpoint nội bộ hoặc lỗi Saleor nguyên văn. GraphQL schema cần tương thích image pin trong .env; không đổi image mà bỏ qua kiểm thử tích hợp.

## Giới hạn đọc công khai cho giao diện

`publicConfig.catalogBrowsing` trả defaultPageSize, maxPageSize và searchMaxLength. Đây là hướng dẫn công khai từ cùng policy/settings mà resolver kiểm; không có channel, token hoặc quyền để client chọn. Frontend mới dùng các trường này thay vì hardcode first. `includeTotal:true` chỉ hiện tổng khi API cung cấp được, null không thành 0. [PUBLIC_COLLECTION](../frontend/PUBLIC_COLLECTION.md) mô tả trang mới, cursor, lỗi và lịch sử thiết bị.

## Danh mục và thư viện ảnh

`categories(first?, after?, parentId?)` trả `edges { cursor node { id name slug } }`, `hasNextPage` và `endCursor`. Khi bỏ qua hoặc truyền null cho `parentId`, API đọc các category gốc ở level 0. Truyền ID để đọc các category con trực tiếp. Parent không tồn tại trả `NOT_FOUND` tại `parentId`. Quyền truy cập là public; category không phải bằng chứng sản phẩm bên trong được public, sản phẩm vẫn phải lọc theo channel.

| Thuộc tính / tham số | Kiểu | Mức | Null / mặc định và giới hạn |
|---|---|---|---|
| Category.id/name/slug | ID/String | req | Không null; nguồn Saleor |
| first | Int | def | Bỏ qua/null dùng default; 1 đến max page size |
| after | String | opt | Bỏ qua/null bắt đầu trang; cursor opaque từ endCursor |
| parentId | ID | opt | Bỏ qua/null là root; ID khác là parent |
| Product.media | List<ProductMedia> | opt | Có thể null hoặc rỗng |
| ProductMedia.id/url | ID/String | req | Không null; URL media Saleor |
| ProductMedia.alt | String | opt | Mô tả accessibility/attribution |

```graphql
query {
  categories(first: 10) {
    edges { cursor node { id name slug } }
    hasNextPage endCursor
  }
  products(first: 10) {
    edges { node { id name media { id url alt } } }
  }
}
```

`media` là thư viện do Saleor trả; client không suy ra URL nguồn gốc từ URL media lưu trữ. Bộ mẫu giữ nguồn gốc ảnh trong metadata, xem [SAMPLE_DATA](../SAMPLE_DATA.md). Lưu sản phẩm vào danh sách riêng dùng [FAVORITES](FAVORITES.md).


## Gian hàng và người bán trong chi tiết sản phẩm

Product.store là field public nullable, gồm id, name, slug, description và seller {displayName, username}. Quan hệ lấy từ ManagedProduct.saleor_id thuộc gian hàng active, không suspended, chủ gian hàng active; chỉ hiện binding READY và desiredPublished=true. Sản phẩm vẫn phải được Saleor xác nhận hiển thị trong channel. Không suy ra chủ sản phẩm từ metadata hoặc tên SKU và không lộ email, điện thoại, bằng chứng pháp lý hay trường tài khoản riêng.

Trang chi tiết sản phẩm hiển thị tên gian hàng, tên/username người bán, mô tả gian hàng và liên kết Visit shop. Nếu chưa có binding hợp lệ, giao diện hiển thị thông tin người bán chưa khả dụng. Schema và các operation/document client được tái sinh bằng export_contracts.py.

[🧭 Điều hướng](../../NAVIGATION.md)

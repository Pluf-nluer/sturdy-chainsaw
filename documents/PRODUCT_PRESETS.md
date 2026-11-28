[🧭 Điều hướng](../NAVIGATION.md)

# Product configuration and presets

`backend/config/modules/products.toml` ánh xạ policy sang `.env`. Các preset là nhãn và quy tắc server, không phải quyền quản trị hoặc chứng nhận chất lượng. Config sai làm startup thất bại; client không được gửi config để hạ giới hạn.

| Biến | Kiểu | Template | Quy tắc / tác dụng |
|---|---|---|---|
| POLICY_PRODUCTS_NAME_MAX_LENGTH | Int dương ≤250 | 200 | Độ dài name, không thay giới hạn lưu trữ |
| POLICY_PRODUCTS_DESCRIPTION_MAX_LENGTH | Int dương | 10000 | Plain text description sản phẩm |
| POLICY_PRODUCTS_MAX_TAGS | Int dương | 20 | Tổng tags mỗi record |
| POLICY_PRODUCTS_TAG_MAX_LENGTH | Int dương | 32 | Mỗi tag không rỗng sau trim kiểm tra |
| POLICY_PRODUCTS_DEFAULT_KIND | Preset | SINGLE | Default khi create bỏ qua kind |
| POLICY_PRODUCTS_DEFAULT_CONDITION | Preset | NEAR_MINT | Default nhãn condition, không đánh giá grading |
| POLICY_PRODUCTS_DEFAULT_LANGUAGE | Preset | ENGLISH | Default nhãn ngôn ngữ |
| POLICY_PRODUCTS_SELLER_PUBLICATION | Preset | APPROVAL_REQUIRED | Quy trình seller publish |
| POLICY_PRODUCTS_TRACK_INVENTORY | Boolean | true | Biến thể mới phải có stock để mua; không áp ngược cho sample đã tồn tại |
| POLICY_PRODUCTS_WAREHOUSE_IDS | Comma-separated IDs | Rỗng | Seller không được đặt stock khi không có ID được cho phép; admin permission có thể chọn kho thật khác |
| POLICY_PRODUCTS_MAX_STOCK | Int dương | 100000 | Quantity stock absolute 0..max |
| POLICY_PRODUCTS_MAX_IMAGES | Int dương | 10 | Số gallery items tối đa trước khi upload thêm |
| POLICY_PRODUCTS_IMAGE_MAX_BYTES | Int dương | 1048576 | Raw JPEG/PNG; base64 và JSON overhead phải vừa DATA_UPLOAD_MAX_MEMORY_SIZE |
| SALEOR_DASHBOARD_URL | URL opt | Rỗng | Chỉ admin đủ quyền nhận link; HTTPS hoặc loopback HTTP, không credentials/query/fragment |
| SALEOR_DASHBOARD_IMAGE | Image tag | ghcr.io/saleor/saleor-dashboard:3.23.35 | Pin independent với Core; không tự đổi sang latest |
| SALEOR_DASHBOARD_HOST_PORT | Host port | 0 | Docker cấp port loopback cho Dashboard |
| SALEOR_PUBLIC_URL | URL opt | Rỗng | Origin sinh URL Saleor; dashboard command cập nhật origin local khi chưa có public override riêng |
| SALEOR_MEDIA_URL | String | /media/ | Media path/base URL Saleor; đổi URL không tự cấu hình storage |
| SALEOR_DASHBOARD_LOCALE | String | EN | Locale upstream Dashboard |

`POLICY_CATALOG_MAX_PAGE_SIZE` không vượt 100 vì giới hạn API Saleor; default page size không vượt max. ID input giới hạn 255 ở model/schema sử dụng, không phải client chọn độ dài arbitrary.

## Preset mô tả sản phẩm

| Nhóm | Giá trị | Ý nghĩa |
|---|---|---|
| kind | SINGLE | Một thẻ/sản phẩm đơn |
| kind | SEALED | Sản phẩm niêm phong như pack/box |
| kind | ACCESSORY | Phụ kiện |
| condition | NEAR_MINT | Nhãn tình trạng gần như mới do người bán khai báo |
| condition | EXCELLENT | Nhãn tình trạng tốt, có thể có dấu sử dụng nhẹ |
| condition | GOOD | Nhãn có dấu sử dụng nhìn thấy |
| condition | PLAYED | Nhãn đã sử dụng rõ |
| language | ENGLISH / JAPANESE / KOREAN / CHINESE | Ngôn ngữ người bán khai báo |
| language | OTHER | Ngôn ngữ không thuộc các nhãn trên |

Một sản phẩm chọn một giá trị cho mỗi nhóm; ba nhóm có thể kết hợp độc lập, ví dụ `SINGLE + NEAR_MINT + JAPANESE`. Không cộng nhiều giá trị cùng nhóm. Tags cho phép nhiều nhãn mô tả; được giữ theo thứ tự input, tags trùng vẫn tính vào giới hạn. Không tự normalize/dịch dữ liệu người dùng hoặc suy ra grading chính thức từ condition.

Các giá trị nằm trong `apps/catalog/presets.py`, enum GraphQL được tạo từ cùng registry. Muốn thêm preset cần cập nhật registry, validation/default tương ứng và tài liệu; không chỉ ghi chuỗi chưa được khai báo vào `.env`.

## Preset publication

| Preset | Hành vi |
|---|---|
| APPROVAL_REQUIRED | Seller chỉ lưu draft; patch nội dung/ảnh của record đang public quay về desiredPublished=false. Sync/image operation bỏ publish trước khi áp nội dung mới. Admin save desiredPublished=true và sync để duyệt |
| DIRECT | Seller được chọn desiredPublished trong Store của mình; ownership, Store lock và Saleor validation vẫn bắt buộc |

Chỉ chọn một preset publication. Đổi preset không tự publish/unpublish toàn bộ catalog; nó điều khiển các operation sau khi service nhận cấu hình mới. Không đồng nhất flag desiredPublished với việc đã publish thành công; đọc syncStatus và catalog thực.

## API cấu hình an toàn

```graphql
query {
  publicConfig {
    productManagement {
      nameMaxLength descriptionMaxLength maxTags tagMaxLength
      defaultKind defaultCondition defaultLanguage kinds conditions languages
    }
  }
  managementAccess {
    sellerPublication allowedWarehouseIds canManageStore canManagePlatform saleorDashboardUrl
  }
}
```

`publicConfig` chỉ hướng dẫn nhập liệu. `managementAccess` yêu cầu session và dùng role/permission thật. Không trả app token, staff password, cấu hình database hoặc cho client chỉnh publication preset. Dùng [PRODUCT_MANAGEMENT](modules/PRODUCT_MANAGEMENT.md) và [STORES](modules/STORES.md) cho bảng đối tượng, req/opt/def và các luồng.

[🧭 Điều hướng](../NAVIGATION.md)

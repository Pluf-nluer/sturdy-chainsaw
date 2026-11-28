[🧭 Điều hướng](../../NAVIGATION.md)

# Store profiles and discovery

Store là ranh giới sở hữu catalog trong cxtra. Chỉ role SELLER hoặc platform admin đủ permission được tạo hồ sơ shop cho chính mình. Phê duyệt hồ sơ seller tạo Store cùng transaction; chỉ dùng storeName làm tên public, không sao chép legalName/evidence vào hồ sơ công khai.

| Thuộc tính | Kiểu | Mức | Default / validation / quyền |
|---|---|---|---|
| id | Int | def | DB cấp; ID local của shop |
| owner | OneToOne<User> | def | Chủ session/applicant được duyệt; không nhận từ client |
| name | String | req khi tạo | Tối đa POLICY_STORES_NAME_MAX_LENGTH (≤150), không chỉ khoảng trắng; field optional khi patch |
| slug | String | def | Tạo từ tên và owner ID, ≤180, unique; không tự đổi khi rename |
| description | Text | opt | Rỗng; giới hạn POLICY_STORES_TEXT_MAX_LENGTH |
| shippingPolicy/returnPolicy | Text | opt | Rỗng; cùng giới hạn text; không tự tạo phương thức shipping Saleor |
| country | String | opt | Rỗng hoặc code tối đa 2 ký tự |
| isActive | Boolean | def/opt | true; owner có thể pause/khôi phục nếu không suspended |
| isSuspended | Boolean | def | false; chỉ admin permission thay qua command riêng |
| logoUrl/logoAlt/logoRevision | String/String/Int | def | URL ảnh hiện tại nullable, alt rỗng và revision 0 khi chưa upload; xem [STORE_LOGOS](STORE_LOGOS.md) |
| createdAt/updatedAt | DateTime | def | Server quản lý |

Patch bỏ qua field giữ nguyên; null bị từ chối; text rỗng xóa nội dung optional. Một tài khoản có một Store. Owner bị khóa không được hiển thị trong public browsing. Không đưa email, điện thoại, legal identity hoặc evidence reference vào StoreType.

```graphql
mutation {
  saveMyStore(input: {name: "Collector Shop", shippingPolicy: "Tracked delivery"}) {
    ok errors { code field message }
  }
}
query {
  myStore { id name slug isActive isSuspended }
  stores(first: 20, search: "Collector") { id name slug description }
  store(slug: "collector-shop-1") { id name shippingPolicy returnPolicy }
}
```

| API | Tham số | Scope và pagination |
|---|---|---|
| saveMyStore | input req | Seller/admin permitted chỉ hồ sơ của mình; name req lần đầu |
| uploadMyStoreLogo / deleteMyStoreLogo | expectedRevision req; ảnh/alt theo mutation | Owner-only, chuẩn hóa ảnh, bytes/metadata atomic; xem [STORE_LOGOS](STORE_LOGOS.md) |
| myStore | Không | Session; trả null nếu chưa có shop, gồm cả shop paused/suspended |
| stores | first/search/afterId opt | Public, chỉ active và không suspended; id tăng dần |
| store | slug req | Public, null khi ẩn/không có |
| adminStores | first/afterId opt | Chỉ platform admin có catalog.manage_all_products; gồm mọi moderation state |
| setStoreSuspended | id/suspended req | Chỉ platform admin; không nhận owner hoặc legal evidence |
| storeProducts | slug req; first/afterId opt | Dùng local UUID cursor và xác nhận visibility Saleor bằng public adapter |

`stores` dùng first/default/max của catalog policy. search không vượt CATALOG_SEARCH_MAX_LENGTH. Dùng id cuối trang làm afterId; kết thúc khi trang rỗng. `storeProducts` chỉ chọn ManagedProduct READY và desiredPublished=true thuộc shop đó, rồi batch đọc Saleor không app token để kiểm tra channel. Trả `products`, `endId`, `hasNextPage`; dùng endId làm afterId. Có thể nhận trang rỗng nhưng hasNextPage=true khi upstream đã ẩn các sản phẩm trong batch; tiếp tục cursor để duyệt hết.

Suspension khóa mutation của seller và ẩn hồ sơ/shop listing trong cxtra. Nó không tự chạy bulk unpublish mọi sản phẩm trong Saleor. Admin muốn gỡ khỏi catalog Saleor cần đặt publication của từng sản phẩm hoặc dùng công cụ upstream có chủ đích. Không suy ra rằng một flag Store đã thay đổi mọi channel upstream.

Lỗi: AUTH_REQUIRED, AUTH_FORBIDDEN, NOT_FOUND, VALIDATION_REQUIRED, VALIDATION_INVALID và lỗi upstream cho storeProducts. Thao tác hồ sơ dùng envelope Result; lỗi query dùng GraphQL errors. Xem [SELLER_ONBOARDING](SELLER_ONBOARDING.md), [PRODUCT_MANAGEMENT](PRODUCT_MANAGEMENT.md) và [PRODUCT_PRESETS](../PRODUCT_PRESETS.md).

Manifest `stores.toml` đọc POLICY_STORES_NAME_MAX_LENGTH (template 150) và POLICY_STORES_TEXT_MAX_LENGTH (template 10000) từ `.env`. Đây là giới hạn riêng của profile Store, không tự thay đổi giới hạn sản phẩm.

## Hiệu lực tạm nghỉ trên giỏ

[CART_AVAILABILITY](CART_AVAILABILITY.md) bổ sung cảnh báo dòng hàng và chặn thêm/tăng variant đã map khi isActive=false. Người mua vẫn giảm/xóa; order preparation kiểm tra lại mọi native product ID. Không coi local pause là unpublish từ xa trên Saleor.

## Trạng thái có revision và audit

[STORE_STATUS](STORE_STATUS.md) mô tả setMyStoreAvailability, setStoreModerationStatus và owner/admin status history. StoreType có statusRevision; saveMyStore isActive và setStoreSuspended cũ cũng ghi audit khi đổi cờ, giữ quyền legacy được nêu riêng. Admin mở khóa giữ nguyên lựa chọn tạm nghỉ của owner.

## Phân trang thư mục công khai

`storeDirectory(search?,first?,afterId?,seller?,country?,order=DIRECTORY,after?,includeTotal=false)` trả `{stores,hasNextPage,endId,endCursor,totalCount}`. first bỏ qua/null lấy default, từ 1 đến max của catalog policy. search/seller bỏ qua/null như rỗng, trim/NFC, giới hạn CATALOG_SEARCH_MAX_LENGTH và không nhận control/surrogate. seller chỉ tìm display name; country bỏ qua/null/rỗng là mọi vị trí, giá trị khác chuẩn hóa uppercase và đối chiếu CountryCode dùng chung ở apps/core/countries.py.

| Tham số/trường | Kiểu, null và giới hạn | Ý nghĩa |
|---|---|---|
| order | StoreDirectoryOrder; bỏ qua DIRECTORY, null bị từ chối | DIRECTORY theo ID tăng, NAME_ASC/DESC theo tên không phân biệt hoa thường với ID phân định, NEWEST theo createdAt/ID giảm |
| after | String nullable, tối đa 2.048 ký tự | Cursor ký có version/hash điều kiện và giá trị sort công khai; chỉ dùng với cùng search/seller/country/order |
| afterId | Int nullable, không âm | Tương thích ID tăng với DIRECTORY; không kết hợp after hoặc sort khác |
| includeTotal | Boolean, mặc định false | Đếm toàn bộ tập đã lọc trước cursor, không đếm riêng page |
| endCursor/endId | String/Int nullable | Mốc cuối; null khi page rỗng. Sort khác dùng endCursor, không dùng endId như con trỏ được sắp theo tên |
| totalCount | Int nullable | Tổng khi yêu cầu includeTotal; null không là 0 |

Có lookahead một bản ghi ngoài page để tính hasNextPage. Cursor hỏng hoặc khác scope trả CONFLICT ở after, yêu cầu mở lại trang đầu; không bỏ qua rồi âm thầm mở rộng kết quả. Cursor không chứa contact, không chọn owner và không cấp quyền. Store thay tên/trạng thái giữa các lượt đọc có thể chuyển vị trí; đây không phải snapshot database. Mỗi trang vẫn kiểm visibility mới.

`storeCountries` trả danh sách String không null, gồm code hợp lệ của các store public, đã khử trùng/sắp xếp. Đây là vị trí khai ở profile, không phải phạm vi giao hàng. Không trả country chỉ xuất hiện trong store đóng, suspended hoặc owner inactive. [CUSTOMER_SEARCH](../frontend/CUSTOMER_SEARCH.md) giải thích tên country hiển thị và form kết hợp.

Danh sách giữ visibility với stores cũ: store mở, không suspended, owner active; stores cũ vẫn theo ID tăng. Trường sellerDisplayName chỉ trả display name hoặc Store team nếu tên cũ không có, không trả email/username. Không thay ownership hoặc trạng thái của profile. Store detail/products vẫn yêu cầu Saleor xác nhận sản phẩm công khai. [PUBLIC_COLLECTION](../frontend/PUBLIC_COLLECTION.md) mô tả UI và những chỉ số/chức năng không được suy từ API đọc này.

[🧭 Điều hướng](../../NAVIGATION.md)

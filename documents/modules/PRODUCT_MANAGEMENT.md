[🧭 Điều hướng](../../NAVIGATION.md)

# Product management

Saleor giữ sản phẩm, biến thể, ảnh, giá theo channel và stock. Backend giữ quyền sở hữu gian hàng và trạng thái mong muốn của sản phẩm. Metadata upstream không được dùng để xác định quyền; seller không nhận app token hoặc tài khoản staff Saleor.

## Quyền và phạm vi

| Chủ thể | Chức năng |
|---|---|
| CUSTOMER | Đọc catalog công khai; không có quyền quản lý |
| SELLER | Tạo/sửa/xóa/đồng bộ sản phẩm thuộc Store của mình; ảnh và stock cùng phạm vi |
| ADMIN có `catalog.manage_all_products` | Quản lý record thuộc mọi Store; chuyển quyền sở hữu; sửa/xóa cả sản phẩm Saleor chưa có record local |
| ADMIN chỉ có role hoặc is_staff | Không tự có quyền toàn nền tảng |
| Django superuser role ADMIN | Có permission theo cơ chế Django |

Seller truyền ID shop/sản phẩm khác không mở rộng scope; trả NOT_FOUND hoặc danh sách rỗng. Shop bị tạm dừng/suspended không nhận mutation quản lý từ seller. Seller vẫn đọc được danh sách record của mình và hồ sơ shop để thấy trạng thái. Admin có permission dùng Dashboard Saleor khi cần đầy đủ chức năng upstream, gồm các biến thể phức tạp chưa được chiếu vào interface đơn biến thể.

`managementAccess` trả flag theo caller; `saleorDashboardUrl` chỉ có cho admin đủ quyền. URL không tự đăng nhập và không chứa token. URL loopback không được trả khi ứng dụng đang bật ngrok. Đăng nhập Dashboard bằng tài khoản staff Saleor riêng, không dùng mật khẩu của ứng dụng. Seller dùng API fuzzy-pancake vì quyền MANAGE_PRODUCTS của staff Saleor không biểu diễn ranh giới Store local.

## ManagedProduct

| Thuộc tính | Kiểu | Mức | Null / mặc định và ý nghĩa |
|---|---|---|---|
| id | UUID | def | Server sinh; ID local dùng trong mutation quản lý |
| storeId | Int/FK | req khi tạo | Owner lấy từ Store server; chỉ admin đổi bằng mutation riêng |
| saleorId | ID | opt | Null trước khi sync; không nhận từ client |
| variantId | ID | opt | Null trước sync; biến thể chính do server liên kết |
| name | String | req khi tạo | Không rỗng; tối đa POLICY_PRODUCTS_NAME_MAX_LENGTH |
| slug | String | def/opt | Tạo từ tên + UUID nếu bỏ qua; ≤255, duy nhất |
| description | String | opt | Mặc định rỗng; plain text được escape khi tạo EditorJS paragraph |
| productTypeId | ID | req khi tạo | Type Saleor có sẵn; không đổi type của record bằng patch |
| categoryId | ID | opt | Mặc định rỗng; chuỗi rỗng xóa category khi sync |
| sku | String | req khi tạo | Không rỗng, ≤255; duy nhất toàn Saleor/local registry |
| desiredPrice | Decimal | req | Giá mong muốn từ input `price`; tối đa 16 digits/3 decimals; không phải checkout quote |
| kind/condition/language | String preset | def/opt | Default từ policy; tổ hợp nhãn độc lập |
| tags | List<String> | opt | Default []; giới hạn số lượng/độ dài; [] xóa tags |
| desiredPublished | Boolean | def | false khi tạo; seller bị giới hạn theo preset publication |
| syncStatus | String | def | PENDING, READY, FAILED, DELETED |
| revision | Int | def | Bắt đầu 1; patch/media/stock/transfer/delete tăng revision |
| created_by/updated_by | FK User | def | Nội bộ; caller được gán phía server |
| createdAt/updatedAt | DateTime | def | Thời gian lưu local; không phải thời gian thanh toán |

Field input bỏ qua khi patch giữ giá trị; null bị từ chối. `description:""`, `categoryId:""`, `tags:[]` có ý nghĩa xóa tương ứng. Name/SKU/type/slug không được rỗng. ProductInput dùng các field optional ở schema để dùng chung create/patch; service kiểm tra các trường req theo luồng. Không nhận saleorId, variantId, owner, syncStatus, revision mới hoặc actor từ client.

## API cho seller và admin quản lý record

```graphql
query {
  myStore { id name slug isActive isSuspended }
  managementAccess {
    canManageStore canManagePlatform sellerPublication allowedWarehouseIds saleorDashboardUrl
  }
  managementProductTypes { id name }
  managementWarehouses { id name }
  managedProducts(first: 20) {
    id storeId saleorId variantId name desiredPrice desiredPublished revision syncStatus tags
  }
}
mutation {
  saveManagedProduct(storeId: 1, input: {
    name: "Sample Card", productTypeId: "UHJvZHVjdFR5cGU6MQ==",
    sku: "SHOP-1-CARD-001", price: "25000", kind: SINGLE,
    condition: NEAR_MINT, language: ENGLISH, tags: ["collector"]
  }) {
    ok product { id revision syncStatus } errors { code field message }
  }
}
```

Dùng ID/revision trả về, không copy UUID mẫu:

```graphql
mutation($id: UUID!, $revision: Int!) {
  syncManagedProduct(id: $id, expectedRevision: $revision) {
    ok product { id saleorId variantId revision syncStatus }
    errors { code field message }
  }
}
```

| Operation | Input req | Tác dụng |
|---|---|---|
| saveManagedProduct | input; create cần storeId/name/productTypeId/sku/price; patch cần id/expectedRevision | Lưu desired state PENDING, chưa tuyên bố sync thành công |
| syncManagedProduct | id, expectedRevision | Áp desired revision vào Saleor; READY khi toàn bộ bước thành công |
| deleteManagedProduct | id, expectedRevision | Xóa upstream; giữ tombstone DELETED local |
| setManagedStock | id, expectedRevision, warehouseId, quantity | Quantity tuyệt đối, 0..max_stock; bật trackInventory của biến thể |
| uploadManagedImage | id, expectedRevision, imageBase64; alt opt | JPEG/PNG dạng base64 thuần, không data URL; multipart tới Saleor |
| deleteManagedImage | id, expectedRevision, mediaId | Kiểm tra media thuộc gallery trước khi xóa |
| reassignManagedProduct | id, expectedRevision, storeId; chỉ admin | Chuyển record sang Store khác; đặt PENDING và desiredPublished=false |
| managedProducts | first/afterId/storeId opt | Local UUID keyset tăng dần; seller luôn scope theo owner |
| managedProductMedia | id req | Đọc gallery riêng, gồm draft; không nhận Saleor productId tùy ý |

`ManagementResult` có `ok`, `product` nullable, `errors` list. Lỗi dự kiến trả ok=false; lỗi parse/type hoặc ngoài dự kiến dùng GraphQL errors. Expected revision phải bằng revision hiện có; stale patch không ghi đè dữ liệu. Sync không tăng revision vì chỉ áp cùng desired state; thay đổi nội dung làm tăng revision.

## Chu trình đồng bộ

1. Save desired state với quyền sở hữu được kiểm tra bằng ORM.
2. Sync khóa record/Store trong transaction; dùng app token server để gọi fixed operations.
3. Tìm upstream product qua Saleor ID đã liên kết hoặc externalReference `cxtra-listing-<UUID>` khi tạo chưa hoàn tất. Biến thể có externalReference ổn định riêng.
4. Với draft đang tồn tại, bỏ publish trước khi đổi nội dung. Tạo/sửa product, biến thể, channel listing và giá bằng API Saleor.
5. Publish theo desired state chỉ sau các bước dữ liệu/giá thành công. Khi lỗi, desired state được giữ, status FAILED; explicit sync tiếp tục bằng cùng UUID/revision.

Không có distributed transaction: Saleor có thể đã ghi dù client mất response. Không tự retry mutation. Tạo/biến thể dùng reference ổn định để phục hồi; ảnh upload không có idempotency key upstream, nên sau lỗi mạng phải đọc gallery trước khi gửi lại. Không coi retry ảnh là exactly-once.

`APPROVAL_REQUIRED` cấm seller tự đặt desiredPublished=true. Seller patch một record đã publish tự chuyển desired state về draft; sync sẽ bỏ public trước khi thay nội dung. Thêm/xóa ảnh cũng bỏ public trước khi thay gallery. Admin duyệt bằng saveManagedProduct input desiredPublished=true rồi sync revision mới. `DIRECT` cho seller chọn publication, vẫn chịu kiểm tra Store và quyền sở hữu.

Chuyển Store thay quyền local ngay; seller cũ mất truy cập. Metadata/publication Saleor của record chuyển Store được đồng bộ bằng sync, không thay tự động bởi việc đổi FK; danh sách công khai Store chỉ lấy READY và desiredPublished=true. Catalog công khai Saleor có thể còn phiên bản cũ tới khi sync. Việc chuyển catalog không chuyển quyền sở hữu các đơn hàng đã phát sinh.

## Quản trị toàn bộ Saleor catalog

```graphql
query {
  adminStores(first: 20) { id name slug isActive isSuspended }
  adminProducts(first: 20, search: "Demo") {
    products { id name slug description }
    endCursor hasNextPage
  }
}
mutation {
  adminEditProduct(productId: "UHJvZHVjdDox", input: {name: "Updated name"}) {
    ok errors { code field message }
  }
}
```

`adminProducts` dùng cursor Saleor và không lọc channel để bao gồm draft/chưa gán channel. `adminEditProduct(productId,input,expectedRevision?)` sửa name/description/publication; `adminDeleteProduct(productId,expectedRevision?)` xóa toàn nền tảng. Nếu sản phẩm đã liên kết local, expectedRevision là bắt buộc khớp để bảo vệ patch. Sản phẩm chưa có record vẫn có thể sửa/xóa; không đoán owner qua metadata. Các thao tác này không tạo record sở hữu tự động.

Admin edit từ xa có thể thành công một phần nếu một bước sau lỗi. Đọc lại Saleor/local trước khi gửi lại. Khi link local tồn tại, các giá trị được chỉnh tương ứng được cập nhật vào desired state/revision; direct edit không xác nhận các field PENDING khác đã sync.

## Ảnh, stock và giới hạn

Ảnh raw tối đa theo image_max_bytes, chỉ nhận JPEG/PNG một khung hình, tối đa 16 triệu pixel và giải mã được hoàn toàn. Backend kiểm trước khi gọi Saleor hoặc đổi trạng thái công bố; Saleor vẫn xác thực khi upload. Không fetch URL tùy ý, không đọc đường dẫn file trên server. JSON body bao gồm base64 phải vừa DATA_UPLOAD_MAX_MEMORY_SIZE; cấu hình không phù hợp làm startup thất bại. Alt optional ≤255; mặc định rỗng. `managedProductMedia { id url alt }` trả gallery thực từ Saleor. Không trả thành công khi upstream từ chối.

Khi xóa ảnh, backend xác nhận Saleor trả ID của chính ảnh và sản phẩm đã yêu cầu, cùng danh sách lỗi rỗng. Phản hồi thiếu định danh hoặc trả định danh khác được xử lý như kết quả chưa xác định. Xác nhận này áp dụng cho bản ghi gallery; vòng đời tệp vật lý dùng chung cần kiểm chứng riêng.

Khi policy yêu cầu duyệt ảnh của Seller, backend ẩn sản phẩm trên Saleor trước khi sửa gallery. Nếu Saleor đã xác nhận ẩn rồi trả lỗi ở bước sửa gallery, backend lưu desiredPublished=false và tăng revision nếu trạng thái local thay đổi. Mutation vẫn trả lỗi gốc. Nếu mất phản hồi hoặc nhận kết quả không xác định ở bước sửa gallery, backend đặt syncStatus=FAILED và tăng revision để chặn gửi lại ảnh hoặc xóa ảnh ngay cả khi dùng revision mới. Đọc lại managedProducts và managedProductMedia để đối chiếu kết quả trước khi đồng bộ sản phẩm và quyết định thao tác tiếp. Backend không tự thử lại thao tác gallery. Nếu mất phản hồi ngay ở lệnh ẩn, backend dừng trước khi sửa gallery, lưu desiredPublished=false làm đích phục hồi, đặt FAILED và tăng revision. desiredPublished là đích local trong trường hợp này; Saleor chưa xác nhận trạng thái. Gọi syncManagedProduct với revision mới để áp dụng đích ẩn, rồi đọc lại gallery trước khi quyết định thao tác mới. Lỗi đọc channel hoặc từ chối lệnh ẩn có kết quả rõ giữ revision hiện hành.

Stock chỉ được đặt khi record READY và có variantId. Seller chỉ chọn warehouse ID trong allowlist; admin có permission được chọn warehouse thực khác. `managementWarehouses` chỉ trả id/name; seller không được đọc địa chỉ hoặc warehouse ngoài allowlist. Danh sách type/warehouse giới hạn 100 lựa chọn. Các kho phải tồn tại và được liên kết đúng channel/shipping trong Saleor; đặt quantity không tự cấu hình vận chuyển.

Biến thể mới mặc định theo dõi inventory; chưa có stock không đồng nghĩa có hàng. Các sample product dùng trackInventory=false để thử catalog, không phải chính sách kho kinh doanh. Module chiếu một biến thể chính cho mỗi managed product, không thay thế toàn bộ công cụ attributes/variants/bulk management của Saleor Dashboard. Type có thuộc tính bắt buộc cần dùng cấu hình/type thích hợp; input attributes động không được chuyển tiếp tùy ý.

## Lỗi và tài liệu liên quan

AUTH_REQUIRED, AUTH_FORBIDDEN, NOT_FOUND, CONFLICT chỉ phạm vi phiên/quyền/owner/revision. VALIDATION_REQUIRED, VALIDATION_INVALID chỉ input/field hoặc preset. INTEGRATION_NOT_CONFIGURED chỉ app token thiếu; UPSTREAM_NETWORK và PROVIDER_UNAVAILABLE phân biệt kết nối và lỗi HTTP/schema. Không echo raw upstream message, credential hoặc SQL. FAILED chỉ được ghi sau khi record và revision đã được cấp quyền; truy cập trái phép không được làm thay trạng thái record khác.

Xem [PRODUCT_PRESETS](../PRODUCT_PRESETS.md), [STORES](STORES.md), [BUILTIN_SETUP](../BUILTIN_SETUP.md), [SALEOR_INTEGRATION](../SALEOR_INTEGRATION.md) và [ERRORS](../ERRORS.md).

## Currency guard cho post-grading drafts

[GRADING_LISTINGS](GRADING_LISTINGS.md) tạo local draft với expectedCurrency theo currency đã được owner chọn từ active channel offer. Field đọc được ở ManagedProductType, không có trong ProductInput. synchronize kiểm lại channel currency trước mutation đầu tiên; sai trả CATALOG_CURRENCY_MISMATCH, không đổi số tiền. Product cũ giữ field blank/null và behavior trước; migration không đoán currency hoặc đổi giá.

## Ngưỡng tồn kho và không gian Seller

ManagedProduct có lowStockThreshold tùy chọn từ 1 đến 1.000.000; để null dùng DEFAULT_LOW_STOCK_THRESHOLD, mặc định 10. Public product chỉ trả availability: IN_STOCK, LOW_STOCK hoặc OUT_OF_STOCK; không trả số lượng. Khi Saleor không cung cấp quantityAvailable hợp lệ, availability là null và UI không được biến thành hết hàng. Số này là lượng khả dụng theo channel của Saleor, không phải khẳng định số hàng vật lý trong kho.

myManagedProducts trả sản phẩm thuộc gian hàng của chính người gọi, kể cả Admin. managedProducts quản trị toàn nền tảng vẫn có quyền riêng như trước. Việc hiện tab Seller không tự mở quyền sửa sản phẩm gian hàng khác.

## Xóa sản phẩm được dùng trong phiên credit

Cả Seller và Admin đi qua kiểm tra nghĩa vụ trên backend trước lệnh xóa Saleor. Sản phẩm còn phiên credit mở, đang chờ thanh toán, ở giai đoạn SCO hoặc còn khoản credit bị giữ trả `CONFLICT`. Khi nghĩa vụ đã kết thúc và khoản giữ bằng không, đường xóa tiếp tục theo revision và quyền hiện hành. Kiểm tra này áp dụng cho hai lệnh xóa của nền tảng. Saleor vẫn quản lý dữ liệu sản phẩm và tồn kho native.

Kho tệp sản phẩm local, upload video, chia sẻ tham chiếu và đóng gian hàng vĩnh viễn theo [PRODUCT_MEDIA](PRODUCT_MEDIA.md).

## Nghĩa vụ đấu giá và tồn kho

Mọi đường sửa có khóa và xóa sản phẩm kiểm nghĩa vụ credit đang hoạt động, kể cả Admin catalog. Không sửa stock, variant, giá hoặc nội dung sản phẩm để bỏ qua một khoản giữ. Chỉ tiếp tục khi nghĩa vụ đã được giải quyết qua luồng đấu giá hoặc đơn tương ứng.

marketplaceProductInventory quan sát native onHand/allocated/reserved/available theo warehouse, có nguồn giữ, cursor và tổng số toàn phạm vi. marketplaceInventoryIntents cùng phần chi tiết cho biết intent local, kết quả chưa rõ và timeline có quyền. Các API này không cấp khả năng giải phóng hàng bằng một nút chung. Xem [đấu giá và SCO](MARKETPLACE_AUCTIONS.md).

[Điều hướng tài liệu](../../NAVIGATION.md)

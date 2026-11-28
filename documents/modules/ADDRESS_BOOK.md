[🧭 Điều hướng](../../NAVIGATION.md)

# 📍 Address Book

Sổ địa chỉ riêng của tài khoản. Không tạo cart hoặc thay thế địa chỉ checkout của Saleor. Địa chỉ dùng cho checkout phải được kiểm tra lại theo contract Saleor.

| Thuộc tính | Kiểu | Mức | Giới hạn / mặc định |
|---|---|---|---|
| id | ID | def | Server sinh; mutation nhận Int id |
| user | FK nội bộ | def | Chủ session; không nhận từ client |
| label | String | opt | Rỗng, tối đa 80 |
| recipient | String | req khi tạo | 150 |
| phoneNumber | String | opt | Rỗng hoặc E.164, 16 |
| company | String | opt | Rỗng, 150 |
| streetLine1 | String | req khi tạo | 255 |
| streetLine2 | String | opt | Rỗng, 255 |
| city | String | req khi tạo | 120 |
| district, region | String | opt | Rỗng, 120 mỗi field |
| postalCode | String | opt | Rỗng, 30 |
| country | String | req khi tạo | Hai chữ ASCII, chuẩn hóa uppercase; chỉ kiểm tra cú pháp |
| deliveryNote | String | opt | Rỗng, 500 |
| isDefault | Boolean | def | false; nhiều nhất một default/user |
| createdAt, updatedAt | DateTime | def | Server quản lý |

## Đọc và tìm địa chỉ

Mọi thao tác yêu cầu session đang hoạt động và đúng profile; server đọc lại tài khoản hiện tại. Tài khoản bị khóa, credential đã đổi hoặc persona fuzcake khi profile tắt không được đọc/ghi bằng context cũ. Customer, Seller và Admin đều chỉ truy cập sổ của chính mình; role Admin không mở sổ người khác qua các API này.

| Operation | Tham số | Kết quả |
|---|---|---|
| addresses | first:Int opt | API tương thích: tối đa một trang, default trước rồi ID tăng; không có cursor |
| addressBook | first:Int opt, after:String opt, search:String opt, country:String opt, isDefault:Boolean opt, order:AddressBookOrder def | addresses, totalCount toàn tập đã lọc, hasNextPage, endCursor và defaultAddress |
| myAddress | id:Int req | Một entry của caller; ID ngoài scope hoặc không có cùng trả NOT_FOUND |

AddressBookOrder gồm DEFAULT_FIRST (mặc định, default trước rồi ID tăng), NEWEST (ID giảm) và OLDEST (ID tăng). Order null tường minh bị từ chối. first bỏ qua/null dùng policy default; phải từ 1 tới max_page_size. after bỏ qua/null là trang đầu; rỗng/hỏng/khác chủ hoặc khác điều kiện trả CONFLICT, không tự bỏ cursor rồi mở rộng tập kết quả.

Search chuẩn hóa NFC/trim, không chấp nhận control/surrogate hoặc quá CATALOG_SEARCH_MAX_LENGTH. Tìm trong label, recipient, company, các dòng đường, city/district/region, postal code và country; không tìm phone/deliveryNote. Country bỏ qua/null/rỗng là mọi country, giá trị có hai chữ ASCII và chuẩn hóa uppercase theo cùng giới hạn cú pháp của model. isDefault bỏ qua/null là cả hai, false vẫn là điều kiện lọc hợp lệ. Điều kiện được áp trước count và phân trang; không lọc một trang ở client rồi coi là toàn bộ kết quả.

DefaultAddress là default hiện tại của chính caller, độc lập với search/country/isDefault và trang. Không có default thì null, không tự chọn một địa chỉ khác. Cursor được ký, gắn owner/credential và các điều kiện/thứ tự; nội dung chỉ có ID, cờ default và scope digest, không chứa tên/địa chỉ/liên hệ/password. Nó không cấp quyền hoặc là snapshot database; sửa địa chỉ/default giữa các lần đọc có thể đổi vị trí. Bắt đầu lại từ trang đầu khi cần danh sách hiện tại.

## Tạo, sửa, xóa và đặt mặc định

SaveAddress(input,id?,expectedUpdatedAt?) không có id thì tạo, có id thì patch entry của chính chủ. Bỏ qua field giữ nguyên khi patch; null trong input bị từ chối. Input optional trong GraphQL để dùng chung patch; server vẫn bắt các field req khi tạo. DeleteAddress(id,expectedUpdatedAt?) chỉ xóa entry của caller. SetDefaultAddress(id,expectedUpdatedAt?) chọn một địa chỉ đang có, cùng guard/transaction với saveAddress(isDefault:true). Các mutation trả ok/errors/warnings theo Result; đọc myAddress/addressBook để lấy dữ liệu sau ghi.

ExpectedUpdatedAt là DateTime tùy chọn để tương thích client cũ: bỏ qua/null giữ hành vi ghi cũ; khi cung cấp phải có timezone và khớp updatedAt đã đọc của entry. Giá trị cũ trả CONFLICT trước đổi dữ liệu; DateTime thiếu timezone trả VALIDATION_INVALID. Guard này dùng cho entry đã có, không để client tự đặt timestamp. Sau khi mất phản hồi ghi, đọc lại để xác nhận thay vì tự gửi lại mutation theo dữ liệu cũ.

Server khóa User trước, kiểm lại identity/profile, kiểm owner và timestamp rồi validate/lưu trong transaction. Khi đổi default, cờ và updatedAt của default cũ cũng thay đổi nên form cũ phát hiện được chuyển default. Validation lỗi rollback cả cờ cũ; database vẫn có conditional unique constraint. Địa chỉ đầu tiên tự là default. Xóa default hoặc đặt isDefault:false được phép để không có default và không tự chọn mục khác. Các thao tác không ghi activity/consent hoặc gọi Saleor/ngân hàng.

## Cấu hình và lỗi

Pagination dùng POLICY_CATALOG_DEFAULT_PAGE_SIZE/POLICY_CATALOG_MAX_PAGE_SIZE hiện hành, được công bố qua publicConfig.catalogBrowsing. Search dùng CATALOG_SEARCH_MAX_LENGTH cùng contract tìm kiếm chung. Các giá trị nằm trong .env template; backend của bootstrap/fuzcake đọc cùng policy. Không cần secret, provider, migration hoặc chạy seed để dùng API sổ địa chỉ. Client không được tăng giới hạn bằng input.

Lỗi gồm AUTH_REQUIRED, NOT_FOUND, VALIDATION_INVALID, PARAMETER_UNKNOWN và CONFLICT; parse/type/coercion errors xảy ra trước resolver. Các lỗi input hiển thị thông điệp dễ hiểu theo [ERRORS](../ERRORS.md), không trả dữ liệu sổ của người khác hoặc raw database exception.

```graphql
mutation {
  saveAddress(input: {recipient: "Card Collector", streetLine1: "12 Main Street",
    city: "Bangkok", country: "TH", label: "Home", isDefault: true}) {
    ok errors { code field message }
  }
}
```

Ví dụ đọc trang và dùng cursor kế tiếp:

```graphql
query AddressPage($cursor: String) {
  addressBook(first: 10, after: $cursor, order: DEFAULT_FIRST, search: "Home") {
    addresses { id label recipient city country isDefault updatedAt }
    defaultAddress { id label updatedAt }
    totalCount
    hasNextPage
    endCursor
  }
}
```

Đọc ID/updatedAt rồi truyền chúng vào setDefaultAddress hoặc save/delete khi cần chống ghi đè. Không dùng ID persona hoặc tham số owner để chọn sổ.

```graphql
mutation ChooseDefault($id: Int!, $seen: DateTime!) {
  setDefaultAddress(id: $id, expectedUpdatedAt: $seen) {
    ok
    errors { code field message }
  }
}
```

Cấu hình và ví dụ phân trang không tự cấp quyền truy cập. Khi dùng HTTP, gửi cookie session và CSRF theo [API_GUIDE](../API_GUIDE.md); không đưa password/token Saleor vào các tham số sổ địa chỉ.


## Đưa địa chỉ vào checkout

[CHECKOUT_PREPARATION](CHECKOUT_PREPARATION.md) nhận addressId của chính chủ session và firstName/lastName tường minh, không đoán cách tách recipient. Mapping sang country/region/postal/phone vẫn chịu native Saleor validation; local entry hợp lệ về syntax chưa bảo đảm native country rules. SaveAddress=false không thêm bản sao vào native account address book. Địa chỉ checkout là snapshot phía Saleor; sửa/xóa local entry không tự sửa hoặc xóa dữ liệu đã gửi.

[🧭 Điều hướng](../../NAVIGATION.md)

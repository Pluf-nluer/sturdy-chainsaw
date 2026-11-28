[🧭 Điều hướng](../../NAVIGATION.md)

# Store logo management

Ảnh đại diện gian hàng là một phần hồ sơ Store. Chủ shop có role SELLER hoặc ADMIN có permission `catalog.manage_all_products` được tải lên/thay/xóa ảnh **của shop mình**. Không nhận storeId/ownerId để đổi shop đích. API admin quản lý sản phẩm không tự cấp quyền thay ảnh của shop người khác. Đây không phải ảnh sản phẩm, chứng cứ định danh hoặc kho attachment.

## Khởi tạo và cấu hình

Sau khi cập nhật source, giữ `.env`, `.env.local` và dữ liệu, chạy:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

init bổ sung khóa còn thiếu và giữ giá trị đã cài; up build/migrate/recreate. Không cần destroy, tạo lại Saleor token hoặc seed lại catalog cho chức năng này. Tạo Store bằng quy trình duyệt seller hoặc saveMyStore trước khi tải ảnh.

Manifest `backend/config/modules/stores.toml` đọc các khóa sau từ `.env`. Tất cả là server policy, không nhận override từ client. Template cung cấp default nhưng key phải tồn tại khi load policy.

| Biến | Kiểu / mức | Default | Giới hạn / ý nghĩa |
|---|---|---|---|
| POLICY_STORES_LOGO_UPLOADS_ENABLED | Boolean / def | true | Chỉ bật/tắt upload; ảnh đã lưu vẫn đọc được theo quyền, owner vẫn xóa được |
| POLICY_STORES_LOGO_INPUT_MAX_BYTES | Int / def | 1048576 | 1..5242880 byte ảnh nguồn sau base64 decode |
| POLICY_STORES_LOGO_MAX_PIXELS | Int / def | 16000000 | 1..16000000 pixel nguồn, width × height trước resize |
| POLICY_STORES_LOGO_MAX_SIDE | Int / def | 512 | 16..1024 pixel cạnh lớn nhất của ảnh sau chuẩn hóa |
| POLICY_STORES_LOGO_MAX_BYTES | Int / def | 262144 | 1..1048576 byte JPEG đầu ra; vượt giới hạn thì từ chối, không tự hạ quality nhiều lần |
| POLICY_STORES_LOGO_ALT_MAX_LENGTH | Int / def | 180 | 1..180 Unicode code point cho alt |

`publicConfig.storeLogos` cung cấp uploadsEnabled, inputMaxBytes, maxPixels, maxSide, maxBytes, altMaxLength. Những giá trị này hướng dẫn client; server luôn kiểm tra lại. `DATA_UPLOAD_MAX_MEMORY_SIZE` phải đủ `4 × ceil(inputMaxBytes / 3) + 4096` byte cho base64/JSON overhead; cấu hình không phù hợp làm startup dừng. Mặc định input 1 MiB phù hợp HTTP body limit 2 MiB trong template. Body GraphQL lớn do chứa thêm operation/field/alias vẫn có thể vượt giới hạn HTTP; tách upload thành request riêng. Giới hạn proxy/body trước GraphQL có thể trả HTTP error thay vì issue envelope.

Preset cố định: chỉ single-frame JPEG hoặc PNG; xuất JPEG RGB quality=85 với optimize, giữ tỷ lệ khung, không crop hoặc upscale; pixel alpha ghép lên nền trắng. Áp dụng EXIF orientation rồi bỏ EXIF, ICC profile, PNG text và metadata nguồn khỏi ảnh lưu. GIF, WebP, SVG, APNG/multi-frame, ảnh hỏng/truncated, quá pixel/byte budget đều bị từ chối. Không nhận URL, data URL, tên file, đường dẫn filesystem hoặc fetch ảnh từ server bên ngoài.

## Dữ liệu và API

| Store field | Kiểu / mức | Default / null / quyền |
|---|---|---|
| logoUrl | String / server | null khi chưa có/đã xóa; URL tương đối của revision hiện tại |
| logoRevision | Int / server | 0 khi chưa từng upload; tăng mỗi thay đổi ảnh/alt hoặc xóa ảnh đang có |
| logoAlt | String / server | Chuỗi rỗng; alt đã chuẩn hóa, không null; chỉ thay bằng upload mutation |

Revision này chỉ quản lý ảnh; không phải revision của tên, mô tả, pause flag hoặc sản phẩm. StoreInput không nhận các field logo, digest hoặc bytes. Metadata public không có original filename, ảnh nguồn, owner contact, raw bytes hay digest. Client resolve logoUrl theo **origin API fuzzy-pancake**, không theo origin Saleor; đường dẫn không phụ thuộc port host cố định và dùng được qua ngrok khi API origin đã được cấu hình đúng. URL không phải capability bypass quyền; HTTP endpoint luôn kiểm tra lại.

### uploadMyStoreLogo

| Input | Kiểu / mức | Default / validation |
|---|---|---|
| expectedRevision | Int / req | Không null; ≥0 và bằng logoRevision hiện tại; lần đầu là 0 |
| imageBase64 | String / req | Không null/rỗng; base64 strict của JPEG/PNG, không prefix data:image/... |
| alt | String / opt | Bỏ qua dùng chuỗi rỗng, **không giữ alt cũ**; null bị từ chối; cả thô và sau NFC/trim phải trong altMaxLength; không control character |

Owner cần session active và Store đã có. Shop paused vẫn được chuẩn bị ảnh; shop suspended không được upload/thay alt. Decode/resize chạy sau kiểm tra quyền/revision sơ bộ, trước transaction; trước khi ghi server khóa User rồi Store, đọc lại role, trạng thái và revision. Nếu có thay đổi trong lúc xử lý ảnh thì trả lỗi, không ghi đè state mới.

Server so digest JPEG sau chuẩn hóa và alt. Cùng JPEG/alt với revision hiện tại trả ok=true, changed=false, không tăng revision; khác ảnh hoặc alt thì thay blob và tăng revision trong cùng transaction. Nếu request trước đã commit nhưng response bị mất, retry với revision cũ trả CONFLICT; đọc lại myStore trước khi quyết định gửi tiếp. Không tự tăng expectedRevision để ghi đè thay đổi chưa xem.

### deleteMyStoreLogo

Chỉ nhận expectedRevision Int req ≥0, không null và phải khớp hiện tại. Owner có role hợp lệ vẫn được xóa khi shop suspended hoặc upload flag tắt. Xóa ảnh đang có sẽ xóa blob, làm logoUrl=null, logoAlt rỗng và tăng revision. Khi đã không có ảnh, revision khớp trả changed=false. Không reset revision về 0; upload mới sau xóa tiếp tục revision tăng.

Hai mutation trả `ok`, `changed`, `store` nullable và `errors` không null. Thành công nghĩa bytes/metadata đã được commit hoặc xác nhận no-op; không có upload ngầm tới Saleor. Lỗi không làm mất ảnh đang dùng. Ảnh thiếu/hỏng không được thay bằng placeholder. Admin cần chỉnh sửa nội dung vi phạm có thể đình chỉ shop bằng API chuyên trách; không có quyền ngầm sửa ảnh thay owner.

```graphql
query LogoState {
  myStore { id name logoUrl logoRevision logoAlt }
  publicConfig {
    storeLogos { uploadsEnabled inputMaxBytes maxPixels maxSide maxBytes altMaxLength }
  }
}
```

```graphql
mutation SetLogo($image: String!, $revision: Int!, $alt: String) {
  uploadMyStoreLogo(imageBase64: $image, expectedRevision: $revision, alt: $alt) {
    ok changed
    store { id logoUrl logoRevision logoAlt }
    errors { code field message }
  }
}
```

Ví dụ variables lấy base64 raw từ file local bằng client, revision từ myStore; gửi alt có chủ đích. Không gửi tên file/path làm imageBase64. Dùng session cookie và CSRF theo [API_GUIDE](../API_GUIDE.md), không dùng app token Saleor trong browser.

```graphql
mutation RemoveLogo($revision: Int!) {
  deleteMyStoreLogo(expectedRevision: $revision) {
    ok changed
    store { logoUrl logoAlt logoRevision }
    errors { code field }
  }
}
```

## Đọc ảnh và trạng thái công khai

HTTP endpoint `GET|HEAD /api/stores/<storeId>/logo/<logoRevision>/` trả JPEG revision hiện tại. Anonymous chỉ đọc khi Store active, không suspended và owner active. Owner đang active hoặc platform admin active có role ADMIN + catalog.manage_all_products được đọc ảnh của shop ẩn để kiểm tra. Staff flag, role ADMIN riêng lẻ hoặc quyền review reports không thay thế permission này.

| Trường hợp | HTTP |
|---|---|
| Revision hiện tại, bytes có và được phép đọc | 200; Content-Type image/jpeg |
| URL revision cũ, ảnh đã xóa, shop/owner không public và caller không có quyền, hoặc ID quá giới hạn | 404 không trả bytes |
| Method không phải GET/HEAD | 405 với Allow: GET, HEAD; CSRF middleware có thể từ chối unsafe request trước view |

HEAD không có body và trả Content-Length như GET. Response dùng `Cache-Control: private, no-store`, nosniff, CSP hạn chế và tên file inline do server sinh. ETag gồm digest và revision; If-None-Match không được dùng để bỏ qua kiểm tra truy cập hoặc trả 304. Đọc metadata/visibility/content trong cùng SQL snapshot để tránh lấy bytes mới dưới URL revision cũ khi ảnh đang được thay.

Không publish thư mục MEDIA_ROOT hoặc URL file tĩnh cho logo. Việc ẩn shop chỉ chặn request mới theo trạng thái được đọc ở thời điểm request; không thể thu hồi bản sao người khác đã tải trước đó. Proxy/CDN cần giữ no-store và không tự cache URL ảnh bỏ qua quyền/session. Cờ tắt upload không tự gỡ ảnh cũ; dùng delete hoặc suspension/pause có chủ đích.

## Lưu trữ và vận hành

StoreLogo là bảng one-to-one riêng giữ **một JPEG nhỏ đã chuẩn hóa**. Store chỉ giữ digest/alt/revision nên list/search không đọc blob. Bytes và metadata cùng database transaction, tránh trạng thái file đã upload nhưng DB rollback hoặc cần dọn file mồ côi. Thay ảnh/xóa ảnh không giữ bản gốc hoặc lịch sử ảnh trong app. Đây là lựa chọn cho branding có giới hạn mặc định 256 KiB/shop, không mở rộng thành kho ảnh sản phẩm; khi quy mô yêu cầu object storage cần thiết kế migration và commit/cleanup riêng.

Logo nằm trong database cxtra: backup/restore database bao gồm ảnh, không phụ thuộc cxtra-media/saleor-media volume. Dữ liệu mẫu không tự tạo logo hoặc ghi đè ảnh owner đã chọn. Xóa Store qua ORM xóa blob theo CASCADE nếu các ràng buộc domain khác cho phép xóa Store; module không thêm API xóa shop. Không có task dọn media hoặc hứa xóa vật lý khỏi WAL/backup; operator quản lý vòng đời backup như các dữ liệu database khác. API logo không tự gọi collector activity hoặc thu thập event xem/tải ảnh.

| Code | Ý nghĩa / xử lý |
|---|---|
| AUTH_REQUIRED | Cần session active |
| AUTH_FORBIDDEN | Sai role/permission hoặc upload vào shop suspended |
| NOT_FOUND | Owner chưa có Store |
| FEATURE_DISABLED | Server tắt upload mới; đọc/xóa vẫn theo quyền |
| VALIDATION_INVALID | Sửa expectedRevision, base64, bytes/format/pixel budget hoặc alt; field chỉ vị trí input |
| CONFLICT | Đọc lại logoRevision trước retry; không tự ghi đè |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Input ngoài schema, sai kiểu/null hoặc thiếu bắt buộc |
| INTERNAL_ERROR | DB/logic ngoài dự kiến; tra request ID, ảnh cũ giữ nguyên khi transaction rollback |

Xem [STORES](STORES.md) cho tên/mô tả/chính sách gian hàng và giới hạn pause/suspension với Saleor.

[🧭 Điều hướng](../../NAVIGATION.md)

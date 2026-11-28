[Navigation](../../NAVIGATION.md)

# Tìm kiếm sản phẩm và gian hàng

## Các đường sử dụng

`/shop` tìm sản phẩm; `/stores` tìm gian hàng. Guest dùng được các trang công khai, Customer/Seller/Admin dùng cùng đường đọc mà không cần chọn vai trò. Chi tiết sản phẩm có liên kết gian hàng, và [giỏ hàng theo tài khoản](SHOPPING_BAG.md) giữ thao tác mua của đúng session. Các trang dùng frontend-fuzcake-v1, không nhập layout hoặc dataset builtin.

Người dùng nhập từ khóa rồi nhấn Search. Advanced filters mở bảng tùy chọn riêng có nút Apply filters; thay input trong bảng chưa thay kết quả. Reset fields chỉ xóa bản đang nhập, Apply filters mới áp dụng. Đóng bảng bỏ phần chưa áp khi mở lại. Escape đóng và trả focus; áp dụng hoặc chọn cách sắp xếp cũng trả focus về nút mở. Bảng tự giới hạn theo phần màn hình còn trống và có cuộn riêng, gồm cả khi lỗi hoặc danh sách lựa chọn làm nội dung dài thêm.

## Tìm và lọc sản phẩm

| Lựa chọn | Cách sử dụng và nguồn dữ liệu |
|---|---|
| Từ khóa | Tìm bằng Saleor theo channel server; không đọc input history của browser |
| Danh mục | Chọn category trong sidebar hoặc link ở chi tiết; Saleor gồm cả category con |
| Minimum/Maximum starting price | Khoảng giá bao gồm hai đầu; dựa trên giá thấp nhất của các lựa chọn sau discount trong catalog |
| Availability | Any stock status, In stock hoặc Out of stock theo bộ lọc kho Saleor; không công bố số kho |
| Sắp xếp | Name A–Z/Z–A, Starting price low–high/high–low, Recently published |

Starting price dùng giá listing mà Saleor lưu theo channel. Cách tính thuế có thể làm giá hiển thị hoặc số phải trả khác; không gọi khoảng lọc này là báo giá checkout hoặc giá của mọi biến thể. Phí vận chuyển không nằm trong khoảng lọc sản phẩm. Thêm giỏ kiểm lại biến thể đã chọn và không giữ hàng.

Giới hạn amount lấy từ publicConfig.catalogBrowsing: priceDigits là tổng chữ số, priceDecimals là số chữ số thập phân tối đa. Mặc định 18 và 6 cho tối đa 12 chữ số phần nguyên và sáu phần thập phân. Nhập dấu chấm cho thập phân, không dấu phân cách hàng nghìn hoặc dạng mũ. Số 0 là giá trị lọc hợp lệ. Hai đầu giữ chuỗi Decimal từ input tới native query; kiểm thứ tự bằng số nguyên có scale, không qua binary float. Negative, không hữu hạn, vượt precision hoặc maximum nhỏ hơn minimum bị từ chối trước khi gọi Saleor.

Đơn vị tiền lấy từ giá sản phẩm công khai của chính channel. API dùng một mẫu có giới hạn theo page size, không dùng thông tin channel yêu cầu quyền staff hoặc token đặc quyền. Nếu mẫu không có giá, currency=null và input giá tạm không khả dụng; các bộ lọc khác vẫn dùng được. Lỗi lấy lựa chọn có nút Retry filter options riêng. Không mặc định VND hoặc một tỷ giá khi chưa đọc được tiền tệ. Một mẫu toàn sản phẩm chưa có giá có thể không cung cấp currency dù ở phần khác của catalog có giá; ứng dụng thể hiện trạng thái này thay vì đoán.

Availability dùng quy tắc kho của Saleor trong channel, có xét allocation/reservation theo implementation được pin. Nó không là cam kết mua thành công hoặc giữ chỗ. Low stock vẫn là nhãn sản phẩm theo threshold riêng; không tạo bộ lọc Low stock giả bằng cách chỉ lọc số dòng ở trang đang mở. Mục Recently published dùng ngày công bố, không đổi tên thành Popular/Recommended/Most viewed.

## Tìm và lọc gian hàng

| Lựa chọn | Cách sử dụng và nguồn dữ liệu |
|---|---|
| Từ khóa | Tên hoặc mô tả công khai của gian hàng |
| Seller display name | Chuỗi nằm trong display name công khai; không tra email, username hoặc ID tài khoản |
| Store location | Quốc gia/khu vực khai trong profile; chỉ liệt kê giá trị hợp lệ của các store đang public |
| Sắp xếp | Directory order, Store name A–Z/Z–A hoặc Newest stores theo thời điểm tạo |

Store location không xác nhận phạm vi giao hàng. Các store không khai quốc gia vẫn nằm trong Any location; không tự gán quốc gia cho chúng. Country code được đối chiếu bộ CountryCode dùng chung với checkout, tên hiển thị bằng tiếng Anh. Danh sách lựa chọn không lộ vị trí chỉ tồn tại trong store đã đóng/bị khóa hoặc owner ngừng hoạt động.

Tổng kết quả là count toàn bộ store khớp điều kiện, không phải số thẻ ở trang hiện tại. Mỗi trang dùng thứ tự chính cùng ID phân định khi trùng tên/thời gian. Cursor được ký và gắn với điều kiện từ khóa, người bán, location, sort; không dùng lại được khi đổi điều kiện. Cursor chứa giá trị sort công khai và hash điều kiện, không có contact hoặc quyền chọn chủ thể. Đây là phân trang trực tiếp, không phải ảnh chụp database: sửa tên hoặc trạng thái giữa các lượt đọc vẫn có thể làm store chuyển vị trí.

## Giữ điều kiện và xử lý lỗi

Điều kiện đã áp được hiển thị thành nút để bỏ từng mục; Clear all trở về các lựa chọn mặc định. Đổi từ khóa, category, sort hoặc bất kỳ bộ lọc nào trở về trang đầu và bỏ chuỗi cursor cũ. Loading không mang hàng của trang trước dưới nhãn mới. Tổng chưa biết không hiển thị thành 0.

URL giữ q/category/order/min/max/stock cho sản phẩm và q/order/seller/country cho store. Mở chi tiết rồi Back to the collection giữ các điều kiện; chuỗi cursor được bắt đầu lại khi tải trang. URL không hợp lệ hiện lỗi và cho sửa/xóa điều kiện, không bỏ giá sai rồi âm thầm mở rộng tập kết quả. Nếu trang sau lỗi hoặc cursor không còn dùng được, Start from first page giữ bộ lọc và bắt đầu lại; Try again/Refresh vẫn chỉ đọc.

Lịch sử thiết bị vẫn mặc định off và tách products/stores theo [PUBLIC_COLLECTION](PUBLIC_COLLECTION.md). Bộ lọc được giữ trong URL để chia sẻ/quay lại, có thể xuất hiện trong lịch sử điều hướng của browser; ứng dụng không đọc lịch sử browser làm danh sách tìm lại. Không ghi activity, đồng bộ history account hoặc gán consent từ thao tác đọc/tìm. Module tìm kiếm không tạo cart/order/payment.

## Hợp đồng và cấu hình

API sản phẩm ở [CATALOG](../modules/CATALOG.md), API directory ở [STORES](../modules/STORES.md). Cấu hình CATALOG_SEARCH_PRICE_DIGITS/DECIMALS là tùy chọn trong .env; thiếu dùng 18/6. .env.fuzcake.template có các giá trị tương ứng; fuzcake setup được xác nhận sao chép nếu profile cung cấp, giữ runtime khi profile bỏ qua. Không chạy setup chỉ để xem tìm kiếm; frontend đọc quy tắc đang được backend công bố.

Backend mới giữ tham số products hiện hành và mở rộng lựa chọn. Directory giữ afterId cho thứ tự DIRECTORY, thêm after dạng cursor để sắp khác. Client mới cần backend có field/enum tương ứng; cập nhật cùng source bundle, không chỉ chép build mới lên backend cũ. Không cần migration database cho nhóm tìm kiếm này.

[Navigation](../../NAVIGATION.md)

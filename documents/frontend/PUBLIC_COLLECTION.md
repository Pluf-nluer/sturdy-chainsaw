[Navigation](../../NAVIGATION.md)

# Bộ sưu tập sản phẩm và gian hàng công khai

## Đường vào và phạm vi

Frontend mới có `/shop`, `/products/<id>`, `/stores` và `/stores/<slug>`. Footer của các module mới có Browse products. Các trang dùng API Django hiện hành và catalog Saleor công khai theo channel server; không dùng dữ liệu builtin cũ hoặc bản JSON giả thay khi mạng lỗi. Xem [CATALOG](../modules/CATALOG.md) và [STORES](../modules/STORES.md).

Đây là module đọc và khám phá có thể chạy độc lập; chi tiết sản phẩm nối tới [giỏ hàng theo tài khoản](SHOPPING_BAG.md). Chưa phải toàn bộ luồng mua hàng, không có nút đặt hàng giả hoặc tự tạo giao dịch; launcher vẫn chưa chuyển và package giữ marketplaceReady=false. [Hướng chạy](../../frontend-fuzcake-v1/BRAND_LIBRARY.md) mô tả lệnh npm. Không thay một ứng dụng marketplace bằng các module này rồi coi mọi luồng mua bán đã có.

## Duyệt và tìm sản phẩm

Trang Products có sidebar ẩn/hiện, danh mục gốc phân trang, từ khóa, khoảng starting price/stock và menu Sort results theo tên/giá/ngày công bố. Store directory có bộ lọc display name/location và sort riêng. [CUSTOMER_SEARCH](CUSTOMER_SEARCH.md) mô tả đầy đủ cách kết hợp/áp/xóa điều kiện. Chỉ gửi lựa chọn backend hỗ trợ, không gọi danh sách theo tên là Most viewed hoặc Best sellers. Root category gồm sản phẩm thuộc nhóm con theo Saleor; link category trong chi tiết cho mở một nhóm cụ thể.

`publicConfig.catalogBrowsing` công bố defaultPageSize, maxPageSize và searchMaxLength. Client dùng giới hạn server, không ghi cứng first=24 khi server cho tối đa thấp hơn. Số kết quả lấy từ totalCount toàn tập nếu có; null không thành 0. Trang trước/sau dùng cursor đã nhận, không tạo cursor hoặc cho nhảy tới trang chưa được đọc. Thay từ khóa/category/sort thì trở về trang đầu.

Cursor/filter mới không được hiển thị hàng của trang cũ cùng nhãn trang mới, kể cả khoảng giữa render và effect. Kết quả đến muộn từ scope trước bị bỏ qua. Loading/lỗi/empty có trạng thái riêng; Try again/Refresh chỉ đọc, không đổi policy hoặc gửi mutation. Query/filter hiện hành được giữ trong URL để có thể quay lại từ chi tiết; URL có thể xuất hiện trong lịch sử trình duyệt, nhưng ứng dụng không đọc lịch sử đó để làm danh sách tìm lại. Quay lại giữ query/filter; chuỗi cursor cục bộ được bắt đầu lại, không hứa giữ số trang cũ qua một lần tải trang mới.

## Lịch sử tìm kiếm trên thiết bị

Sản phẩm và gian hàng có hai danh sách riêng. Mặc định không lưu. Người dùng mở Search history và bật Save future searches nếu muốn; phần giải thích nêu rõ đây là dữ liệu trong browser hiện tại, không đồng bộ theo tài khoản và không phải analytics.

Mỗi loại giữ tối đa 1.000 truy vấn gần nhất, gộp lần tìm trùng và đưa lên đầu. Có tìm lại, xóa từng mục và Clear device history. Tắt lưu dừng ghi mới nhưng không tự xóa mục cũ; người dùng có nút xóa riêng. Truy vấn được giữ khi người dùng gửi tìm, không phải bằng chứng đã mua hoặc tương tác sản phẩm. Chuỗi được lưu tối đa 1.000 ký tự, trong giới hạn nhập mà server cho phép.

Dữ liệu nằm ở hai key localStorage có namespace/version; schema/size/date được kiểm. Storage lỗi hoặc dữ liệu hỏng không được báo là đang lưu thành công. Chỉ thao tác người dùng mới ghi preference/history; đọc trang không bật lưu. Thay đổi ở tab khác cập nhật cùng danh sách thiết bị. Không tự nhập Guest history vào một account vừa đăng nhập, không gọi activity collector hoặc bật consent. Đồng bộ theo account là chức năng riêng chưa được module này cung cấp.

## Chi tiết sản phẩm và ảnh

Trang sản phẩm hiển thị tên, category nếu có, giá hoặc khoảng giá, mô tả plain text, các lựa chọn sản phẩm và binding gian hàng/người bán. Tiền giữ chuỗi Decimal từ API tới bộ định dạng Intl; không dùng binary Number để tính hoặc làm tròn giá lớn. Giá null được nói là chưa khả dụng, không thành miễn phí. Không dùng giá sản phẩm để thay thế một quote/giá variant khi mua hàng.

Chỉ có ba nhãn In stock, Low stock, Out of stock. Stock chưa rõ có lời giải thích chưa xác nhận, không bị đổi thành Out of stock. Client không query hoặc giữ số lượng tồn chính xác, username hoặc contact của Seller. Khối chọn biến thể/Add to bag lấy context giỏ theo session và gửi số lượng tuyệt đối cùng scope/timestamp, không suy giá mua từ khoảng giá sản phẩm. Guest chỉ nhận lời mời đăng nhập; nút Bag trên header/nút nổi mở đường quản lý riêng.

Gallery dùng ảnh media gốc đã được API công bố, chỉ dùng thumbnail thay thế nếu không có gallery; không lặp thumbnail và bản gốc thành hai ảnh khác nhau. Có lựa chọn ảnh, mở lớn, bàn phím trái/phải, Escape, giữ focus trong dialog và trả focus sau animation đóng. Ảnh lỗi có fallback rõ ràng, không dựng artwork thay thế rồi gọi là ảnh nguồn. Description không được thực thi như HTML; nội dung rich-text được đọc thành text.

URL ảnh từ API phải có scheme an toàn, không chứa credential. Local Saleor media/thumbnail được đưa qua proxy origin cố định; browser cookie/Authorization không được gửi tới media upstream. Không nhận URL upstream tùy ý từ query của người dùng. Ảnh bên ngoài chỉ dùng HTTPS và không gửi referrer. [Fuzcake importer](../modules/FUZCAKE_CATALOG_IMPORT.md) mới là đường lưu file nguồn; frontend không mã hóa ảnh vào database.

## Gian hàng

Store directory dùng `storeDirectory` với lookahead để biết thật còn trang tiếp, kể cả max page size bằng 1. Chỉ có store đang mở, không bị đình chỉ, owner còn hoạt động. Search theo tên/mô tả, lọc thêm display name/location; sort ID, tên hoặc ngày tạo với cursor gắn điều kiện. Count theo toàn tập lọc; không giả thứ hạng uy tín. Trường sellerDisplayName không trả email hoặc username.

Trang Store đọc description, logo nếu có, display name, chính sách shipping/returns và các sản phẩm do gian hàng sở hữu mà Saleor xác nhận công khai. Local binding không đủ để hiện sản phẩm đã ẩn ở upstream. Một trang có thể ít sản phẩm hoặc rỗng nhưng vẫn còn cursor tiếp nếu các binding trong đợt đó không còn public; thông báo và nút Next results giữ đúng trạng thái này.

Không lấy số sản phẩm trong một trang làm tổng sản phẩm, tổng đơn hoặc đánh giá. Chưa có phép đếm/nguồn chỉ số thì không đưa số liệu thành tích vào thẻ. Ảnh bìa/social, Follow/Message, chỉ số/ranking và công cụ quản lý shop không được suy là đã có từ trang công khai này.

## Proxy và phục vụ build

`FUZCAKE_API_TARGET` là origin backend cho `/graphql/`, `/auth/`, `/api/`. `FUZCAKE_SALEOR_TARGET` là origin Saleor cho `/saleor-thumbnail/`, mặc định http://127.0.0.1:18472. `FUZCAKE_MEDIA_TARGET` tùy chọn là static gateway phục vụ `/saleor-media/`; để trống dùng Saleor và rewrite sang `/media/`. Các origin không được có credential, path, query hoặc fragment. Đây là cấu hình dev server, không phải URL lấy từ người dùng.

Khi phục vụ production build, web server cần cùng các route proxy và fallback index.html cho đường trang. Không đưa `.env.fuzcake` vào bundle hoặc mount uploads như source. Không suy Vite proxy đã tự cấu hình reverse proxy production. Các icon Lucide chính thức/font có nguồn được giữ như các module trước; không thêm font/CDN ngoài.

[Navigation](../../NAVIGATION.md)

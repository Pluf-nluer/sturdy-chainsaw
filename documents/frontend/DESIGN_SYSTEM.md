[Điều hướng tài liệu](../../NAVIGATION.md)

# Frontend design system

## Biểu tượng

Component [MaterialIcon](../../frontend-builtin-v1/src/MaterialIcon.jsx) dùng Google Material Symbols Rounded.
Bản frontend đánh số dùng Google Material Symbols và các component chính thức của lucide-react. Không tự vẽ lại icon hoặc dùng ký tự thay icon. Icon đi cùng chữ là trang trí và có
`aria-hidden`; nút chỉ có icon phải có accessible label. Icon bên trong component Ant Design vẫn có thể là
thành phần upstream. Chỉ dùng glyph có trong manifest; nếu Material thiếu glyph thì dùng icon Lucide tương ứng. License ISC được giữ tại LICENSES/LUCIDE_ISC.txt.

Font subset được tải từ Google Fonts CSS API và đóng gói cục bộ; không có request tới Google để tải icon
khi người dùng mở trang. URL API, URL font, danh sách glyph và SHA-256 ở
[manifest](../../frontend-builtin-v1/src/assets/material-symbols.json). Khi thêm tên icon, tải lại subset có đầy đủ
icon cũ và mới, kiểm hash và giữ Apache-2.0 ở [LICENSES](../../LICENSES/MATERIAL_SYMBOLS_APACHE_2_0.txt).
Nguồn chính thức: [Material Symbols](https://developers.google.com/fonts/docs/material_symbols).

Trái tim dùng subset Google Material Filled riêng, đóng gói tại `src/assets/material-favorite-filled.woff2`;
manifest cạnh font ghi URL API/hash và cùng Apache-2.0. Trạng thái chọn đọc từ `isFavorite(productId)`,
`aria-pressed` phản ánh state server; nhấn chọn/bỏ có animation heart-pop, lỗi API giữ trạng thái trước đó.
Các CTA dùng icon theo ý nghĩa (search, shopping_bag, storefront, gavel, home…), không còn glyph mũi tên.

Chuông trung tâm thông báo dùng glyph `notifications` trong cùng subset cục bộ. Card phân biệt unread bằng
nền và indicator; không chỉ dùng màu mà còn có trạng thái/nhãn đọc. Filter có accessible label.

## Chuyển động

Token CSS 160/220/280 ms dùng chung cho hover, focus, active, card, trang, feedback và empty state.
Modal/dropdown/select dùng animation đóng và mở của Ant Design cùng token duration; tab có chuyển động panel.
Không tự unmount modal trước khi animation đóng kết thúc. `prefers-reduced-motion: reduce` tắt chuyển động
không thiết yếu; giữ keyboard focus, không dùng animation vô hạn cho phần trang trí.

## Thành phần trình duyệt

Lịch nhập ngày/giờ dùng DatePicker của Ant Design thay cho popup datetime mặc định của browser.
Scrollbar có màu nền/tay kéo theo palette fuzzy-pancake qua `scrollbar-color` và WebKit fallback. Chế độ forced-colors
trả quyền điều khiển màu về hệ điều hành. Selection và focus ring dùng palette nền tảng.
Biểu mẫu thông thường yêu cầu `autocomplete=off`; tìm kiếm không lưu lịch sử ở ứng dụng. Password dùng
`new-password` để hạn chế gợi ý tự điền cả tại form đăng nhập. Trình duyệt/password manager có thể bỏ qua autocomplete;
ứng dụng không thể xóa lịch sử toàn trình duyệt hoặc bảo đảm chặn mọi đề xuất tự điền.

## Bố cục

Grid dịch vụ 3/2/1 cột theo desktop/tablet/mobile. Thanh nav sticky ở top khi cuộn, mọi danh mục có indicator và aria-current theo route;
menu có cuộn ngang; bảng nghiệp vụ có vùng cuộn riêng.
Tất cả chuỗi giao diện và nội dung code dùng tiếng Anh; Markdown có thể dùng tiếng Việt.

[Điều hướng tài liệu](../../NAVIGATION.md)

## Icon và điều hướng cập nhật

Material Symbols local dùng cùng style; pagination dùng chevron_left/right, order receipt_long, grading workspace_premium, storage inventory_2, product visibility, seller storefront và checkout fact_check/payments. Icon trang trí aria-hidden; action có accessible label. Sign out dùng danger đỏ. Floating bag fixed góc phải dưới và có count; pagination được render ở cả hai đầu lưới.

[Navigation](../../NAVIGATION.md)

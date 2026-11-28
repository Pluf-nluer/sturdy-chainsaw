[Navigation](../../NAVIGATION.md)

# Media sản phẩm và đóng gian hàng

## Phạm vi và nguồn dữ liệu

Saleor quản lý catalog và gallery ảnh native. Backend fuzzy-pancake quản lý ProductAsset, ProductAssetReference và các lệnh gắn hoặc gỡ tệp của ứng dụng. ProductAsset chỉ chứa metadata. Bytes nằm trên filesystem của volume media. Mỗi tham chiếu gắn với một ManagedProduct có quyền sở hữu hiện hành. Thumbnail và media của catalog bổ sung các URL ứng dụng sau phần gallery native.

Upload mới nhận ảnh JPEG, PNG, WebP một khung hình và video MP4 H.264/AAC hoặc WebM VP8/VP9 với Opus/Vorbis. Dung lượng đầu vào và sau xử lý tuân theo MEDIA_MAX_FILE_SIZE_MB, mặc định 50 MB. Ảnh/video giới hạn 16 triệu pixel mỗi khung. FFmpeg chạy với protocol file/pipe, thời gian xử lý tối đa 20 giây và output metadata giới hạn. Không dùng thời hạn media tin nhắn cho sản phẩm. File còn tham chiếu tồn tại đến khi gỡ tham chiếu, xóa sản phẩm hoặc đóng gian hàng vĩnh viễn.

## API và quyền

| Đường dẫn | Input và kết quả |
|---|---|
| POST /api/products/uploads/ | Multipart gồm file, productId UUID, expectedRevision số nguyên, clientReference UUID và alt chuỗi tối đa 255 ký tự. Trả asset và changed. |
| POST /api/products/media/actions/ | JSON có productId, expectedRevision, clientReference, action ATTACH hoặc REMOVE, assetId UUID và alt. ATTACH dùng lại tệp có sẵn, REMOVE gỡ đúng tham chiếu của sản phẩm. |
| GET hoặc HEAD /api/products/media/UUID/?product=NATIVE_ID | Stream theo quyền hiện hành. Hỗ trợ một byte range, trả 206 hoặc 416. |
| GET /api/stores/ID/closure/ | Owner hoặc Admin có quyền stores.close_store đọc trạng thái CLOSING/CLOSED của gian hàng. |
| POST /api/stores/ID/closure/ | JSON expectedRevision, clientReference, reason từ 10 đến 1.000 ký tự và confirmed true. Ghi intent đóng vĩnh viễn, trả closure. |

Upload/actions cần phiên hoạt động và CSRF. Seller thao tác sản phẩm của mình, Admin cần catalog.manage_all_products. Gắn lại tệp cần chính chủ upload hoặc quyền quản lý sản phẩm toàn nền tảng. Số tham chiếu local mỗi gallery chịu products.max_images. Quyền đọc draft dành cho chủ gian hàng hoặc Admin có quyền. Người khác chỉ đọc qua sản phẩm READY, đã công bố, shop hoạt động, không bị đình chỉ và có bằng chứng đọc catalog anonymous từ Saleor. URL công khai gắn product là ID Saleor công khai của đúng tham chiếu, giới hạn một lần đọc proof native cho mỗi request. UUID không cấp quyền tải.

Khi seller_publication là APPROVAL_REQUIRED, Seller cần đưa sản phẩm về draft và sync trước khi sửa media local. Mutation trả CONFLICT nếu sản phẩm vẫn có desiredPublished true. Seller tự công bố vẫn chịu policy hiện hành của sản phẩm. Khi duyệt và sync lại, media đi cùng quyền hiển thị của sản phẩm.

Cùng clientReference và cùng nội dung trả kết quả đã ghi. Đổi nội dung hoặc revision với tham chiếu đã dùng trả CONFLICT. Gửi lại không gắn lại tham chiếu đã gỡ. Tham chiếu lệnh và metadata tệp đã dọn vẫn được giữ để đối chiếu.

## Vòng đời tệp và khôi phục

Upload được chặn dung lượng ngay khi stream. File xử lý trong staging có lease. Tên storage do server sinh ở uploads/products hoặc fuzcake/uploads/products. Publication khóa filesystem xuyên commit database, fsync file và directory. Insert lỗi gỡ file mới. Sau crash, file không có metadata đủ 24 giờ được dọn trong namespace của module. Staging cũ chỉ được dọn sau khi lấy được lease không chặn.

Khi gỡ một tham chiếu, file vẫn tồn tại nếu còn sản phẩm khác dùng. Worker kiểm lại tham chiếu dưới khóa asset và publication trước unlink. Chỉ ghi purgedAt khi unlink thành công hoặc file đã vắng mặt. Lỗi filesystem giữ metadata để chạy lại. Tạm nghỉ và đình chỉ không gỡ tham chiếu.

Task maintain_product_media chạy mỗi 300 giây. Lệnh python manage.py maintain_product_media thực hiện cùng tiến trình. Mỗi lượt chọn tối đa 50 asset và 50 sản phẩm cần xử lý đóng. Khâu tìm orphan duyệt namespace của module.

## Gallery Saleor hiện có

Compose nạp fuzzy_saleor.settings trên upstream Saleor 3.23.44 qua module mở rộng trong integrations/saleor. Settings giữ cấu hình upstream và bọc default storage bằng ReferencedStorage. Khi worker yêu cầu xóa một file, wrapper kiểm các FileField trên database primary. Còn tham chiếu thì giữ file. Lỗi database làm tác vụ lỗi để có thể chạy lại. Khi tham chiếu cuối bị xóa, signal Saleor tạo yêu cầu dọn mới.

Cài đặt API, worker và management job cùng module trước khi nhận lệnh xóa. Với triển khai ngoài Compose, mount hoặc cài package fuzzy_saleor từ source và đặt DJANGO_SETTINGS_MODULE=fuzzy_saleor.settings cho toàn bộ process Saleor. Không ghi trực tiếp bảng Saleor từ backend ứng dụng. File image hiện có giữ nguyên storage key và đường dẫn. Storage cloud tiếp tục theo backend gốc đã cấu hình. Triển khai có custom settings cần kế thừa cấu hình đó và bọc default storage tương ứng, rồi nghiệm thu lại.

## Đóng gian hàng vĩnh viễn

Owner xác nhận đóng gian hàng của mình. Admin đóng gian hàng khác cần stores.close_store. Intent lưu actor, lý do, thời gian và nonce cùng transaction đưa shop về không hoạt động, tăng statusRevision. Intent chặn bật lại shop, sửa hoặc tạo sản phẩm mới. User, ownership, order, credit và lịch sử giao dịch tiếp tục được giữ.

Worker xóa các sản phẩm theo ID native hoặc đối chiếu stable reference của draft có kết quả tạo chưa rõ. Mất phản hồi giữ CLOSING. Lượt sau đối chiếu/xóa cùng ID, NOT_FOUND xác nhận mục tiêu đã vắng mặt. Sau xác nhận xóa sản phẩm, gỡ các tham chiếu local trong cùng transaction tombstone. Sản phẩm còn nghĩa vụ đấu giá credit hoặc đang IMPORTING giữ việc đóng ở trạng thái chờ. Operator hoàn tất hoặc đối chiếu nghiệp vụ đó rồi chạy lại worker. Khi mọi sản phẩm là DELETED, xóa logo riêng của shop và ghi completedAt. GET closure có failureCode của lần xử lý lỗi gần nhất. Worker ưu tiên các closure lâu chưa được thử để việc còn chờ một nghiệp vụ khác không chặn các shop tiếp theo. File còn shop khác tham chiếu tiếp tục tồn tại.

## Nâng cấp, backup và phục hồi

Backup PostgreSQL ứng dụng, PostgreSQL Saleor và cả hai volume media tại cùng mốc writer đã dừng. Giữ cả metadata asset, reference, command và closure. Chạy python manage.py verify_product_media sau khôi phục để đối chiếu kích thước và SHA-256 của mọi asset chưa purge. File activity có lịch backup riêng theo hợp đồng activity. Không chỉ khôi phục một database rồi chạy cleanup với các volume khác mốc.

Nâng cấp theo thứ tự backup, dừng writer/worker, migrate backend, áp module storage cho Saleor API/worker/jobs, khởi động rồi kiểm quyền đọc và gallery. Reverse migration giữ lịch sử media hoặc closure sẽ bị chặn. Khôi phục cần cả database và bytes cùng mốc, kiểm digest và tham chiếu trước khi bật cleanup. Không xóa volume để nâng cấp.

[Navigation](../../NAVIGATION.md)

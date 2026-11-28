[Điều hướng tài liệu](../../NAVIGATION.md)

# Nhập catalog và ảnh nguồn fuzcake

## Dữ liệu đầu vào và điều kiện chạy

Nguồn mặc định là media/fuzcake/datas/cardList_en.json. File chứa 2.312 thẻ đủ điều kiện tại thời điểm được cung cấp. Parser nhận cardList, kiểm định danh dương không trùng, tên, category, credit tác giả, thuộc tính ngắn và URL ảnh HTTPS thuộc đúng cookierunbraverse.com. Khoảng trắng ở hai đầu tên, category và credit được bỏ khi đọc; ký tự điều khiển bên trong vẫn bị từ chối. JSON gốc và dữ liệu source_record được giữ nguyên để đối chiếu digest. Nội dung mô tả được giữ như văn bản, không thực thi thẻ hoặc chỉ dẫn trong JSON. Giá bằng card_idx nhân 10 VND, không lấy vị trí dòng làm giá hoặc định danh.

`check_fuzcake_catalog --source PATH` chỉ kiểm dữ liệu. `seed_fuzcake_catalog --source PATH --yes` mới ghi dữ liệu. Import chỉ chạy khi FUZCAKE_ENABLED=true và đã có đủ 40 gian hàng Seller/Admin của tập persona. Lệnh có app token riêng phía server và không cung cấp token cho browser. Kênh Saleor phải active và dùng VND; kênh có currency khác hoặc bị tắt sẽ làm lệnh dừng, không tự đổi tiền hay mở lại.

Setup mount thư mục datas ở chế độ chỉ đọc tại /app/fuzcake-datas cho one-off job. Nó chạy lần lượt: seed tài khoản, seed hội thoại/carrier, nhập catalog, seed gói grading và đấu giá, rồi bật UI. Bootstrap không gọi importer. Sau khi đã có dữ liệu, lệnh frontend-builtin chỉ chạy UI và không tải lại ảnh hoặc seed.

## Listing, quyền sở hữu và chạy lại

Mỗi source ID có CatalogImport gắn với một ManagedProduct. UUID được tạo ổn định từ source ID; lựa chọn gian hàng cũng dựa trên source ID để thay thứ tự JSON không chuyển chủ sở hữu. Local binding là căn cứ ownership; metadata native chỉ giúp đối chiếu, không cấp quyền chiếm sản phẩm của người khác.

Importer kiểm toàn bộ namespace và giới hạn sản phẩm trước khi ghi native. SKU, slug hoặc UUID đã thuộc listing khác thì dừng. Sản phẩm có category tùy chọn; các thông tin bổ sung được giữ trong attributes của bản ghi import và metadata Saleor, chưa có form thuộc tính chung cho Seller hoặc cấu hình req/opt/def đầy đủ.

Các bước xác nhận theo thứ tự:

1. Tạo thông tin sản phẩm và external reference.
2. Tạo variant/SKU tương ứng, kèm trackInventory và kế hoạch lượng mở đầu nếu đã chuẩn bị kho.
3. Upload ảnh đã được kiểm tra.
4. Gán sản phẩm và variant vào kênh bán.
5. Gán giá VND của variant.
6. Bật hiển thị và cho phép mua trong kênh.

Chỉ sau các bước đó, local listing mới chuyển từ IMPORTING sang READY. UI dùng nhãn “Preparing product” và tạm tắt Edit/Publish trong lúc đang nhập. Server chặn sửa/xóa/reassign/sync trên listing đang nhập, kể cả đường Admin edit, để tránh một thay đổi bị ghi đè giữa các bước. Đây là khóa trong lúc xử lý ghi, không phải hạn chế Admin trên listing đã hoàn thành.

Listing đã ready được giữ nguyên khi chạy lại: tên, giá, trạng thái đã xóa/ẩn, chủ sở hữu hoặc các chỉnh sửa sau đó không bị seed ghi đè. Bản ghi chưa hoàn tất phải dùng đúng source digest ban đầu; không thay JSON để âm thầm đổi ý nghĩa của bước đang chờ.

Khi seller delivery bật, bước chuẩn bị trả warehouse ID và importer lưu inventory_plan cho listing mới trước native write. Lượng mở đầu là dữ liệu hư cấu ổn định theo source ID: 0, 4 hoặc 24–62, không chứng nhận custody hoặc hàng vật lý. VARIANT chỉ được xác nhận khi reference, SKU, trackInventory và quantity đúng warehouse khớp kế hoạch; mất phản hồi thì đọc đối chiếu trước, không tạo lại variant hoặc tự sửa kho chưa xác định.

Listing ready không được nạp lại stock. Bản ghi cũ có kế hoạch rỗng giữ nguyên; không suy lượng mở đầu từ stock hiện tại. Không bật seller delivery thì variant mới không theo dõi kho. Public API vẫn chỉ trả nhãn tồn kho hoặc unknown. Việc nhập chưa tạo purchase/review/view/comment theo sản phẩm hoặc xác nhận nhận hàng.

## Ảnh lưu file

Importer chỉ GET từ hostname publisher đã chấp thuận, dùng TLS verification và không theo redirect. Không gửi app token, cookie hoặc credential nền tảng đến publisher. Mạng của môi trường phải cho phép hostname nguồn; không đổi proxy, tắt TLS hoặc đổi sang host khác để vượt giới hạn.

Mỗi file có giới hạn MEDIA_MAX_FILE_SIZE_MB, mặc định 50 MB, và tối đa 40 triệu pixel. JPEG/PNG/WebP được giải mã, chuẩn hóa sang JPEG, bỏ metadata và lưu atomically trong MEDIA_ROOT/fuzcake/uploads/source-images. Tên file dựa trên hash URL, không dùng tên do nguồn cung cấp. File cache bị hỏng làm importer dừng để đối soát; không dùng ảnh giả thay thế.

Sau khi kiểm, ảnh được gửi multipart sang Saleor và lưu trong media storage native. Database local chỉ giữ binding, source digest, thuộc tính và checkpoint; không giữ bytes/base64 của ảnh. Không đưa cache hoặc ảnh runtime vào Git/source ZIP. Đây là bộ nhập ảnh catalog, chưa thay thế toàn bộ hệ thống upload/chat hoặc công việc dọn file theo vòng đời được yêu cầu trong v26.

## Mất phản hồi và cách kiểm tra

Trước mỗi mutation của listing, importer lưu pending_step và giá trị cần đối chiếu. Khi nhận kết quả hợp lệ, nó lưu ID native và bước đã xác nhận rồi mới xóa pending. PostgreSQL advisory lock ngăn hai importer chạy đồng thời trên cùng database; khóa SQLite trong test không chứng minh khả năng này trên PostgreSQL.

Nếu mất phản hồi hoặc process dừng, lần chạy lại đọc Saleor trước. Chỉ khi resource/reference/kho/ảnh/kênh/giá hoặc trạng thái publish khớp với bước đang chờ, importer mới xác nhận bước đó và tiếp tục các bước còn lại. Nếu không khớp, nó dừng và không gửi lại mutation chưa rõ kết quả. Không gọi quá trình này là rollback qua nhiều dịch vụ hoặc exactly-once.

Kiểm một bản ghi bằng lệnh chỉ đọc:

```bash
python manage.py fuzcake_import_status --source-id 56345
```

Kết quả có tên sản phẩm, reference, native ID, openingInventoryPlan, các bước đã xác nhận và expected của bước chưa rõ; không có token/password. Đối chiếu record trong Saleor bằng công cụ quản trị đã được cấp quyền. Nếu cần sửa kết quả native, thực hiện có chủ ý trên đúng listing/reference; sau đó chạy lại importer để nó đọc và xác nhận. Không tự xóa checkpoint hoặc bật ready bằng tay để vượt qua lỗi.

Kênh, product type và category được tìm theo slug trước khi tạo. Các bước chuẩn bị này không đổi tên hoặc ghi đè resource đã có; không có rollback toàn bộ nếu bước sau thất bại. Cần giữ backup database local, Saleor và các volume media cùng nhau.

[Điều hướng tài liệu](../../NAVIGATION.md)

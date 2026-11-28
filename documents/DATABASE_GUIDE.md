[Điều hướng tài liệu](../NAVIGATION.md)

# Database, backup và vòng đời dữ liệu

## Các kho dữ liệu

PostgreSQL db:18473 chứa hai database cxtra và saleor. fuzzy-pancake migration chạy trong backend image; native Saleor migration chạy trong image Saleor được pin. Volume postgres-data giữ cluster qua down/up. Valkey cache-data giữ cache/broker/queue. Media fuzzy-pancake và Saleor có volume riêng. Activity dùng SQLite riêng trong cxtra-activity, DELETE journal, có namespace riêng và router không ghi bảng business vào SQLite.

[SERVICE_URLS](SERVICE_URLS.md) liệt kê cổng/process; [MODEL_REFERENCE](MODEL_REFERENCE.md) liệt kê local model. Native ID không cấp quyền truy cập hoặc quyền sửa DB. API fuzzy-pancake không ghi trực tiếp bảng Saleor; chỉ setup job được xác nhận chạy native provisioning bên trong Saleor image.

## Khởi tạo, nâng cấp và credential

Init chỉ tạo/bổ sung cấu hình và nhập profile cũ vào .env.fuzcake; nó không tự thay password trong cluster hoặc tài khoản đã có. PostgreSQL image chỉ dùng POSTGRES_PASSWORD để khởi tạo cluster trống. Nếu đổi .env nhưng giữ volume, credential database cũ vẫn có hiệu lực; restore cấu hình khớp hoặc dùng tài khoản quản trị cluster để đổi password có kiểm soát. Không xóa volume chỉ để thử password mới.

Db-check dùng TCP, không bị nhầm với local Unix-socket trust. Sau khi credential hợp lệ, up chạy migration theo dependency; migrate kiểm settings trước khi stop app. Không dùng --fake để bỏ qua lỗi chưa hiểu. Role migration chuyển BUYER thành CUSTOMER và requester kind hủy đơn trước khi thay constraint; giữ password hash, ID/FK, trạng thái và nội dung. Namespace SQLite phải khớp cấu hình; không sinh namespace mới để đọc lại một file cũ.

## Backup và phục hồi

`devctl backup` dùng pg_dump -Fc bên trong container, docker cp giữ nguyên binary trên Windows, rồi dùng SQLite backup API cho activity. File nằm ở backups/, chứa dữ liệu riêng; bảo vệ quyền truy cập và thử restore vào môi trường khôi phục biệt lập. Backup cần giữ phải chuyển ra ngoài project trước destroy. Source ZIP không chứa dump, DB runtime, media upload hoặc env private.

Khi restore, dừng API/worker writers, phục hồi đúng hai database và media, giữ env/token/namespace tương ứng, khởi tạo/đối soát activity riêng, chạy migrations còn thiếu và smoke. Không coi một dump business là backup media hoặc credential. Không công khai token/password trong log hoặc command history; dùng cơ chế nhập secret phù hợp khi quản trị.

### Chụp database và volume ảnh sản phẩm cùng nhau

Ảnh do API quản lý sản phẩm tải lên Saleor thuộc volume `saleor-media`. Database Saleor chứa media ID và storage key. Database fuzzy-pancake chứa liên kết sản phẩm, quyền sở hữu và revision. Giữ cả hai dump và bản sao volume của cùng một lần dừng ghi. Ảnh riêng của ứng dụng ở volume `cxtra-media` cần bản sao riêng khi phục hồi cả hệ thống.

1. Xác định đúng Compose project, tên volume thực tế từ mount của container Saleor và đích backup riêng. Chặn lưu lượng ghi, dừng API, worker, beat của cả hai ứng dụng và mọi nguồn ghi bên ngoài. Để PostgreSQL chạy cho thao tác dump. Giữ cấu hình và token cùng deployment qua kênh quản lý secret.
2. Dump hai database bằng `pg_dump -Fc`. Chụp volume ở chế độ chỉ đọc. Ví dụ Bash bên dưới dùng tên volume đã xác minh và thư mục backup riêng có sẵn do operator chỉ định. Chỉ tiếp tục sau khi cả hai dump, archive và checksum hoàn tất.
3. Kiểm checksum rồi khôi phục hai dump vào database trống và archive vào volume trống của môi trường biệt lập. Dùng phiên bản image tương ứng, kiểm migration, khởi động với cấu hình và token đã phục hồi. Đọc gallery qua API bằng owner, kiểm tài khoản ngoài phạm vi bị từ chối và đối chiếu media ID, storage key, SHA-256 của file gốc. Sau khi kiểm nguồn backup, mới đưa các tiến trình ghi của môi trường nguồn trở lại theo quy trình vận hành.
4. Nếu khôi phục cả hệ thống, thực hiện tương tự với media fuzzy-pancake và SQLite activity theo hợp đồng riêng. Khi dùng `devctl backup` để lấy SQLite, lệnh cần container API đang chạy. Lập cửa sổ bảo trì thích hợp để không mở nguồn ghi trong khi chụp.

```bash
umask 077
docker run --rm --network none \
  --mount "type=volume,src=$saleor_media_volume,dst=/media,readonly" \
  postgres:16-alpine tar -C /media -cf - . > "$backup_directory/saleor-media.tar"
```

Lệnh Bash để giải nén đúng archive tin cậy đã kiểm vào volume trống của môi trường thử:

```bash
docker run --rm -i --network none \
  --mount "type=volume,src=$restore_media_volume,dst=/media" \
  postgres:16-alpine tar -C /media -xf - < "$backup_directory/saleor-media.tar"
```

## Stop, down, reset và destroy

| Lệnh | Dữ liệu và process |
|---|---|
| stop | Dừng tất cả service/UI và job đang chạy; giữ container, volumes, env |
| start / restart | Runtime container hiện có, không replay migration, không nạp env/image mới |
| down | Gỡ container/network project, giữ env và volumes |
| db-clear --yes | Reset hai business DB và activity/queues; giữ media và config |
| destroy --yes [--project NAME] | Gỡ project container/network/declared volumes và xóa runtime local/env/backups/venv; giữ source |

Destroy dùng model teardown riêng, không cần app policy hợp lệ. Project lấy từ flag/shell/env hoặc marker đã lưu; nếu không xác định được phải truyền đúng tên project. Không init cấu hình mặc định để đoán tên project cũ. Local env/backup chỉ bị xóa sau Docker teardown thành công; Docker có thể đã xóa một phần resource trước khi báo lỗi, không có rollback. Marker .local/destroy-project giữ để chạy lại sau khi env đã mất. Source và template giữ nguyên; private migration backups trong .local/config-migration cũng bị xóa; muốn giữ phải chuyển ra ngoài trước khi destroy.

Chỉ image build backend/frontend thuộc project được thử xóa không force; image upstream/shared/in-use có thể còn. Không global prune, không xóa project khác. Để tạo lại môi trường đã chủ động destroy, chạy builtin-setup và chấp nhận cảnh báo tài khoản/giấy phép. Không chạy destroy để sửa lỗi cấu hình hoặc nâng cấp tên setup.

## Activity riêng

Activity-init chỉ migrate activity alias và kiểm namespace/schema trước API/worker. File có bảng lạ hoặc namespace khác bị từ chối, không fallback business DB. Backup/prune/reset theo [ACTIVITY](modules/ACTIVITY.md); reset cần xác nhận và writers đã dừng. Đối soát nguồn, trạng thái, permission và code lỗi theo [SCRIPTS](../SCRIPTS.md) và [STARTUP_RECOVERY](../STARTUP_RECOVERY.md).

[Điều hướng tài liệu](../NAVIGATION.md)

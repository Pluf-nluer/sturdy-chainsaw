[Điều hướng tài liệu](NAVIGATION.md)

# Danh mục lệnh và quy trình vận hành

## Entry point và cấu hình

Chạy tại root `fuzzy-pancake/`: Windows dùng `scripts\devctl.cmd`, Linux/macOS dùng `bash scripts/devctl.sh`. CMD gọi PowerShell; hai triển khai giữ cùng luồng nghiệp vụ. Đường dẫn chứa dấu cách được hỗ trợ. Docker startup không yêu cầu Python/Node trên host.

Chỉ có `.env` cho runtime và `.env.fuzcake` cho job setup có credential. Init giữ giá trị đã có, nhập cấu hình cũ và lưu bản sao riêng trước khi ngừng dùng file cũ. Chi tiết: [CONFIGURATION](documents/CONFIGURATION.md).

## Lệnh được hỗ trợ

| Lệnh | Tác dụng |
|---|---|
| help | Cú pháp; không cần Docker |
| init | Tạo/bổ sung hai file env và nhập cấu hình cũ; chưa tạo account/database |
| fuzcake-setup [--yes] [--api-only] | Thông báo giấy phép, xác nhận dữ liệu/đặc quyền, cấu hình, dựng stack, provision native apps/staff, seed và bật Dashboard/marketplace |
| frontend-builtin | Bật Dashboard và marketplace cho stack hiện có, không seed |
| bootstrap | Init/pull/build/check/migrate/up backend, không chạy bộ dữ liệu builtin |
| up [SERVICE] | Build/reconcile; toàn stack check cấu hình và chạy migration |
| start [SERVICE] | Start runtime container có sẵn; không build/migrate |
| stop [SERVICE] | Stop, giữ container/volumes; không chọn service thì gồm các UI và job đang chạy |
| restart [SERVICE] | Restart runtime có sẵn; không áp dụng image/env mới, không replay job migration |
| down | Gỡ container/network của project, giữ volumes/env |
| status | Container/process, gồm UI và job |
| urls | Bảng URL dùng cổng Docker thực tế; không in URL giả cho UI chưa chạy |
| doctor | Kiểm Docker/Compose |
| diagnostics | State và log db-check, migrate, saleor-migrate, activity-init, DB/cache |
| logs [SERVICE] | Follow log; nhận cả tên job, Ctrl+C để thoát |
| build / pull | Build backend hoặc pull image upstream |
| dashboard | Khởi chạy Dashboard đã có credential builtin, đồng bộ URL loopback |
| migrate | Check cấu hình trước khi stop; migrate hai DB rồi đưa stack lên |
| check | Django check và migration drift |
| test | Backend test suite trên test DB |
| smoke | Probe nền tảng qua mạng container; kiểm API trả đúng VERSION hoặc SERVICE_VERSION đã cấu hình và native GraphQL không lỗi |
| admin [saleor] | Tạo superuser tương tác của fuzzy-pancake hoặc native Saleor |
| access | Cấu hình truy cập/API/CSRF có hiệu lực, không in secret |
| db-check | Credential TCP của cả hai PostgreSQL database |
| saleor-check [--channels] | Read-only integration identity/version/permission/channel; kiểm auction stock dùng command backend trong [STARTUP_RECOVERY](STARTUP_RECOVERY.md) |
| notifications-process [--observe] | Process outbox/auction clock, tùy chọn quan sát nguồn native |
| activity-prune | Dọn activity quá retention |
| backup | PostgreSQL dump và SQLite activity backup API vào backups/ |
| db-clear --yes | Xóa/recreate hai business DB, activity/queue; giữ media/config |
| destroy --yes [--project NAME] | Xóa resource/runtime của project, gồm volumes, env, backup và venv; giữ source |
| image pull\|dl all\|SERVICE | Pull image |
| image up\|down all\|SERVICE | Up/stop service; all down bao gồm UI |
| image clear all\|SERVICE --yes | Stop/remove container, giữ volume/image |
| image prune --yes | Compose down/rmi của project; không global prune |
| venv [PYTHON] / install [PYTHON] | Host Python 3.12 riêng cho phát triển; Docker startup không dùng venv này |

Các lệnh setup cũ đã bị gỡ, không tự chuyển sang luồng khác. Tra cứu nâng cấp tại [BUILTIN_SETUP](documents/BUILTIN_SETUP.md). Redis vẫn là alias service cache.

## Xác nhận, giấy phép và service

Builtin setup in thông báo AGPL-3.0-only/bản quyền trước khi init, pull, seed hoặc tạo staff. Nhập `USE FUZCAKE SETUP`; `--yes` là chấp nhận rõ ràng cho automation. Cảnh báo nêu rõ 200 persona, 40 gian hàng, một Admin fuzcake, ví test và một staff Saleor độc lập. Catalog được nhập qua Saleor, kèm kế hoạch kho hư cấu cho listing mới khi chuẩn bị kho. seed_fuzcake_showcase chạy sau catalog và trước UI, tạo hoặc giữ tám gói grading/năm auction cuối 2027. Dữ liệu đơn/review mới chưa được tạo. `--api-only` bỏ cả hai UI; credential staff vẫn được kiểm/provision bởi job setup đã xác nhận.

Bảng URL cuối chỉ in mỗi dịch vụ một lần. [SERVICE_URLS](documents/SERVICE_URLS.md) là danh sách đầy đủ URL, cổng, backend process, job và thứ tự chuẩn bị. Không suy UI healthy thành mọi API nghiệp vụ đã thành công.

## Vòng đời và dữ liệu

Bootstrap và fuzcake dùng cùng image, settings, schema và migration backend. Trên project mới, bootstrap giữ mặc định không seed fuzcake. Trên project đã có cấu hình, bootstrap/up/start/stop/restart/down không tự chuyển FUZCAKE_ENABLED hoặc đặt lại policy/credential; dùng cấu hình runtime đang lưu. Fuzcake setup được xác nhận mới áp profile và chạy các job seed. Không dùng bootstrap như lệnh xóa hoặc chuyển một deployment fuzcake thành deployment trống.

Toàn stack build/check backend trước startup để lỗi policy dừng sớm; migrate check trước khi stop. Frontend-only không xóa orphan. Startup toàn stack nhận diện cả hai profile UI và dọn container service cũ không còn trong model, giữ volumes.

Start/stop/restart/logs cho frontend có sẵn không chọn lại phiên bản build, nên vẫn dùng để phục hồi khi pin frontend thiếu hoặc không hợp lệ. Up frontend và image up frontend-builtin phải chọn được bản hợp lệ trước khi tạo/reconcile. Image down/clear frontend chỉ thao tác container đang có, không chạy selector hay seed. Logs gồm cả các profile UI; job vẫn chỉ là đích xem log, không được đưa vào start/restart toàn stack. Các option không hỗ trợ của admin, saleor-check, notifications-process, venv/install bị từ chối trước khi gọi Docker hoặc thực hiện thao tác.

Destroy dùng compose.teardown.yaml không cần cấu hình ứng dụng hợp lệ. In rõ project từ flag, shell, env hoặc marker .local/destroy-project. Thiếu danh tính thì yêu cầu đúng tên project; không đoán. Chỉ sau Docker teardown thành công mới xóa runtime local. Image build riêng được xóa không force; upstream/shared/in-use có thể giữ. Backup cần giữ phải chuyển ra ngoài project trước destroy. Không chạy destroy đồng thời với bootstrap. [DATABASE_GUIDE](documents/DATABASE_GUIDE.md) mô tả đầy đủ backup/reset/recovery.

## Công cụ tài liệu và đóng gói source

Các lệnh Python sau dành cho bảo trì source, không phải lệnh startup hoặc seed của devctl:

```bash
python scripts/check_docs.py
python scripts/build_documentation.py
python scripts/package_source.py --output ../fuzzy-pancake-complete.zip
```

`package_source.py` cần Python 3.12+ và Git. Mặc định xuất gói source phục vụ phát triển; thêm `--release` để xuất gói phân phối với tài liệu sản phẩm độc lập. Lệnh kiểm đủ members/bytes/CRC trước thay ZIP; output phải ngoài root source và không làm đổi Git index, env hoặc database. Khi thêm tài liệu, chạy lại documentation builder trước khi đóng gói.

Gói tài liệu phân phối dùng output mới hoặc trống, nằm ngoài source:

```bash
python scripts/build_documentation.py --release --output-directory ../fuzzy-pancake-product-docs --archive ../fuzzy-pancake-product-docs.zip
python scripts/package_source.py --release --output ../fuzzy-pancake-source.zip
```

Công cụ từ chối liên kết đến file không có trong gói, kể cả alias. Tham số --release chọn nội dung phân phối; nó không tuyên bố phần mềm đã đạt mức ổn định để đưa vào vận hành. Cấu hình runtime riêng vẫn được tạo bằng init theo template khi triển khai.



## Công bố chính sách và đăng ký

Setup fuzcake chạy `seed_fuzcake_policies --yes` sau `seed_fuzcake_accounts`, trước catalog/UI; lỗi công bố làm dừng các bước sau. Chạy lại giữ bộ đang hiệu lực, không tạo consent cho tài khoản. Bootstrap không công bố chính sách hư cấu. Deployment thông thường dùng `python manage.py publish_policies --source PATH --scope DEPLOYMENT --actor USERNAME --expected-revision N --yes` sau khi rà nội dung và migration; actor phải có role ADMIN và permission `legal.publish_policies`.

`GET /api/legal/policies/`, `/api/legal/policies/<slug>/` và `/api/legal/policies/<slug>/versions/<version>/` là các route công khai; `/api/legal/acceptance/` chỉ trả biên nhận của session. Chúng không có cổng riêng. Frontend mới có `/policies`, `/register`, `/sign-in` và trang đọc điều khoản đã chấp nhận; chưa chuyển launcher marketplace. [Hợp đồng và cách nâng cấp](documents/modules/LEGAL_POLICIES.md) giải thích định dạng JSON, revision, quyền, lưu phiên bản và argument mới bắt buộc của đăng ký.

## Mua hàng bằng credit fuzcake

Trong backend đã cấu hình, python manage.py settle_fuzcake_wallet_orders xử lý một batch credit đủ điều kiện, trả số scanned/released/blocked; không có option đổi ví/amount hoặc bỏ qua điều kiện. Lịch Celery dùng cùng service. Chỉ dùng database thử riêng để kiểm lệnh; xem [WALLET_ORDER_PAYMENTS](documents/modules/WALLET_ORDER_PAYMENTS.md).


## Dọn file media tin nhắn

Trong backend đã cấu hình, management command `python manage.py prune_direct_media` chạy một batch theo [DIRECT_MESSAGES](documents/modules/DIRECT_MESSAGES.md). Tác vụ nền tương ứng chạy mỗi 300 giây; không thêm hoặc đổi lệnh lifecycle của devctl. Chỉ chạy trên dữ liệu vận hành khi đã xác nhận chính sách retention/backup, không dùng để thử thay đổi source trên deployment đang sử dụng.

## Dọn và xác minh media sản phẩm

Trong backend đã cấu hình, python manage.py maintain_product_media tiếp tục intent đóng gian hàng và dọn asset không còn tham chiếu. Task chạy mỗi 300 giây. Sau khôi phục, python manage.py verify_product_media kiểm kích thước và SHA-256 theo metadata mà không dọn tệp. Cấu hình Saleor API/worker cùng module storage theo [PRODUCT_MEDIA](documents/modules/PRODUCT_MEDIA.md).


## Start và restart trên runtime đã có

start/restart chỉ tác động container hiện có thuộc project và service được chọn. Khi không chọn service, bao gồm runtime backend và các UI đã được tạo; bỏ migration/init đã hoàn tất. Lệnh không tạo lại container hoặc chạy seed, và service chưa có container cần dùng up. Stop/down vẫn theo phạm vi project. Sau start/restart, dùng status và smoke để xác nhận dịch vụ đã sẵn sàng.

## Dọn chi tiết GradeSubmit

Từ backend hoặc container API, `python manage.py prune_gradesubmit_events` redact tối đa grading_journey.cleanup_batch_size sự kiện đã hết privateExpiresAt và in số bản đã dọn. Không có argument chọn owner hoặc force; không xóa timeline/source/custody/inspection latch. Lặp lệnh nếu còn backlog. Worker/beat cũng chạy `apps.core.tasks.prune_gradesubmit_events`; reader che dữ liệu hết hạn trước khi job chạy. Xem [GRADESUBMIT](documents/modules/GRADESUBMIT.md).

[Điều hướng tài liệu](NAVIGATION.md)

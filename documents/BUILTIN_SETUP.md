[Điều hướng tài liệu](../NAVIGATION.md)

# Khởi tạo fuzcake

## Lệnh hiện hành

Tên chuẩn là `fuzcake-setup`. Lệnh `builtin-setup` được giữ làm alias tương thích và chạy cùng bộ giao diện mới; không chạy dataset 20/5/1 và 100 sản phẩm cũ. Profile chuẩn là `.env.fuzcake`; `.env.builtin` chỉ là đầu vào migration.

```powershell
.\scripts\devctl.cmd fuzcake-setup
```

```bash
bash scripts/devctl.sh fuzcake-setup
```

Cần Docker Engine/Desktop, Compose v2 và Linux containers. Đọc thông báo giấy phép và cảnh báo tài khoản active, sau đó nhập `USE FUZCAKE SETUP`; automation dùng `--yes`. Thêm `--api-only` để không bật Dashboard/frontend. Setup ghi dữ liệu thật vào database của môi trường đang chọn; nội dung fuzcake là hư cấu, không phải xác minh danh tính, thanh toán hoặc giao hàng thật.

## Những gì được chuẩn bị

Luồng mới cấu hình backend, Saleor, app/staff native và activity; tạo 200 persona, 40 gian hàng, địa chỉ mặc định, số dư ví test ban đầu, 12 chủ đề cộng đồng với 30 phản hồi và các lựa chọn Fuzcake Delivery. Sau đó nhập catalog từ JSON, tải/kiểm ảnh và xuất bản qua Saleor, tạo tám gói grading minh họa và năm phiên đấu giá cuối 2027 trước khi bật Dashboard và frontend được chọn. Đây chưa phải bộ dữ liệu v26 hoàn chỉnh: chưa có dữ liệu đơn/review/lượt xem theo sản phẩm hoặc màn hình điều phối Delivery. Thanh toán ví là workflow backend riêng; setup không tạo giao dịch đã thanh toán. Đọc [FUZCAKE](FUZCAKE.md) để biết cấu hình, tài khoản, cách chạy lại và giới hạn từng phần.

Dashboard dùng staff Saleor riêng. Admin nền tảng không đăng nhập Dashboard bằng credential nền tảng. Không đưa `.env`, `.env.fuzcake` hoặc backup migration vào Git/chat/log. Credential cũ được giữ, không tự rotate, promote hoặc reactivate tài khoản để làm setup thành công.

`bootstrap` dựng môi trường backend không có seed fuzcake. `frontend-builtin` chỉ bật Dashboard và bản frontend được chọn trên dữ liệu hiện có. [SERVICE_URLS](SERVICE_URLS.md) mô tả URL thực tế; [BUILTIN_FRONTEND](BUILTIN_FRONTEND.md) mô tả giao diện và proxy. Khi có lỗi giữa các bước, kiểm tra [STARTUP_RECOVERY](../STARTUP_RECOVERY.md); không reset volumes để nâng cấp.

Hai cách setup dùng chung backend và migration. Bootstrap trên project đang dùng fuzcake giữ cấu hình runtime/dữ liệu hiện tại; nó không tự chuyển profile hoặc làm sạch deployment. Fuzcake setup chỉ áp cấu hình qua luồng xác nhận và đọc đầy đủ các file trước một lần thay runtime atomic. Lệnh vòng đời không seed lại hoặc sửa consent/credential. Start/restart chỉ dùng container có sẵn; thay env/image cần up. Down giữ volume/env, destroy cần --yes và đúng project. Chi tiết cùng các option tại [SCRIPTS](../SCRIPTS.md).

## Công bố chính sách và đăng ký

Setup fuzcake chạy `seed_fuzcake_policies --yes` sau `seed_fuzcake_accounts`, trước catalog/UI; lỗi công bố làm dừng các bước sau. Chạy lại giữ bộ đang hiệu lực, không tạo consent cho tài khoản. Bootstrap không công bố chính sách hư cấu. Deployment thông thường dùng `python manage.py publish_policies --source PATH --scope DEPLOYMENT --actor USERNAME --expected-revision N --yes` sau khi rà nội dung và migration; actor phải có role ADMIN và permission `legal.publish_policies`.

`GET /api/legal/policies/`, `/api/legal/policies/<slug>/` và `/api/legal/policies/<slug>/versions/<version>/` là các route công khai; `/api/legal/acceptance/` chỉ trả biên nhận của session. Chúng không có cổng riêng. Frontend mới có `/policies`, `/register`, `/sign-in` và trang đọc điều khoản đã chấp nhận; chưa chuyển launcher marketplace. [Hợp đồng và cách nâng cấp](modules/LEGAL_POLICIES.md) giải thích định dạng JSON, revision, quyền, lưu phiên bản và argument mới bắt buộc của đăng ký.

[Điều hướng tài liệu](../NAVIGATION.md)

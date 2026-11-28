[Điều hướng tài liệu](../NAVIGATION.md)

# Phát triển trên máy cá nhân

Đường Docker chuẩn dùng fuzcake-setup để dựng toàn bộ fuzzy-pancake, native Saleor, hai UI và tập dữ liệu. Không có luồng tài khoản/demo local riêng. Máy dùng Docker không cần Python/Node host; chỉ dùng venv/install khi phát triển backend trực tiếp.

Backend host yêu cầu Python 3.12 và dependencies trong backend/requirements.txt. `devctl venv`/`install` giữ venv hiện có hợp lệ; không tự xóa venv khác. Frontend ở frontend-builtin/ với Node theo package.json, npm ci, npm run dev/build/test/test:ui. Dev server không thay thế Dashboard/native Saleor; proxy/runtime endpoint xem [BUILTIN_FRONTEND](BUILTIN_FRONTEND.md).

Chỉ dùng .env và .env.fuzcake. Init nhập cấu hình cũ và lưu backup riêng. Account native Saleor khác account fuzzy-pancake; không dùng password platform cho Dashboard. Existing local-only admin không được mặc nhiên expose qua tunnel. Fuzcake tạo Admin riêng theo danh sách persona; không chuyển tài khoản local cũ thành persona hoặc tự bỏ guard.

[SCRIPTS](../SCRIPTS.md) là danh mục lệnh; [SERVICE_URLS](SERVICE_URLS.md) chứa tất cả endpoint/process; [DATABASE_GUIDE](DATABASE_GUIDE.md) chứa backup/reset. Dùng up sau thay đổi source/env; restart chỉ restart process. Không chạy destroy khi đang cần giữ dữ liệu.

[Điều hướng tài liệu](../NAVIGATION.md)

[Điều hướng tài liệu](NAVIGATION.md)

# Cấu trúc source

| Vị trí | Mục đích |
|---|---|
| backend/apps/ | Account, catalog, commerce, auction, notifications, grading/storage và các module nghiệp vụ |
| backend/config/ | Django/Celery/URL và manifest policy |
| backend/compose.yaml | Stack runtime và profile UI |
| backend/compose.builtin.yaml | Ba job setup được chỉ định, chỉ chúng nhận credential builtin |
| backend/compose.teardown.yaml | Model destroy độc lập với policy/env runtime |
| frontend-builtin-vN/ | React/Vite marketplace, copyright/license, local fonts, API client và UI tests |
| frontend-fuzcake-v1/ | Mô-đun public Brand Library, API client chỉ đọc, namecard và About/Info; có hướng dẫn chạy riêng |
| fuzcake-data/assets/ | Font/icon có notice, các namecard PNG gốc và manifest nguồn/hash |
| scripts/ | CMD/PowerShell/Bash, init/migration cấu hình, native Saleor provisioning, export contract và tests |
| fuzcake-data/ | Nguồn dữ liệu hư cấu tái sử dụng, brief thương hiệu, license và attribution |
| documents/modules/ | Hợp đồng theo module |
| documents/frontend/ | Hướng dẫn giao diện, migration và thiết kế |
| documents/graphql/ | Operation documents sinh từ schema |
| documents/references/ | Nguồn/pin/ghi chú kỹ thuật |
| LICENSES/, LICENSE, COPYRIGHT, NOTICE.md | Giấy phép/attribution |
| .env.template / .env.fuzcake.template | Mẫu cấu hình không chứa secret runtime |
| .env / .env.fuzcake | Runtime private, không đóng gói source |
| .local/config-migration/ | Backup cấu hình cũ private; không đóng gói source |
| backups/, backend/media/, activity runtime | Dữ liệu runtime riêng; không nằm trong source ZIP |

Các file Markdown ổn định có tên UPPER_SNAKE_CASE và liên kết về NAVIGATION ở đầu/cuối. [DOCUMENTATION_INDEX](DOCUMENTATION_INDEX.md) liệt kê từng tài liệu. Source ZIP có đúng một root fuzzy-pancake/ và chứa source/template/tài liệu sản phẩm, không chứa secrets, DB runtime, node_modules hoặc build output.

Git ignore, Docker context và docs archive có phạm vi riêng. Dùng tùy chọn --release khi tạo gói phân phối và kiểm rằng các hướng dẫn đi kèm đủ dùng độc lập.

Thư mục `frontend-builtin/` còn giữ nguồn legacy và đầu ra chuẩn của bộ sinh GraphQL; lệnh khởi chạy chỉ chọn bản đánh số. `media/fuzcake/datas/cardList_en.json` là JSON nguồn; upload runtime không đi cùng source. [FUZCAKE](documents/FUZCAKE.md) mô tả profile và phân vùng dữ liệu.

[Điều hướng tài liệu](NAVIGATION.md)

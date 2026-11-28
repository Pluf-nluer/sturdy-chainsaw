[Điều hướng tài liệu](NAVIGATION.md)

# Copyright and third-party notices

## fuzzy-pancake

Copyright (C) rango-udi. Chủ sở hữu mã nguồn dự án: `rango-udi`.
Quyền của các tác giả và chủ thể bên thứ ba vẫn được giữ nguyên.
Grant: [COPYRIGHT](COPYRIGHT). Giấy phép phần thuộc quyền cấp phép của dự án: [AGPL v3](LICENSE),
SPDX `AGPL-3.0-only`. [LICENSE_GUIDE](LICENSE_GUIDE.md) giải thích phạm vi và cách sử dụng.
Không giả định chủ dự án sở hữu quyền đối với nội dung của upstream.

## Fuzcake Universe

Copyright (c) 2026 rango-udi — https://github.com/rango-udi . Nội dung gốc trong [fuzcake-data](fuzcake-data/DESCRIPTION.md) có [giấy phép CC BY 4.0](fuzcake-data/LICENSE), tách khỏi giấy phép mã nguồn. Giữ [credit](fuzcake-data/ATTRIBUTION.md) và ghi thay đổi khi tái sử dụng. Phạm vi gồm dữ liệu hư cấu và mô tả nhận diện do chủ dự án có quyền cấp phép; ảnh thẻ, official icon, font hoặc nội dung bên thứ ba không được tái cấp phép bởi notice này. Xem [nguồn và ranh giới quyền](fuzcake-data/PROVENANCE.md).

## Saleor Core

Saleor Core: https://github.com/saleor/saleor

Giấy phép: BSD-3-Clause. Copyright (c) 2020–2023, Saleor Commerce;
Copyright (c) 2010–2020, Mirumee Software. All rights reserved.

Toàn văn giữ nguyên: [SALEOR_BSD_3_CLAUSE.txt](LICENSES/SALEOR_BSD_3_CLAUSE.txt).
Không dùng tên tác giả/contributors để ngụ ý bảo chứng khi chưa có chấp thuận.
Thông báo này không tuyên bố fuzzy-pancake được Saleor bảo trợ.

## Dependency và tài liệu nguồn

Dependency trong `backend/requirements.txt` và các image được khai báo trong Compose có giấy phép riêng.
Danh mục notice này là attribution cho các phần được nêu, không phải chứng nhận kiểm kê toàn bộ
package Python, image layer hoặc thành phần bắc cầu. Giữ legal notices đi kèm mỗi dependency khi phân phối.

Script `create_venv.cmd` và đặc tả chức năng do chủ dự án cung cấp; bản gốc được lưu để đối chiếu.
Các notice riêng, nếu có, vẫn có hiệu lực. Không gỡ hoặc tự thay đổi giấy phép của nội dung bên thứ ba.
Các tài liệu lưu trữ mang tên cũ được giữ để giải thích lịch sử; tên hiển thị của mỗi triển khai được cấu hình bằng `PLATFORM_NAME`. fuzcake là một bản dựng sẵn của dự án.

---

## Saleor schema và ảnh mẫu

File `backend/apps/catalog/tests/fixtures/saleor-3.23.44.graphql` là snapshot nguyên bản của `saleor/graphql/schema.graphql` tại tag Saleor 3.23.44, giữ giấy phép BSD-3-Clause và copyright upstream theo `LICENSES/SALEOR_BSD_3_CLAUSE.txt`. Nguồn: https://github.com/saleor/saleor/blob/3.23.44/saleor/graphql/schema.graphql.

Fixture `backend/apps/catalog/tests/fixtures/saleor_url_setting.py` trích nguyên hàm kiểm tra URL từ `saleor/settings.py` tại tag 3.23.44, cùng giấy phép BSD-3-Clause và notice Saleor nêu trên. Fixture chỉ dùng kiểm thử, không thay thế settings upstream.

Fixture `backend/apps/catalog/tests/fixtures/saleor_app_token_gate.py` trích nguyên hàm promise_app từ `saleor/graphql/app/dataloaders/utils.py` tag 3.23.44, cùng giấy phép BSD-3-Clause và notice Saleor nêu trên.

Các URL ảnh mẫu tham chiếu ảnh CC0-1.0 trên Wikimedia Commons. Thư mục `backend/apps/catalog/fixtures/demo_images/` phân phối snapshot chính 5 JPEG này đã tải từ nguồn chính thức; manifest đi kèm giữ URL, trang nguồn, tác giả, giấy phép và SHA-256 nội dung. Snapshot ảnh không thuộc giấy phép AGPL của mã cxtra; giữ CC0-1.0 của từng nguồn. JSON và importer giữ tác giả, URL trang nguồn và giấy phép; danh sách ở [SAMPLE_DATA](documents/SAMPLE_DATA.md). Giấy phép AGPL của mã cxtra không thay thế giấy phép ảnh.

## Saleor Dashboard

Service Dashboard dùng image upstream được pin trong `.env.template`; giấy phép BSD-3-Clause của source Dashboard được giữ ở [SALEOR_DASHBOARD_BSD_3_CLAUSE](LICENSES/SALEOR_DASHBOARD_BSD_3_CLAUSE.txt), từ tag 3.23.35. Image và dependency đi kèm giữ notice riêng. Cấu hình proxy/helper thuộc cxtra không thay thế giấy phép upstream hoặc hàm ý Saleor bảo trợ dự án.

## Google Material Symbols và giao diện builtin

`frontend-builtin/src/assets/material-symbols-rounded.ttf` là subset Google Material Symbols Rounded,
tải từ Google Fonts CSS API. Giấy phép Apache-2.0; giữ nguyên [toàn văn](LICENSES/MATERIAL_SYMBOLS_APACHE_2_0.txt).
URL nguồn, glyph và SHA-256 ở [manifest](frontend-builtin/src/assets/material-symbols.json).
Nguồn chính thức: https://developers.google.com/fonts/docs/material_symbols.
Copyright icon/font thuộc Google và tác giả upstream; không gán quyền sở hữu phần này cho fuzzy-pancake.
Mã UI riêng giữ [copyright](frontend-builtin/COPYRIGHT) và [AGPL-3.0-only](frontend-builtin/LICENSE).


## Lucide và frontend có phiên bản

`frontend-builtin-v1` dùng các icon chính thức từ `lucide-react`, giấy phép ISC được giữ tại [LUCIDE_ISC](LICENSES/LUCIDE_ISC.txt). Bản sao font Material Symbols giữ Apache-2.0 cùng manifest nguồn. Hai giấy phép icon không thay thế giấy phép AGPL của mã ứng dụng.

## Brand Library và bộ namecard Fuzcake

`frontend-fuzcake-v1` dùng 10 typeface lưu nguyên byte từ Google Fonts tại revision được ghi trong [manifest](fuzcake-data/assets/fonts/manifest.json). Mỗi font giữ OFL-1.1 và thông báo bản quyền riêng trong thư mục tương ứng. Subset Material Symbols giữ nguyên byte và Apache-2.0; Lucide giữ ISC, với notice tự đầy đủ trong fuzcake-data/assets/icons và bản sao được phân phối trong frontend.

Các [namecard PNG](fuzcake-data/NAMECARDS.md) là bố cục gốc của rango-udi theo giấy phép dữ liệu CC BY 4.0; quyền đối với hình học icon và phần mềm font bên thứ ba vẫn giữ nguyên. Code giao diện/renderer dùng AGPL-3.0-only. Việc gói asset không chuyển quyền sở hữu upstream hoặc chứng nhận kết nối với ngân hàng/carrier.

## FFmpeg và xử lý video tin nhắn

Docker backend cài ffmpeg/ffprobe từ gói Debian, dùng để kiểm container/codec và remux tệp người dùng. FFmpeg thuộc các tác giả upstream, với giấy phép phụ thuộc cấu hình build; xem https://ffmpeg.org/legal.html và copyright/license của gói trong image tại /usr/share/doc/ffmpeg/. Giữ notice và các nghĩa vụ nguồn tương ứng khi phân phối image. Không có binary FFmpeg được chép vào mã nguồn hoặc tái cấp phép theo giấy phép dữ liệu fuzcake.

[Điều hướng tài liệu](NAVIGATION.md)

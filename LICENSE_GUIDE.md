[🧭 Điều hướng tài liệu](NAVIGATION.md)

# License guide

## Giấy phép của fuzzy-pancake

Mã nguồn, script, cấu hình và tài liệu do chủ dự án/các tác giả có quyền cấp phép được phát hành theo
**GNU Affero General Public License, version 3 only**, SPDX **`AGPL-3.0-only`**, trừ nội dung có
thông báo hoặc giấy phép riêng. Xem grant trong [COPYRIGHT](COPYRIGHT) và toàn văn [LICENSE](LICENSE).
Nhãn “cxtra contributors” ghi nhận tập thể tác giả, không chuyển quyền sở hữu sang một pháp nhân mới.

Không có thang bậc pháp lý duy nhất cho “giấy phép cao nhất”. AGPL được chọn để đáp ứng mục tiêu
copyleft mạnh và cung cấp source cho người dùng của bản sửa đổi được vận hành qua mạng.
`only` giữ lựa chọn ở phiên bản 3, không tự động cho phép thay bằng một phiên bản tương lai.
Không thêm điều kiện phi thương mại hoặc cấm cung cấp dịch vụ vào văn bản AGPL chuẩn.

## Nghĩa vụ chính

- Giữ thông báo bản quyền/giấy phép và các legal notices áp dụng; ghi nhận sửa đổi khi phân phối.
- Khi chuyển giao tác phẩm thuộc phạm vi AGPL, đáp ứng quy định Corresponding Source và quyền người nhận.
- Theo điều 13, bản sửa đổi có tương tác qua mạng phải cung cấp cơ hội nhận Corresponding Source
  cho người dùng tương tác từ xa bằng cách phù hợp với giấy phép.
- Source phải tương ứng đúng bản đang cung cấp/vận hành, gồm các script cần để build/install/run/modify
  theo định nghĩa của giấy phép; một URL trỏ tới bản không tương ứng không đáp ứng điều này.
- Giấy phép cho phép sử dụng thương mại theo điều kiện của nó. Không đồng nghĩa quyền độc quyền
  thương mại, cấm bán lại, hoặc buộc công khai tất cả dữ liệu và dịch vụ không liên quan.
- Không đưa secret, dữ liệu người dùng, credential provider hoặc backup production vào gói source.

Nhà vận hành phải tổ chức cơ chế cung cấp source thực tế và legal notices cho bản triển khai.
Việc chỉ đặt file LICENSE trong repository/image không tự chứng minh mọi nghĩa vụ đã được đáp ứng.
Không giả định có repository public hay URL nhận source nếu chưa thiết lập.

## Saleor và bên thứ ba

Saleor Core giữ **BSD-3-Clause** của Saleor Commerce/Mirumee Software.
[Bản giấy phép upstream](LICENSES/SALEOR_BSD_3_CLAUSE.txt) được giữ nguyên.
Điều kiện BSD cho phép dùng/phân phối với hoặc không sửa đổi khi giữ các notice, disclaimer
và điều kiện không dùng tên tác giả để bảo chứng khi chưa có phép.
Lựa chọn AGPL cho mã thuộc quyền cấp phép của dự án không đổi giấy phép Saleor hoặc dependency.

Kiến trúc dùng Saleor như một service riêng qua GraphQL. Việc giao tiếp API không tự là hành vi
đổi giấy phép upstream. Nếu sao chép/link/kết hợp mã, phải đánh giá phạm vi tác phẩm kết hợp
và điều kiện của từng thành phần; không suy ra toàn bộ mọi service đều tự động thuộc AGPL.

Docker base images và dependency giữ giấy phép của chúng. Khi phân phối image/binary bundle,
thu thập notices và source offers tương ứng của toàn bộ thành phần thực sự có trong bản phân phối;
file notice Saleor không thay thế kiểm kê dependency hoặc giấy phép hệ điều hành trong image.
Xem [NOTICE](NOTICE.md) để biết ranh giới attribution.

## Bộ dữ liệu Fuzcake Universe

[Fuzcake Universe](fuzcake-data/DESCRIPTION.md) có giấy phép riêng [CC BY 4.0](fuzcake-data/LICENSE) cho dữ liệu, tên/mô tả hư cấu và tài liệu nhận diện gốc do rango-udi có quyền cấp phép. Có thể dùng lại, sửa và phân phối, kể cả thương mại, khi giữ ghi công, liên kết giấy phép và nêu thay đổi. Xem [ATTRIBUTION](fuzcake-data/ATTRIBUTION.md) và [PROVENANCE](fuzcake-data/PROVENANCE.md).

Giấy phép dữ liệu không đổi AGPL của mã nguồn. Thẻ bài/ảnh minh họa, icon, font và nội dung bên thứ ba vẫn có quyền/giấy phép riêng; không chuyển quyền sở hữu chỉ vì được đặt trong profile fuzcake. Brief logo/namecard không đồng nghĩa đã có artwork hoặc font binary được phép phân phối.

## Nguồn chuẩn

- [AGPL v3 — SPDX](https://spdx.org/licenses/AGPL-3.0-only.html)
- [AGPL v3 — Open Source Initiative](https://opensource.org/license/agpl-3.0)
- [AGPL v3 — GNU](https://www.gnu.org/licenses/agpl-3.0.html)
- [Saleor license](https://github.com/saleor/saleor/blob/3.23.44/LICENSE)

Bản tóm tắt này hỗ trợ sử dụng repository; khi có khác biệt, văn bản giấy phép áp dụng là căn cứ.
Phân phối một bundle/kết hợp khác kiến trúc đã nêu cần được rà soát theo nội dung thực tế.

---

[🧭 Điều hướng tài liệu](NAVIGATION.md)

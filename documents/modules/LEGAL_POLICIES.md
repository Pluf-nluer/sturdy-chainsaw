[Navigation](../../NAVIGATION.md)

# Chính sách công khai và điều khoản khi đăng ký

## Người dùng đọc và đồng ý như thế nào

`/policies` trong frontend mới là thư viện chính sách. Mỗi văn bản có tiêu đề, phần giới thiệu, phiên bản, ngày có hiệu lực, mục lục và toàn bộ nội dung. Footer của Brand Library, ví, tài khoản và chính sách có liên kết Terms, Privacy, All policies và Your account. Người chưa đăng nhập vẫn đọc được. Mở trang, đăng nhập hoặc chạy setup không tạo sự đồng ý.

Profile fuzcake có tám văn bản tiếng Anh: Terms of service, Privacy, Buying & selling, Shipping, Returns & cancellations, Auctions, Grading và Community guidelines. [Nguồn nội dung](../../fuzcake-data/catalog/policies.json) mô tả môi trường hư cấu và những giới hạn đang có. Đây không phải điều khoản pháp lý được duyệt cho một dịch vụ thương mại thật. Nội dung đấu giá không xác nhận ví đã thanh toán hoặc bảo đảm nghĩa vụ đấu giá; cơ chế đầy đủ vẫn được theo dõi riêng trong yêu cầu sản phẩm.

`/register` cho tạo Customer bằng username, display name, mật khẩu và thông tin liên hệ theo policy tài khoản. Hai ô Terms và Privacy luôn bỏ chọn ban đầu. Liên kết mở đúng phiên bản ở tab mới để giữ form. Khi văn bản đang có hiệu lực thay đổi, backend từ chối lần đăng ký dùng bộ cũ. Giao diện giữ thông tin nhập, tải văn bản mới và bỏ chọn cả hai ô; người dùng đọc và lựa chọn lại. Không tự thử tạo tài khoản lần nữa sau khi mất phản hồi.

Đăng ký thành công không tự đăng nhập, không xác thực email/điện thoại và không bật consent activity. `/sign-in` cho đăng nhập, xem thông tin tài khoản và mở Terms/Privacy đã đồng ý; `/account/policies/terms` và `/account/policies/privacy` trả đúng toàn văn lịch sử của tài khoản trong session. Tài khoản cũ hoặc do setup tạo có thể chưa có biên nhận; giao diện nói rõ điều đó, không gán văn bản mới nhất. Các trang xác minh email trước đăng nhập, khôi phục/đổi mật khẩu được mô tả tại [ACCOUNT_ACCESS](ACCOUNT_ACCESS.md). Trang Account chưa phải toàn bộ hồ sơ; xác minh điện thoại thật và social sign-in chưa được cung cấp bởi các trang này.

## HTTP và trường dữ liệu

Các route dưới nằm cùng origin, không cần cổng riêng. GET không ghi chấp nhận. Response không được cache; biên nhận riêng có `private, no-store`.

| Route GET | Kết quả và quyền |
|---|---|
| `/api/legal/policies/` | Bộ đang hiệu lực của context server: `id` UUID, `digest`, `scope`, `publishedAt`, `revision`, `platformName`, `documents` đầy đủ. Công khai. |
| `/api/legal/policies/<slug>/` | `{document}` hiện hành, công khai. |
| `/api/legal/policies/<slug>/versions/<version>/` | `{document}` từng công bố trong cùng context, kể cả khi không còn hiện hành. Không tự chuyển sang bản mới. |
| `/api/legal/acceptance/` | Cần session đang hoạt động. `{account:{id,displayName,role},acceptance}`; `acceptance` là null nếu chưa có biên nhận. Không nhận owner selector. |

Một `document` gồm `slug`, `version`, `title`, `effectiveOn`, `summary`, `sections:[{id,title,paragraphs}]`, `digest`, `publishedAt`, `url`. URL trỏ tới phiên bản cố định. `effectiveOn` là ngày lịch `YYYY-MM-DD`; timestamp có múi giờ. `acceptance` khác null gồm `publicationId`, `acceptedAt`, hai `documents` đầy đủ cho Terms và Privacy. Account ID chỉ xuất hiện trong response riêng để tránh ghép dữ liệu của hai phiên đăng nhập; public policies không xuất ID người công bố.

Không có bộ hiện hành hoặc nội dung lưu không khớp fingerprint: HTTP 503 `FEATURE_UNAVAILABLE`. Không có văn bản: 404 `NOT_FOUND`. Biên nhận cần đăng nhập: 401 `AUTH_REQUIRED`. Method khác GET: 405. Không coi lỗi đọc thành danh sách rỗng hoặc biên nhận null.

GraphQL `register` bắt buộc thêm `legalPublicationId: UUID!` cùng `acceptTerms: true` và `acceptPrivacy: true`. ID lấy từ bộ người dùng vừa được xem. Nếu bộ đã đổi, lỗi `CONFLICT`, field `legalPublicationId`, params `legalChanged: true`; không tạo User hoặc biên nhận. Nếu thiếu ID, GraphQL từ chối trước resolver. Những ràng buộc username/password/contact/rate limit vẫn được áp dụng. `publicConfig.usernameGuidance` giải thích ký tự username cho phép theo policy; không trả tên preset nội bộ cho người dùng.

## Công bố nội dung cho deployment

Bootstrap không tự công bố điều khoản fuzcake cho nền tảng thật. Người vận hành chuẩn bị JSON của mình, rà toàn văn và công bố rõ ràng sau migration. Chưa có bộ Terms/Privacy hiện hành thì đăng ký mới bị chặn; tài khoản hiện có không bị sửa vì điều này.

Ví dụ dưới mô tả cấu trúc tối thiểu, không phải toàn văn dùng cho khách hàng:

```json
{
  "schemaVersion": 1,
  "scope": "DEPLOYMENT",
  "documents": [
    {
      "slug": "terms",
      "version": "2026.11.22-v1",
      "title": "Terms of service",
      "effectiveOn": "2026-11-22",
      "summary": "Replace this text with your reviewed service conditions.",
      "sections": [{"id": "service", "title": "Your service", "paragraphs": ["Write the complete reviewed conditions here."]}]
    },
    {
      "slug": "privacy",
      "version": "2026.11.22-v1",
      "title": "Privacy policy",
      "effectiveOn": "2026-11-22",
      "summary": "Replace this text with your reviewed privacy information.",
      "sections": [{"id": "information", "title": "Your information", "paragraphs": ["Explain the actual collection, use, retention and contact arrangements here."]}]
    }
  ]
}
```

1. Áp dụng migration `legal.0001_published_policies_and_acceptance` bằng quy trình migration thông thường. Giữ backup và database hiện có; không reset để nâng cấp.
2. Chuẩn bị Admin còn hoạt động có permission Django `legal.publish_policies`. Chuỗi role ADMIN riêng không đủ. Tài khoản local-only vẫn phải ở context được phép. Không dùng Persona fuzcake để công bố DEPLOYMENT.
3. Lưu JSON ở đường dẫn mà process backend đọc được, ngoài public assets. Các đoạn là plain text; không có HTML, script hoặc đường dẫn file do HTTP client cung cấp.
4. Lần đầu dùng `--expected-revision 0`. Lần sau đọc `revision` tại `/api/legal/policies/` trong đúng profile và rà thay đổi trước khi công bố. Cần tăng version của văn bản có nội dung thay đổi; văn bản không đổi giữ version cũ.
5. Chạy từ thư mục backend với môi trường deployment đang được chọn:

```bash
python manage.py publish_policies --source /path/to/reviewed-policies.json --scope DEPLOYMENT --actor platform_owner --expected-revision 0 --yes
```

`--yes` xác nhận công bố nội dung cho người dùng; không phải sự đồng ý thay họ. Trong container, cung cấp file bằng cơ chế mount/copy được người vận hành kiểm soát trước khi chạy command. Không đưa secret hoặc file runtime vào Git. Công cụ không tự cấp permission cho actor.

Ngày có hiệu lực phải đã đến theo `TIME_ZONE` của backend; chưa có lịch tự kích hoạt tương lai. Khi hai người công bố khác bộ từ cùng revision, chỉ một lần được kích hoạt; lần còn lại phải đọc và rà lại. Công bố đúng bộ đang hoạt động là no-op. Có thể kích hoạt lại bộ cũ bằng revision hiện hành và command rõ ràng; lịch sử và biên nhận không bị xóa. Không sửa trực tiếp database để thay chữ trong một version đã công bố.

## Định dạng nguồn và giới hạn

Tất cả field trong ví dụ đều bắt buộc, không có field tùy chọn hoặc null. Không nhận field lạ hoặc JSON key trùng. `schemaVersion` phải là số nguyên 1; `scope` phải khớp command. DEPLOYMENT có 2–32 văn bản và phải chứa slug `terms`, `privacy`; FUZCAKE cũng bắt buộc đủ tám slug đã nêu. Có thể thêm văn bản khác trong giới hạn, không có slug trùng.

| Field | Giới hạn |
|---|---|
| slug | Tối đa 48 ký tự; chữ thường, số, dấu nối; bắt đầu bằng chữ; không nối liên tiếp hoặc ở cuối |
| version | Tối đa 64 ký tự; chữ/số đầu tiên, sau đó chữ, số, dấu chấm, gạch dưới hoặc gạch nối |
| title, section.title | 1–180 ký tự, không chỉ khoảng trắng |
| summary | 1–600 ký tự |
| sections | 1–40 phần; ID riêng trong văn bản, tối đa 48 ký tự, chữ thường/số/gạch nối, bắt đầu bằng chữ |
| paragraphs | 1–15 đoạn mỗi phần; mỗi đoạn 1–5.000 ký tự |
| Văn bản/file | Mỗi văn bản tối đa 100.000 byte JSON; file tối đa 2.000.000 byte |

Không có control character trong các trường text. Mỗi paragraph là một chuỗi, không nhét xuống dòng để giả nhiều đoạn. Backend chuẩn hóa thứ tự văn bản theo slug và tính SHA-256 trên nội dung canonical để đối chiếu; fingerprint không phải chữ ký điện tử hay sự phê duyệt pháp lý.

## Lưu trữ, quyền và setup fuzcake

`DocumentVersion` giữ nguyên văn và khóa duy nhất `(scope,slug,version)`. `Publication` là bộ đầy đủ có digest, tác giả ban đầu, thời điểm và origin. `Registry` chỉ bộ hiện hành và revision theo context. `PublicationChange` ghi mỗi lần kích hoạt với actor, revision và origin, kể cả kích hoạt lại bộ cũ. `RegistrationAcceptance` gắn một User, bộ đã đọc và hai văn bản với thời điểm chấp nhận. Các tham chiếu dùng PROTECT; dịch vụ không cung cấp sửa/xóa lịch sử.

Khi tạo tài khoản, khóa registry được giữ đến lúc User và biên nhận cùng commit. Công bố cũng khóa registry. Vì vậy đăng ký đồng thời với kích hoạt hoặc giữ đúng bộ đã đọc, hoặc bị từ chối vì bộ cũ; không gán bộ mới vào lựa chọn cũ. User timestamps tương thích được ghi cùng thời điểm; dữ liệu timestamps cũ không được dùng để bịa version.

`FUZCAKE_ENABLED` trên server chọn context FUZCAKE; tắt thì dùng DEPLOYMENT. Không có tham số HTTP cho client chọn context. Archive công khai theo context hiện hành. Biên nhận riêng vẫn trả nguyên văn đã ghi của chính tài khoản, kể cả khi context đổi, nếu session còn được phép. Persona bị chặn khi fuzcake tắt theo quy tắc tài khoản hiện có.

`fuzcake-setup` chạy `seed_fuzcake_policies --yes` sau persona và trước catalog. Lần đầu dùng Admin Persona 200 còn hoạt động/có quyền để công bố nguồn trong fuzcake-data, origin `FUZCAKE_SETUP`. Chạy lại kiểm bộ đã lưu và giữ chính sách đang hoạt động, kể cả bản đã tùy biến; không đặt lại bản mặc định. Command `publish_policies` ghi origin `OPERATOR_MANUAL`. Không có acceptance cho bất kỳ persona nào chỉ vì setup. Không thêm biến env mới cho việc công bố: nguồn nội dung và revision là lựa chọn rõ ràng của operator.

## Nâng cấp client và chạy giao diện

Đây là thay đổi không tương thích của mutation đăng ký: client cũ chỉ gửi hai boolean sẽ nhận lỗi thiếu argument. Cập nhật client để hiển thị bộ chính sách, lấy ID sau khi đọc và cho chọn rõ hai ô; không lấy ID mới nhất rồi tự đính vào boolean cũ. Các operation/schema/reference đã được sinh lại. Frontend builtin cũ chưa được chuyển sang luồng này và không được coi là giao diện đăng ký được hỗ trợ cho hợp đồng mới.

Frontend mới dùng `/register`, `/sign-in`, `/policies`, `/policies/<slug>`, `/policies/<slug>/<version>` và `/account/policies/{terms|privacy}`. Chạy bằng lệnh phát triển trong [BRAND_LIBRARY](../../frontend-fuzcake-v1/BRAND_LIBRARY.md). Khi phục vụ build, route trang cần fallback `index.html`; `/api/`, `/auth/`, `/graphql/` phải proxy tới backend cùng origin, giữ cookie/CSRF và không fallback thành HTML. Không đặt credential vào client hoặc biến VITE. Module mới chưa có đầy đủ marketplace; `marketplaceReady=false` và launcher vẫn chưa chuyển sang cây mới.

## Kiểm tra khi bảo trì

`apps.legal.tests` kiểm công bố, version, scope, quyền, consent, lỗi và rollback; `apps.legal.test_concurrency` cần PostgreSQL thật để kiểm khóa. Chạy `RUN_FUZCAKE_POLICY_BROWSER=1` cùng `apps.legal.test_browser` trong môi trường test riêng có Node/Chromium để mở Django/Vite và kiểm form thật. Runner tự tạo tài khoản trong test database, không chạy vào deployment. UI kiểm bằng `npm test`, build bằng `npm run build` tại frontend mới. Môi trường/kết quả của từng đợt nằm trong update tương ứng; các kiểm tra không chứng minh nhà cung cấp mail, pháp lý hoặc thanh toán thật đã được xác nhận.

[Navigation](../../NAVIGATION.md)

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Grading service guide

Module `apps.grading` phục vụ F087: xem và so sánh thông tin gói dịch vụ theo tổ chức grading, phí niêm yết, thời gian dự kiến, các mốc xử lý và thông báo chậm trễ. Operator nhập dữ liệu và chịu trách nhiệm xác minh nguồn, phạm vi phí và hiệu lực. Không có bảng giá chính thức được seed, không lấy giá qua mạng. Riêng fuzcake-setup tạo tám gói minh họa PSA, Beckett, CGC và SGC, ghi rõ Fuzcake example trong tên và nguồn. Bootstrap không tạo các gói này. Chạy lại giữ chỉnh sửa, trạng thái công bố và hiệu lực, kể cả gói hết hạn. Đây không phải báo giá chính thức; xem [FUZCAKE](../FUZCAKE.md). Khi chưa nhập/công bố gói, danh sách rỗng là trạng thái thật.

API là GraphQL tại `POST /graphql/`. Public query không cần đăng nhập. Mutation và lịch sử yêu cầu session fuzzy-pancake, CSRF, role ADMIN đang hoạt động và permission `grading.manage_service_packages`. Staff hoặc role ADMIN riêng lẻ không đủ. Hướng dẫn xác thực ở [ACCOUNTS](ACCOUNTS.md).

## Ranh giới

Gói chỉ là thông tin để lựa chọn, không xác nhận tổ chức grading đã tiếp nhận thẻ, không tạo submission/order, không giữ giá, không tính toàn bộ chi phí vận chuyển/thuế và không thu tiền. Thời gian tính bằng ngày làm việc từ lúc tổ chức grading tiếp nhận, không gồm vận chuyển/khâu trung gian trừ khi mô tả nói rõ; đây là ước lượng do operator nhập, không phải lịch giao nhận hay SLA bảo đảm. `timelineNote` mô tả các mốc dự kiến; `delayNotice` là thông tin chậm trễ do operator cập nhật, không phải tiến độ của một hồ sơ cá nhân.

Không tự quy đổi tiền tệ. Một lần so sánh phải dùng gói cùng tiền tệ và cùng số lượng thẻ. Không xếp hạng gói tốt nhất hay xem tổng phí niêm yết là báo giá cuối cùng. Client phải hiển thị includedFees, excludedFees, sourceNote, thời hạn hiệu lực và timeline/delay cùng số tiền. Toàn bộ text là plain text; escape HTML khi hiển thị.

Module lưu trong database nghiệp vụ fuzzy-pancake; không dùng SQLite activity, không gọi Saleor và không ghi activity. Không cần worker/broker/service ngoài. Backup database fuzzy-pancake bao gồm gói và lịch sử sửa đổi.

## Cấu hình

Manifest duy nhất: `backend/config/modules/grading_guide.toml`, giá trị trong `.env`.

| Biến | Mặc định | Giới hạn / ý nghĩa |
|---|---|---|
| POLICY_GRADING_GUIDE_ENABLED | true | true/false; chặn đọc/ghi guide khi tắt, không bật các chức năng grading khác |
| POLICY_GRADING_GUIDE_TEXT_MAX_LENGTH | 2000 | 1–3000, cho các đoạn mô tả/ghi chú |
| POLICY_GRADING_GUIDE_PAGE_SIZE | 20 | 1–100; mặc định và tối đa một trang |
| POLICY_GRADING_GUIDE_MAX_COMPARE | 5 | 2–10, tối đa số gói trong một lần so sánh |
| POLICY_GRADING_GUIDE_MAX_CARDS | 100 | 1–1000, tối đa quantity và minimumCards |
| POLICY_GRADING_GUIDE_MAX_VALIDITY_DAYS | 90 | 1–365, giới hạn độ dài hiệu lực khi lưu |
| POLICY_GRADING_GUIDE_CURRENCIES | VND,USD,EUR | Tập con không trùng, không rỗng; phân cách dấu phẩy, không dấu cách |

Preset tiền tệ tại `apps/grading/contract.py`: VND không có phần lẻ, USD/EUR tối đa hai chữ số thập phân; không tự làm tròn. Khi bỏ một tiền tệ khỏi allowlist, gói tiền tệ đó biến mất khỏi public query ngay nhưng admin vẫn đọc được. Thay đổi giới hạn input không tự sửa các bản ghi đã lưu. Client đọc hướng dẫn qua `publicConfig { gradingGuide { enabled textMaxLength pageSize maxCompare maxCards maxValidityDays currencies } }`; không được override cấu hình server.

## Đối tượng gói và hợp đồng input

`req`: phải gửi; `opt`: không bắt buộc; `def`: server áp dụng mặc định khi bỏ qua. `GradingPackageInput` là **full replacement**, không phải patch: phải gửi lại tất cả trường req; trường def bị bỏ qua sẽ trở về mặc định. Để chỉ đổi published, đọc bản admin hiện tại, sao chép đầy đủ input, đổi published rồi gửi kèm revision.

| Trường | Kiểu / chế độ | Mặc định, giới hạn | Null / ví dụ |
|---|---|---|---|
| code | String / req, ngoài input | Key bất biến, unique; `[a-z0-9][a-z0-9-]{0,63}` | Không null; `example-standard` |
| expectedRevision | Int / req, ngoài input | `0` để tạo; bản đã có phải dùng revision hiện tại | Không null; revision bản tạo là `1` |
| organization | String / req | 1–80 ký tự, một dòng | Không null; `Example Grader` |
| name | String / req | 1–120 ký tự, một dòng | Không null; `Standard` |
| description | String / def | `""`, tối đa textMaxLength | Không null; bỏ qua để rỗng |
| currency | String / req | VND/USD/EUR theo allowlist | Không null; `USD` |
| feePerCard | Decimal / req | Không âm, tối đa 12 chữ số phần nguyên | Không null; gửi chuỗi `"12.30"` |
| handlingFee | Decimal / req | Phí cố định một hồ sơ; cùng đơn vị/giới hạn feePerCard | Không null; `"1.10"`, gửi `"0"` nếu không tính |
| minimumCards | Int / def | `1`, trong 1–maxCards | Không null |
| maximumDeclaredValue | Decimal / opt | Không mặc định số; ngưỡng trên của giá trị khai báo **mỗi thẻ** | Null/bỏ qua: không đặt ngưỡng; `"100.00"` |
| businessDaysMin | Int / req | 1–730, không lớn hơn businessDaysMax | Không null; `10` |
| businessDaysMax | Int / req | businessDaysMin–730 | Không null; `20` |
| timelineNote | String / req | 1–textMaxLength, mô tả các mốc và điểm bắt đầu tính thời gian | Không null |
| delayNotice | String / def | `""`, tối đa textMaxLength | Không null; rỗng nghĩa chưa có ghi chú, không chứng minh không chậm |
| includedFees | String / req | 1–textMaxLength, phạm vi phí đã niêm yết | Không null |
| excludedFees | String / req | 1–textMaxLength, chi phí chưa bao gồm | Không null; ghi rõ nếu không có khoản loại trừ |
| sourceNote | String / req | 1–textMaxLength, nguồn và ngày operator kiểm tra | Không null; không tự xác minh nguồn |
| validFrom | DateTime / req | Thời gian có timezone | Không null; ISO 8601 với Z hoặc offset |
| validUntil | DateTime / req | Lớn hơn validFrom; chênh lệch ≤ maxValidityDays | Không null; kết thúc là exclusive |
| published | Boolean / def | `false` | Không null; chỉ true mới có thể công khai |

Text normalize NFC, CRLF/CR thành LF, trim hai đầu. Cho xuống dòng/tab ở các đoạn text, không cho control khác/surrogate; name và organization chỉ một dòng. Giới hạn đếm ký tự Python trước/sau normalize, không phải byte/grapheme. Input rỗng cho trường req bị từ chối. Decimal nên gửi JSON string; không gửi dấu phẩy phân nghìn, số âm, exponent hoặc giá trị NaN/Infinity. Phần lẻ vượt minor units bị từ chối thay vì làm tròn.

Output `GradingPackage` chứa các trường gói phía trên và `revision, createdAt, updatedAt`; không có actor ID. Public chỉ trả gói published=true, validFrom ≤ thời điểm đọc < validUntil, tiền tệ còn được cho phép. Mỗi lần đọc lại đánh giá hiệu lực, không chờ tác vụ cleanup. Hết hạn không tự sửa published trong database.

## Queries và mutation

| API | Quyền / kết quả |
|---|---|
| gradingPackages(organization, currency, first, beforeId) | Public, trang các gói đang hiệu lực; organization lọc chính xác không phân biệt hoa/thường |
| gradingPackage(code) | Public, một gói đang hiệu lực; gói draft/hết hạn/future cùng trả NOT_FOUND |
| compareGradingPackages(codes, cards, declaredValuePerCard) | Public, so sánh từ 2 đến maxCompare gói không trùng; giữ thứ tự codes |
| adminGradingPackages(first, beforeId) | Admin có permission, bao gồm draft/hết hạn/future và tiền tệ đã tắt |
| gradingPackageHistory(code, first, beforeId) | Admin có permission, các snapshot sửa đổi cùng actorId/revision/createdAt |
| saveGradingPackage(code, expectedRevision, input) | Admin có permission, trả ok/changed/package/errors |

Trang có `items, hasNextPage, endId`, theo ID giảm dần. first bỏ qua/null dùng pageSize; giá trị gửi phải trong 1–pageSize. beforeId bỏ qua/null là trang đầu; dùng endId làm beforeId trang sau. Đây không phải snapshot nhiều trang cố định. ID cursor là số nguyên dương signed 64-bit; không phải package code.

Compare input: codes là list String req; cards là Int req 1–maxCards; declaredValuePerCard là Decimal opt, null/bỏ qua không cung cấp giá trị khai báo. Nó phải không âm và dùng cùng đơn vị tiền với gói. Không tự diễn giải thiếu giá trị khai báo thành 0.

Kết quả gồm cards, currency, comparedAt và items; mỗi item có package nguyên revision, eligible, eligibilityIssues và listedFeeTotal. Các vấn đề điều kiện là `MINIMUM_CARDS`, `DECLARED_VALUE_REQUIRED`, `DECLARED_VALUE_EXCEEDED`; có bất kỳ vấn đề nào thì listedFeeTotal=null. Eligible chỉ xác nhận các điều kiện số lượng/giá trị được kiểm tra ở guide, không bảo đảm tổ chức grading chấp nhận thẻ.

Khi hợp lệ: `listedFeeTotal.amount = feePerCard × cards + handlingFee`, currency giữ nguyên. Chưa cộng các khoản excludedFees. Một SQL query và một mốc comparedAt đọc tất cả gói; không trộn nhiều revision qua nhiều lần fetch. Gói không tồn tại/không public khiến cả compare trả NOT_FOUND, không lộ bản draft hoặc silently bỏ qua gói. Tiền tệ khác nhau trả GRADING_CURRENCY_MISMATCH, không quy đổi.

## Chuẩn bị và cấp quyền

Giữ nguyên env và dữ liệu, cập nhật source rồi chạy:

```powershell
.\scripts\devctl.cmd init
.\scripts\devctl.cmd up
```

Admin local được bootstrap tạo là superuser nên có quyền theo Django, vẫn tuân theo local-only authentication. Đối với nhân sự khác, operator có thể cấp permission qua Django shell/group; không tự nâng role theo request:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py shell
```

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
operator = User.objects.get(username="grading_operator")
assert operator.role == "ADMIN" and operator.is_active
permission = Permission.objects.get(
    content_type__app_label="grading", codename="manage_service_packages"
)
operator.user_permissions.add(permission)
```

Tên trên là ví dụ, thay bằng account admin đã được tạo và phê duyệt. Module không tạo account hoặc seed giá. Không cấp quyền qua public API.

## Ví dụ API

Dữ liệu dưới đây hoàn toàn minh họa, không phải phí hoặc thời gian thực của tổ chức grading. Thay validFrom/validUntil theo thời điểm công bố thực; ví dụ có cửa sổ 30 ngày và sẽ tự hết hiệu lực theo thời gian.

Admin đăng nhập, gửi mutation cùng CSRF như các module hiện có:

```graphql
mutation {
  saveGradingPackage(code: "example-standard", expectedRevision: 0, input: {
    organization: "Example Grader"
    name: "Standard"
    currency: "USD"
    feePerCard: "12.30"
    handlingFee: "1.10"
    minimumCards: 1
    maximumDeclaredValue: "100.00"
    businessDaysMin: 10
    businessDaysMax: 20
    timelineNote: "Receipt, grading, return preparation. Days start at grader receipt."
    delayNotice: "Check the operator notice before submitting."
    includedFees: "Grading and platform handling."
    excludedFees: "Shipping, insurance, taxes and surcharges."
    sourceNote: "Fictional demonstration values; replace with verified operator data."
    validFrom: "2030-01-01T00:00:00Z"
    validUntil: "2030-01-31T00:00:00Z"
    published: true
  }) {
    ok changed package { code revision published }
    errors { code field message }
  }
}
```

Tạo gói thứ hai với code khác (ví dụ example-priority), toàn bộ input tương ứng; không thay code của gói có sẵn. Để cập nhật gói, đọc adminGradingPackages, giữ code và gửi expectedRevision mới nhất. Để ngừng công bố, gửi full replacement với published=false.

```graphql
query {
  gradingPackages(currency: "USD", first: 10) {
    items {
      code organization name feePerCard handlingFee minimumCards
      businessDaysMin businessDaysMax timelineNote delayNotice
      includedFees excludedFees sourceNote validFrom validUntil revision
    }
    hasNextPage endId
  }
}
```

```graphql
query {
  compareGradingPackages(
    codes: ["example-standard", "example-priority"]
    cards: 3
    declaredValuePerCard: "80.00"
  ) {
    cards currency comparedAt
    items {
      package { code organization name revision timelineNote delayNotice excludedFees }
      eligible eligibilityIssues
      listedFeeTotal { amount currency }
    }
  }
}
```

Nếu các gói đang hiệu lực và đủ điều kiện, gói standard trong ví dụ có tổng phí niêm yết `12.30 × 3 + 1.10 = 38.00 USD`, chưa gồm excludedFees. Không lưu kết quả compare thành quote hoặc submission; thay đổi gói sau đó không giữ giá đã xem.

```graphql
query {
  gradingPackageHistory(code: "example-standard", first: 10) {
    items { id actorId revision snapshot createdAt }
    hasNextPage endId
  }
}
```

## Revision, retry và lưu trữ

Mỗi create/update thực sự tạo một audit snapshot cùng transaction với gói. Update đúng revision nhưng giá trị không đổi trả changed=false, không tạo history. expectedRevision cũ trả CONFLICT ngay cả payload giống; unique code ngăn tạo trùng. Nếu response mất sau commit, đọc adminGradingPackages để đối chiếu current values/revision, không tự gửi expectedRevision mới để ghi đè một quyết định khác. Hai admin tạo cùng code có thể một bên CONFLICT; không silently update.

Snapshot chỉ admin có permission đọc, chứa phiên bản thông tin công bố, actor ID và timestamp, không chứa credential/request headers hoặc consent. Lịch sử quản trị phục vụ truy vết thay đổi gói, không phải activity người dùng. Gói/history giữ đến khi bảo trì xóa vật lý theo quy trình operator; module không có public delete hoặc cleanup tự động. FK actor PROTECT giữ được liên kết audit. Không đưa dữ liệu cá nhân vào trường mô tả/nguồn của gói. ORM trực tiếp ngoài service không có bảo đảm audit/validation của API.

## Lỗi và kết quả chưa chắc chắn

| Mã | Xử lý |
|---|---|
| FEATURE_DISABLED | Operator bật guide nếu phù hợp; không đồng nghĩa bật submission/payment |
| AUTH_REQUIRED | Đăng nhập để quản lý, không cần cho public query |
| AUTH_FORBIDDEN | Cần ADMIN đang hoạt động và permission riêng |
| VALIDATION_INVALID | Sửa field theo giới hạn, tiền tệ, ngày, text hoặc quantity |
| PARAMETER_UNKNOWN / PARAMETER_TYPE / VALIDATION_REQUIRED | Sửa hợp đồng GraphQL trước khi gửi lại |
| NOT_FOUND | Gói không tồn tại/không public hoặc code history không có |
| GRADING_CURRENCY_MISMATCH | Chọn các gói cùng tiền tệ |
| CONFLICT | Code đã tồn tại hoặc revision cũ; đọc lại trước khi quyết định |
| INTERNAL_ERROR | Không trả snapshot nửa chừng; tra request ID và đối chiếu dữ liệu trước retry |

Query lỗi dùng top-level errors với extensions.code; mutation lỗi dùng ok=false, changed=false, package=null và errors. HTTP 200 không đồng nghĩa thành công. Có thể mất response sau commit; API không thể bảo đảm trả lỗi mạng tới client. Các điều kiện MINIMUM_CARDS/DECLARED_VALUE_* nằm trong item kết quả so sánh, không phải severity WARNING hoặc lỗi mutation. Registry chung tại [ERRORS](../ERRORS.md).

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

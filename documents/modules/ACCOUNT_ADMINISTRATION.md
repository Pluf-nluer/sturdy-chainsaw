[🧭 Điều hướng](../../NAVIGATION.md)

# Account administration

Kiểm duyệt hồ sơ định danh F099 có API/permission riêng ở [IDENTITY_REVIEW](IDENTITY_REVIEW.md).

API quản trị riêng cho F098 (tra cứu tài khoản) và F100 (khóa/mở khóa). Không nâng role, cấp permission, đổi password/contact, xác minh danh tính hoặc xóa tài khoản qua các endpoint này. Seller/customer không được tra cứu tài khoản khác bằng API quản trị.

## Quyền và cấu hình

Actor phải có session hợp lệ, active, role ADMIN và permission tương ứng. `is_staff`, role ADMIN riêng lẻ hoặc permission Django `view_user`/`change_user` không thay thế các quyền dưới đây. `POLICY_ACCOUNT_ADMIN_ENABLED` phải true. Permission được kiểm tra lại từ actor trong database; mutation khóa row actor/target trong cùng transaction.

| Permission | Quyền |
|---|---|
| accounts.view_platform_accounts | adminAccounts, adminAccount, accountStatusHistory |
| accounts.view_account_contacts | Cho phép adminAccount trả email/phoneNumber; cần thêm quyền view_platform_accounts |
| accounts.manage_account_status | setAccountActive; chỉ trả summary tối thiểu, không trả contacts |

Admin local do bootstrap tạo là superuser role ADMIN nên có sẵn các quyền trên theo Django. Không cần staff Saleor hoặc app token. Với tài khoản quản trị khác, operator cấp quyền qua Django ORM/group, không qua public API. Ví dụ trong `python manage.py shell` của container API:

```python
from apps.accounts.models import User
from django.contrib.auth.models import Permission
operator = User.objects.get(username="platform_operator")
assert operator.is_active and operator.role == "ADMIN"
operator.user_permissions.add(*Permission.objects.filter(
    content_type__app_label="accounts",
    codename__in=["view_platform_accounts", "manage_account_status"],
))
```

Chỉ cấp `view_account_contacts` khi operator thực sự cần liên hệ riêng tư. Đoạn trên không tạo account hoặc nâng role. Dùng credential Admin fuzzy-pancake; account staff Saleor độc lập.

| Biến môi trường | Kiểu / mức | Default / giới hạn |
|---|---|---|
| POLICY_ACCOUNT_ADMIN_ENABLED | Boolean / def | true; tắt làm các query/mutation trả FEATURE_DISABLED |
| POLICY_ACCOUNT_ADMIN_DEFAULT_PAGE_SIZE | Int / def | 20; 1..max |
| POLICY_ACCOUNT_ADMIN_MAX_PAGE_SIZE | Int / def | 100; tối đa 100 |
| POLICY_ACCOUNT_ADMIN_SEARCH_MAX_LENGTH | Int / def | 150; 1..255 |
| POLICY_ACCOUNT_ADMIN_AUDIT_RETENTION_DAYS | Int / def | 365; 1..3650 ngày |

`backend/config/modules/account_admin.toml` ánh xạ env; server từ chối giới hạn không hợp lệ khi nạp. Client không được thay các giá trị này.

## Tra cứu và phân trang

| API / đối số | Kiểu | Mức | Quy tắc |
|---|---|---|---|
| adminAccounts.first | Int | opt/def | Default page size; 1..max |
| adminAccounts.afterId | ID | opt | ID cuối trang trước; thứ tự id tăng dần |
| adminAccounts.search | String | opt | Tìm username/displayName không phân biệt hoa thường; trim, giới hạn cấu hình; rỗng không lọc |
| adminAccounts.active | Boolean | opt | true/false lọc trạng thái; thiếu/null lấy cả hai |
| adminAccounts.role | String | opt | CUSTOMER, SELLER hoặc ADMIN; thiếu/null không lọc |
| adminAccount.id | ID | req | ID fuzzy-pancake tồn tại; không phải Saleor ID |
| accountStatusHistory.userId | ID | req | Tài khoản cần xem lịch sử, không chọn actor |
| accountStatusHistory.first | Int | opt/def | Default page size; 1..max |
| accountStatusHistory.beforeId | ID | opt | ID sự kiện cuối trang trước; thứ tự id giảm dần |

Query optional nhận null như bỏ qua; ID được cung cấp phải là số nguyên ASCII dương, trong phạm vi signed 64 bit. Trang danh sách trả `accounts`, `hasNextPage`, `endId`; không tính tổng. Trang lịch sử trả `events`, `hasNextPage`, `endId`. Đây là keyset pagination trên dữ liệu hiện tại, không phải snapshot cố định giữa các lần gọi.

Summary trả `id`, `username`, `displayName`, `role`, `isActive`, `revision`, `emailVerified`, `phoneVerified`, `dateJoined`, `updatedAt`. `revision` là phiên bản trạng thái tài khoản, bắt đầu 0; không phải phiên bản mọi thay đổi profile. Danh sách và mutation luôn có `contactsVisible=false`, `email=null`, `phoneNumber=null`. Query chi tiết chỉ trả contacts khi có quyền riêng, với `contactsVisible=true`; contact chưa có vẫn null. Không trả password hash, session, token, địa chỉ, giấy tờ xác thực hoặc Saleor identity.

```graphql
query {
  adminAccounts(first:20,role:"CUSTOMER",active:true) {
    accounts { id username displayName isActive revision }
    hasNextPage endId
  }
  adminAccount(id:"2") { id isActive revision contactsVisible email }
}
```

## Khóa và mở khóa

`setAccountActive` nhận toàn bộ đối số bắt buộc, không cho null:

| Đối số | Kiểu | Quy tắc / ví dụ |
|---|---|---|
| id | ID / req | ID tài khoản fuzzy-pancake, ví dụ "2" |
| active | Boolean / req | false để khóa, true để mở |
| expectedRevision | Int / req | Không âm; lấy từ adminAccount gần nhất |
| reason | String / req | POLICY_VIOLATION, SECURITY_REVIEW, USER_REQUEST hoặc ADMIN_CORRECTION |

```graphql
mutation {
  setAccountActive(id:"2",active:false,expectedRevision:0,reason:"SECURITY_REVIEW") {
    ok changed account { id isActive revision } errors { code field message }
  }
}
```

Chỉ thao tác CUSTOMER/SELLER không có cờ đặc quyền. Self, role ADMIN, staff, superuser và local admin đều trả ACCOUNT_PROTECTED, kể cả actor là superuser. Không cung cấp ngoại lệ để khóa admin cuối cùng; xử lý quản trị đặc quyền cần quy trình operator riêng ngoài API này.

Khi chuyển trạng thái, transaction đổi `is_active`, tăng phiên bản, cập nhật thời gian và tạo AccountStatusEvent. Nếu ghi lịch sử thất bại thì rollback trạng thái. Phiên bản không khớp trả CONFLICT, không thay đổi gì; đọc lại trước khi quyết định retry. Với phiên bản hiện tại và trạng thái đã đúng, trả ok=true, changed=false, không tăng phiên bản hoặc tạo sự kiện. Replay nguyên request với phiên bản cũ sau một lần chuyển trạng thái thành công trả CONFLICT.

Khóa chặn login và session restoration. Hash xác thực Django bao gồm phiên bản sau lần chuyển trạng thái đầu, nên session cũ không khôi phục quyền khi mở khóa lại. Request đã chạy có thể hoàn thành; đây không phải hủy transaction đang thực thi. Session chỉ bị từ chối ở request tiếp theo; không quét/xóa vật lý mọi row session ngay lúc khóa. User chưa từng chuyển trạng thái giữ hash Django cũ để không logout toàn bộ khi nâng cấp. Hash vẫn thay đổi theo password và hỗ trợ SECRET_KEY_FALLBACKS.

Khóa tài khoản không xóa sản phẩm, thu hồi token Saleor độc lập, unpublish toàn bộ catalog, hủy đơn hoặc hoàn tiền. Bình luận công khai cũng yêu cầu author, Store và owner active; mở khóa có thể làm nội dung PUBLISHED hiện lại, còn HIDDEN/DELETED cần thao tác riêng. Store browsing hiện yêu cầu owner active; public catalog Saleor vẫn theo native publication/channel. Tác vụ moderation sản phẩm cần dùng API quản lý sản phẩm riêng. Mở khóa không đổi password, consent, role hoặc verification.

## Lịch sử và retention

Mỗi event chứa id, actorId, targetId, previousActive, active, revision, reason và createdAt. Không lưu free text, IP, email, nội dung request hoặc hoạt động tìm kiếm/xem sản phẩm. Đây là lịch sử quyết định quản trị, không bật module activity collection.

API chỉ trả sự kiện trong retention window. Celery beat gửi task `apps.core.tasks.prune_account_status_history` tới queue cxtra mỗi ngày 03:00 theo timezone Celery mặc định UTC để xóa sự kiện quá hạn. Cần worker và beat hoạt động; khi chúng dừng, việc xóa vật lý bị trễ, dù query vẫn lọc thời hạn. Có thể chạy đồng bộ không cần broker:

```powershell
docker compose --project-directory backend --env-file .env -f backend/compose.yaml exec api python manage.py prune_account_status_history
```

Task vẫn dọn dữ liệu hết hạn khi cờ quản trị bị tắt. Thay retention có thể xóa lịch sử cũ ở lần cleanup kế tiếp; không thể khôi phục qua API. Foreign key PROTECT ngăn xóa actor/target còn lịch sử liên quan. API không hỗ trợ sửa/xóa từng event; operator quản lý backup/retention theo yêu cầu vận hành.

## Lỗi

Query trả lỗi GraphQL với extensions.code; mutation lỗi nghiệp vụ trả ok=false, changed=false, account=null, errors. Mã dùng: AUTH_REQUIRED, AUTH_FORBIDDEN, FEATURE_DISABLED, VALIDATION_REQUIRED, VALIDATION_INVALID, PARAMETER_TYPE, NOT_FOUND, ACCOUNT_PROTECTED, CONFLICT và INTERNAL_ERROR. Không echo lỗi database hoặc PII. CSRF/session áp dụng như [API_GUIDE](../API_GUIDE.md).

Nguồn cơ chế session: [Django authentication](https://docs.djangoproject.com/en/5.2/topics/auth/default/#session-invalidation-on-password-change).

[🧭 Điều hướng](../../NAVIGATION.md)

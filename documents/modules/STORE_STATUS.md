[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Trạng thái bán và khóa gian hàng

Chủ shop chủ động tạm nghỉ/mở bán; admin có quyền riêng khóa/mở khóa gian hàng. Đây là thao tác chính
thức trên local Store, có revision, retry reference và audit cùng transaction. Hai cờ độc lập: admin
mở khóa không đổi lựa chọn tạm nghỉ của owner; owner không bỏ khóa admin khi mở bán.

Thao tác không gọi Saleor, không unpublish native, đổi giá/stock, hủy đơn, thu tiền, gửi thông báo hoặc
ghi activity. Hiệu lực local trong storefront/cart/order được mô tả ở [CART_AVAILABILITY](CART_AVAILABILITY.md).
Đơn đã tạo và quyền xử lý đơn lịch sử tiếp tục theo các luồng riêng, không bị tự hủy bởi trạng thái shop.

## State và revision

Store có statusRevision:Int! bắt đầu 0 cho dữ liệu cũ, độc lập logoRevision và revision của sản phẩm.
Mọi thay đổi cờ bán/khóa qua API tăng statusRevision đúng một và ghi StoreStatusEvent. Không tạo lịch
sử giả cho trạng thái có sẵn trước migration. Chỉnh profile không có thay đổi trạng thái giữ nguyên revision.

| Field của status | Kiểu / mức | Ý nghĩa |
|---|---|---|
| id | ID! / server | Store local của owner hoặc target admin đã được cấp quyền |
| active | Boolean! / server | Lựa chọn bán của chủ shop |
| suspended | Boolean! / server | Khóa độc lập do admin quản lý |
| revision | Int! / server | statusRevision hiện tại, ≥0 |
| locallyAvailable | Boolean! / server | active và không suspended và owner active; không bảo đảm native stock/publication |

Public StoreType thêm statusRevision; trạng thái của store vẫn theo visibility query hiện có. Không
công khai audit, actor, nonce, digest hoặc contact trong storefront. Schema không nhận statusRevision
hoặc suspended trong StoreInput của owner.

## API chính thức

| Mutation / input | Kiểu / mức | Default / null / giới hạn |
|---|---|---|
| setMyStoreAvailability.active | Boolean! / req | Không default/null; true mở bán, false tạm nghỉ |
| setMyStoreAvailability.expectedRevision | Int! / req | ≥0; dùng statusRevision hiện tại |
| setMyStoreAvailability.clientReference | UUID! / req | Client sinh và giữ nguyên khi retry |
| setStoreModerationStatus.storeId | ID! / req | Positive signed-64-bit, chỉ target admin |
| setStoreModerationStatus.suspended | Boolean! / req | Không default/null; true khóa, false bỏ khóa |
| setStoreModerationStatus.reason | String! / req | POLICY_VIOLATION, SECURITY_REVIEW, ADMIN_CORRECTION hoặc APPEAL_ACCEPTED |
| setStoreModerationStatus.expectedRevision | Int! / req | ≥0, cùng statusRevision với owner availability |
| setStoreModerationStatus.clientReference | UUID! / req | Client sinh và giữ nguyên khi retry |

Tất cả input ở bảng là req/không null. ID chỉ ASCII digits, tối đa 19 chữ số và 9223372036854775807;
không nhận URL/username. Reason là allowlist ngữ nghĩa cố định, không phải free-text hoặc preset
tùy chọn. Owner reason do server ghi USER_REQUEST; owner không gửi actorId/storeId/reason/permission.

Mutation trả ok:Boolean!, changed:Boolean!, status nullable và errors:[Issue!]!. Một lệnh mới không
thay đổi cờ hiện tại trả CONFLICT thay vì tạo nonce có thể áp lại trạng thái sau này. Revision stale
trả CONFLICT; client đọc status mới rồi xác nhận ý định trước khi tạo thao tác khác.

```graphql
mutation PauseMyStore($reference: UUID!) {
  setMyStoreAvailability(active: false, expectedRevision: 0, clientReference: $reference) {
    ok
    changed
    status { id active suspended revision locallyAvailable }
    errors { code field message }
  }
}
```

```graphql
mutation SuspendStore($storeId: ID!, $reference: UUID!) {
  setStoreModerationStatus(
    storeId: $storeId
    suspended: true
    reason: "POLICY_VIOLATION"
    expectedRevision: 1
    clientReference: $reference
  ) {
    ok
    status { active suspended revision locallyAvailable }
    errors { code field message }
  }
}
```

Owner cần session active và role SELLER, hoặc là platform catalog admin đang sở hữu store theo quy tắc
profile cũ. Chỉ target store gắn với caller; mutation không tạo store. Admin cần role ADMIN và
stores.manage_store_status, không cần quyền chỉnh catalog. Không tự cấp quyền cho staff đang có.
Admin không khóa/mở khóa store của chính mình; vẫn có thể dùng luồng owner hợp lệ cho lựa chọn bán.

Owner có thể tạm nghỉ khi shop đang suspended, nhưng không được mở bán khi còn suspended. Bỏ khóa
không làm active=true, không re-activate owner hoặc bỏ các guard product. Không sửa logo/profile hay
desiredPublished của sản phẩm khi thao tác trạng thái.

## API tương thích

saveMyStore(input:{isActive:...}) giữ hợp đồng profile cũ, nhưng thay đổi thực tế được ghi source
LEGACY_PROFILE/reason USER_REQUEST, tăng statusRevision và dùng chung ngân sách. Tạo store với
isActive=false ghi transition từ default true trong cùng transaction; nếu lỗi thì cả store/profile/audit
được rollback. Patch không đổi cờ không tạo event. Profile trên store suspended vẫn bị chặn như trước.

setStoreSuspended(id:Int!,suspended:Boolean!) giữ **quyền cũ** role ADMIN + catalog.manage_all_products;
đây là quyền tương thích được giữ rõ ràng, không phải tự cấp stores.manage_store_status. Legacy API
khóa actor/store và ghi LEGACY_ADMIN/reason ADMIN_CORRECTION. Admin tự xử lý store mình bị từ chối.
Staff chỉ có quyền mới dùng canonical API; staff chỉ có quyền catalog cũ không được đọc admin status
history mới nếu chưa được cấp quyền tương ứng.

Legacy setters không có expectedRevision/UUID nên không có bảo đảm CAS/nonce; client mới nên dùng
hai mutation chính thức. Chúng vẫn là set-state theo trạng thái mới nhất, không làm mất cờ khác khi
ghi profile. Source/audit/giới hạn thống nhất ở cả legacy và canonical, không có status write ngầm.

## Lịch sử và quyền đọc

myStoreStatusHistory(first:Int opt,beforeId:ID opt) chỉ đọc own store, kể cả khi suspended hoặc role
không còn SELLER; account vẫn phải active. Không nhận user/store selector. adminStoreStatusHistory
thêm storeId:ID! và yêu cầu quyền mới; không cho self-admin history, owner dùng projection riêng.

History trả status hiện tại, events:[Event!]!, hasNextPage:Boolean! và endId nullable. First bỏ qua/null
dùng catalog default, tối đa catalog max page size ≤100. beforeId bỏ qua/null là trang đầu, nếu có phải
positive signed-64-bit. Events theo ID giảm dần, lọc store/retention trước phân trang.

Event có id, source, reason, previousActive, previousSuspended, active, suspended, revision và createdAt.
Source là OWNER/ADMIN/LEGACY_PROFILE/LEGACY_ADMIN. Chỉ admin projection có actorId. Owner không có
field actorId; cả hai projection không có nonce/digest, nội dung profile, contact hoặc report evidence.
Audit không tự xác minh vi phạm, không liên kết report để tự enforce quyết định.

## Nguyên tử, retry và retention

Các write khóa actor trước Store. Admin không khóa user owner theo thứ tự ngược; profile/availability/
moderation cùng dùng store row lock. State, statusRevision, actor rate bucket và audit commit chung.
Audit lỗi không để lại khóa shop hoặc profile bị sửa một phần. Lock local không phải transaction hoặc
publication lock trên Saleor; kiểm chứng SQLite không thay concurrency PostgreSQL.

Unique(actor,clientReference) dùng chung canonical owner/admin commands. Digest bind source, store,
giá trị, expectedRevision và reason. Retry đúng payload còn hạn trả changed=false cùng **status hiện
tại**, không áp lại pause/suspension cũ sau quyết định mới hơn. Role/quyền/ownership hiện tại vẫn được
kiểm tra. Retry retained đã hoàn tất được đọc khi update gate tắt; payload khác hoặc nonce hết hạn trả
CONFLICT. Sau xóa vật lý không hứa dedup; expectedRevision cũ vẫn chặn áp lại thao tác.

| Config | Kiểu / mức / default | Giới hạn / tác dụng |
|---|---|---|
| POLICY_STORES_STATUS_UPDATES_ENABLED | Boolean / def / true | Cho phép thay đổi cờ thực tế; không tắt guard hiện có hoặc history read |
| POLICY_STORES_STATUS_RETENTION_DAYS | Int / def / 180 | 1..3650 ngày, event/nonce theo createdAt và policy hiện tại |
| POLICY_STORES_STATUS_UPDATES_PER_WINDOW | Int / def / 100 | 1..1000 thay đổi đã commit mỗi actor, chung legacy/canonical |
| POLICY_STORES_STATUS_WINDOW_SECONDS | Int / def / 3600 | 1..86400 giây, cửa sổ cố định |

publicConfig.storeStatus trả updatesEnabled, retentionDays, updatesPerWindow, windowSeconds; không
cấp quyền hoặc cho caller override policy. Gate tắt vẫn cho đọc own/admin history; legacy no-op/profile
không đổi trạng thái không tạo audit. Profile khác tiếp tục theo quyền bình thường.

prune_store_status_history dọn event/nonce hết hạn theo batch 500 kể cả khi update gate tắt. Không đổi
cờ/revision của shop hoặc xóa profile/logo/catalog. Event cascade khi source store được xóa hợp lệ;
retention không phải cam kết giữ mọi dữ liệu sau khi source đã bị xóa. Operator lập lịch cleanup theo
policy môi trường. Migration bảo toàn cờ, profile, owner binding và logo bytes cũ, thêm revision 0 và
không suy ra tác giả/lý do quá khứ.

## Mã lỗi

AUTH_REQUIRED cho session/account không active; AUTH_FORBIDDEN cho role/quyền, self-admin hoặc owner
mở bán khi suspended. NOT_FOUND giữ phạm vi store; VALIDATION_INVALID cho type, ID, UUID, reason,
revision/first; CONFLICT cho stale/no-op/nonce khác payload hoặc quá hạn; RATE_LIMITED yêu cầu chờ
window; FEATURE_DISABLED khi thay đổi bị tắt. GraphQL vẫn dùng PARAMETER_UNKNOWN/PARAMETER_TYPE/
VALIDATION_REQUIRED theo hợp đồng. Không có warning thành công riêng. Lỗi mạng có thể sau commit;
đọc lại hoặc retry đúng nonce/payload, không tự tạo tham chiếu mới.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

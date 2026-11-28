[🧭 Điều hướng](../../NAVIGATION.md)

# 🏪 Seller Onboarding

Hồ sơ được gửi để nhân sự xét duyệt định danh. Gửi hồ sơ không tự cấp quyền seller; approval là quyết định của người có Django permission `stores.review_sellerapplication`. Việc có role ADMIN hoặc isStaff đơn lẻ không thay thế permission; Django superuser có quyền theo cơ chế Django.

| Thuộc tính | Kiểu | Mức | Quy tắc |
|---|---|---|---|
| id | ID | def | Mutation review dùng Int |
| user | OneToOne | def | Chủ session, một hồ sơ/account |
| storeName, legalName | String | req | Không rỗng, tối đa 150 |
| businessRegistration | String | opt | Rỗng, tối đa 100 |
| country | String | opt | Rỗng, tối đa 2 |
| description | String | opt | Rỗng |
| evidenceReference | String | opt | Rỗng, tối đa 255; reference nội bộ, không tự tải URL |
| revision / submissionVersion | Int | def | 1; server quản lý, xem API phiên bản |
| status | Enum | def | PENDING; server quản lý |
| decisionReason | String | def | Rỗng trước xét duyệt |
| reviewedBy, reviewedAt | FK / DateTime | opt | Server gán khi quyết định |
| submittedAt, updatedAt | DateTime | def | Lúc tạo hồ sơ và lần cập nhật |

`submitSellerApplication(input)` yêu cầu CUSTOMER đăng nhập; input bắt buộc storeName/legalName, các field còn lại opt. Tạo PENDING hoặc gửi lại hồ sơ NEEDS_INFO/REJECTED. Gửi lại reset quyết định trước; field opt bỏ qua giữ giá trị trước đó, chuỗi rỗng xóa giá trị. PENDING/APPROVED không nhận submit lại. API không xác minh giấy tờ tự động hoặc coi evidenceReference là bằng chứng đã kiểm tra.

`mySellerApplication` trả hồ sơ của caller hoặc null. `sellerApplications(first?)` chỉ dành cho reviewer, trả PENDING theo thời điểm tạo và id. first nằm trong giới hạn policy pagination.

`reviewSellerApplication(id, decision, reason?)` chấp nhận APPROVED/REJECTED/NEEDS_INFO. Hai kết quả sau cần reason không rỗng; độ dài reason không vượt PROFILE_TEXT_MAX_LENGTH. Không tự review; chỉ xử lý PENDING và applicant CUSTOMER active. Transaction khóa applicant rồi application; approval cập nhật role SELLER cùng transaction. Các quyết định khác giữ CUSTOMER. Record giữ quyết định hiện tại; audit tối thiểu có retention theo SELLER_APPLICATION_HISTORY, không copy declaration cũ.

```mermaid
stateDiagram-v2
    [*] --> PENDING: submit
    PENDING --> NEEDS_INFO: request evidence
    PENDING --> REJECTED: reject
    PENDING --> APPROVED: approve
    NEEDS_INFO --> PENDING: resubmit
    REJECTED --> PENDING: resubmit
```

```graphql
mutation {
  submitSellerApplication(input: {storeName: "Collector Cards", legalName: "Collector Name"}) {
    ok errors { code field message }
  }
}
```

Lỗi: AUTH_REQUIRED, AUTH_FORBIDDEN, VALIDATION_REQUIRED, VALIDATION_INVALID, CONFLICT, NOT_FOUND, RATE_LIMITED. Approval tạo hồ sơ Store local cùng transaction, chỉ lấy storeName làm tên công khai; không sao chép legalName/evidence. Approval không tạo sản phẩm hoặc cấp quyền staff Saleor. Xem [STORES](STORES.md) và [PRODUCT_MANAGEMENT](PRODUCT_MANAGEMENT.md).

## API theo phiên bản và lịch sử

[SELLER_APPLICATION_HISTORY](SELLER_APPLICATION_HISTORY.md) mô tả submitSellerApplicationVersion, reviewSellerApplicationVersion, queue/detail và owner/reviewer history. Hai bộ đếm revision/submissionVersion bảo vệ thao tác mới; legacy setters vẫn ghi audit nhưng không nhận revision/nonce nên không có guard stale-view của API mới.

[🧭 Điều hướng](../../NAVIGATION.md)

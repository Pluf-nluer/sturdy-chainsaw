[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Yêu cầu rút giá mô phỏng

Người đặt giá gửi hồ sơ riêng tư cho một giá đã nhận; admin xét thủ công điều lệ đã chụp và bằng chứng.
Chỉ chạy khi policy simulator bật, môi trường local và DEBUG=true. Đây là thao tác trên giá mô phỏng:
`source=LOCAL_BID_WITHDRAWAL_REVIEW`, `isDemo=true`, `realBidWithdrawn=false`, `realGuaranteeReleased=false`.
Không gọi Saleor mutation, PSP/VNPAY, vận chuyển, thu/hoàn tiền, phạt hoặc gửi thông báo.

## Quyền và vòng đời

Owner của bid được tạo, xem và hủy yêu cầu PENDING của mình. Không nhận requester/user ID từ client.
ADMIN có `auctions.view_demo_bid_withdrawals` xem hồ sơ trong session; ADMIN có
`auctions.review_demo_bid_withdrawals` duyệt APPROVED/REJECTED. Staff hoặc quyền quản lý phiên không
thay thế hai quyền này. Người yêu cầu và chủ nguồn phiên không được tự duyệt, kể cả có quyền admin.

| Trạng thái | Hành động | Kết quả |
|---|---|---|
| Chưa có | Own bid chưa rút, OPEN, startsAt <= now < endsAt | PENDING, revision 1 |
| PENDING | Owner hủy | WITHDRAWN, revision 2; bid vẫn còn hiệu lực |
| PENDING | Admin từ chối | REJECTED, revision 2; bid vẫn còn hiệu lực |
| PENDING | Admin chấp thuận, xác nhận đã kiểm điều lệ, phiên còn OPEN trong cửa sổ | APPROVED, revision 2; chỉ bid được chọn bị rút |
| Terminal | Thao tác mới | Từ chối; retry nonce cũ không tạo thay đổi |

Hủy hồ sơ hoặc từ chối được thực hiện sau khi phiên đóng, trong retention. Chấp thuận sau endsAt,
CLOSED/CANCELLED bị chặn. Không tự đóng hồ sơ khi đọc hoặc khi hết giờ. Một bid có tối đa một yêu cầu
PENDING; sau hủy/từ chối có thể gửi yêu cầu mới nếu còn cửa sổ/quota. Không rút lần nữa bid đã rút.

publicConfig.auctionSimulation cung cấp maxWithdrawalRequests/maxWithdrawalsPerUser/withdrawalTextMaxLength để hướng dẫn client; server kiểm lại mọi lần ghi.

Chấp thuận đánh dấu `withdrawnAt`, tính lại leader từ tất cả bid chưa rút, giảm `activeBidCount` và tăng
session revision trong cùng transaction với quyết định/audit. Không xóa amount, sequence, participant,
nonce hoặc lịch sử. `bidCount` của session và participant là tổng lượt đã nhận, không giảm và không hoàn
quota. Chỉ rút bid được chọn; một bid trước đó của cùng người vẫn có thể dẫn đầu. Nếu không còn bid hợp
lệ, currentDemoAmount/demoLeaderAlias=null, activeBidCount=0; giá mới bắt đầu lại từ startingPrice nhưng
sequence tiếp tục tổng lượt đã nhận. Guarantee amount/status không đổi; không tự release hoặc phạt.

Migration 0004 gán activeBidCount=bidCount cho dữ liệu cũ trước khi áp constraint leader mới, giữ nguyên
leader, tổng lượt và giá cũ. Bid API thêm withdrawn/withdrawnAt; retry bid đã rút trả chính bid có cờ rút,
không hồi sinh. Xem [AUCTION_SIMULATION](AUCTION_SIMULATION.md).

## API và input

Mọi input trong bảng là bắt buộc, không null/default, trừ evidenceReference được nêu riêng.
Mutation cần đăng nhập/session/CSRF; demoAccepted phải true. Field lạ bị GraphQL từ chối.

| API | Input |
|---|---|
| requestMySimulatedBidWithdrawal | bidId:ID!, clientReference:UUID!, expectedSessionRevision:Int!, reason:String!, details:String!, demoAccepted:Boolean! |
| cancelMySimulatedBidWithdrawal | id:UUID!, clientReference:UUID!, expectedRevision:Int!, demoAccepted:Boolean! |
| reviewSimulatedBidWithdrawal | id:UUID!, clientReference:UUID!, expectedRevision:Int!, expectedSessionRevision:Int!, decision:String!, message:String!, policyChecked:Boolean!, demoAccepted:Boolean! |
| mySimulatedBidWithdrawalRequests | sessionId:UUID!, chỉ hồ sơ của mình |
| adminSimulatedBidWithdrawalRequests | sessionId:UUID!, permission view riêng |

reason chỉ INPUT_MISTAKE/ITEM_INFORMATION/OTHER. details/message sau trim phải không rỗng và không
vượt withdrawalTextMaxLength. evidenceReference:UUID optional, null hoặc bỏ qua mặc định không bằng
chứng; chỉ là mã tham chiếu riêng, không nhận URL, không tải tài liệu hay xác minh nguồn bên ngoài.
Không đưa dữ liệu thẻ/ngân hàng thật vào văn bản. decision chỉ APPROVED/REJECTED; APPROVED yêu cầu
policyChecked=true. Assertion này ghi nhận admin tự kiểm điều lệ, không là parser/xác minh pháp lý tự động.

Hồ sơ chụp bid amount/sequence, session revision/leader, termsDigest và withdrawal_rules lúc gửi.
Output gồm id/sessionId/bidId, reason/details/evidenceReference/context, status/revision, decisionMessage,
createdAt/closedAt, demoBidWithdrawn và các cờ nguồn. events lưu status, revision, sessionRevision,
demoLeaderAlias/demoAmount và createdAt; owner không thấy actorId, admin thấy actorId/requesterUserId.
Mutation trả ok/changed/request/errors; danh sách có giới hạn bởi quota retained của session.

```graphql
mutation RequestWithdrawal($bid: ID!, $nonce: UUID!, $revision: Int!) {
  requestMySimulatedBidWithdrawal(
    bidId: $bid clientReference: $nonce expectedSessionRevision: $revision
    reason: "INPUT_MISTAKE" details: "Entered an incorrect amount." demoAccepted: true
  ) {
    ok changed request { id revision status demoBidWithdrawn }
    errors { code field message }
  }
}
```

## Đồng thời, giới hạn và dữ liệu riêng

Creation dùng expectedSessionRevision; review dùng cả revision hồ sơ và phiên. Giá mới hoặc lần duyệt
khác làm quote cũ CONFLICT; client đọc lại, không tự duyệt với revision tăng. Nonce UUID theo actor,
request/review/cancel được ràng buộc action/payload bằng HMAC. Retry chính xác trả changed=false,
khác payload trả CONFLICT; auth/local gate/retention vẫn áp dụng. Audit lỗi rollback cả bid/leader/case.

| Biến môi trường | Mặc định | Giới hạn |
|---|---|---|
| POLICY_AUCTION_SIMULATION_MAX_WITHDRAWAL_REQUESTS | 20 | 1–100 hồ sơ/session, mọi trạng thái retained |
| POLICY_AUCTION_SIMULATION_MAX_WITHDRAWALS_PER_USER | 3 | 1–20/user/session, <= tổng hồ sơ |
| POLICY_AUCTION_SIMULATION_WITHDRAWAL_TEXT_MAX_LENGTH | 2000 | 1–2000 ký tự |

Các giới hạn hồ sơ lấy từ policy hiện hành khi gửi; không hoàn quota sau hủy/từ chối. Operational bid
limits/terms snapshot của session vẫn giữ nguyên. Hồ sơ/audit tồn tại theo expiresAt của session;
`prune_demo_auction_sessions` cascade dữ liệu hết hạn, kể cả PENDING. Gỡ source preview/plan không xóa
lịch sử session đang retention; review giảm bid demo không cần native source còn public. Không công khai
hồ sơ hay bằng chứng qua preview API.

Lỗi riêng: AUCTION_WITHDRAWAL_STATE (state/window/bid không cho phép), AUCTION_WITHDRAWAL_LIMIT
(quota), AUCTION_WITHDRAWAL_POLICY (thiếu xác nhận kiểm điều lệ). Lỗi chung AUTH_REQUIRED/FORBIDDEN,
NOT_FOUND, CONFLICT, VALIDATION_INVALID, FEATURE_DISABLED, AUCTION_PLAN_ACK_REQUIRED và
AUCTION_SIMULATION_EXPIRED giữ nguyên ý nghĩa. SQLite/mocked native tests chưa xác nhận PostgreSQL
lock races hoặc một quy trình rút giá/hoàn tiền thật.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

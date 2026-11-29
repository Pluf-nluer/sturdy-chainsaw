[Navigation](../../NAVIGATION.md)

# Sổ giao dịch, nghĩa vụ và đối soát credit

Các API này đọc ví credit fuzcake của tài khoản đang đăng nhập. Seller và Admin cũng có ví Customer riêng; role Admin không mở ví của người khác qua đường owner. Credit là dữ liệu thử nghiệm VND, không đổi ra tiền thật. Nạp dùng [FUZCAKE_WALLET](FUZCAKE_WALLET.md), thanh toán dùng [WALLET_ORDER_PAYMENTS](WALLET_ORDER_PAYMENTS.md), bảo đảm và SCO dùng [MARKETPLACE_AUCTIONS](MARKETPLACE_AUCTIONS.md).

GET không tạo entry, consent, receipt, activity hoặc notification; không gọi Saleor, chuyển tiền, tự hoàn khoản giữ hay sửa sai lệch. Backend khóa danh tính hiện hành rồi Wallet, cùng thứ tự với các writer. Các SELECT trong một request được bảo vệ bởi khóa Wallet; chúng không là snapshot toàn bộ marketplace hoặc chứng nhận trạng thái ngân hàng/native.

## Đường truy cập và tham số

Tiền tố là `/api/fuzcake/wallet/`. Mọi response riêng tư dùng Cache-Control private/no-store và có ownerScope của ví hiện tại. Không nhận user, wallet, role hoặc native order ID để chọn tài khoản. Mọi query parameter phải thuộc bảng và chỉ xuất hiện một lần; chuỗi trống, `null` dạng chuỗi hoặc tên không hỗ trợ bị từ chối.

| Đường GET | Tham số tùy chọn | Kết quả |
|---|---|---|
| `transactions/` | first, cursor, kind | items, totalCount, hasNextPage, nextCursor. |
| `transactions/<entryId>/` | Không | Một giao dịch thuộc chính ví. |
| `obligations/` | first, cursor, kind, side, status | Danh sách nghĩa vụ và metadata phân trang. |
| `obligations/<kind>/<id>/` | first, cursor, side | obligation và events có items/totalCount/hasNextPage/nextCursor riêng. |
| `reconciliation/` | Không | Số dư, tổng sổ, tổng nghĩa vụ, sai lệch và kết luận local. |

| Trường | Kiểu, mặc định và giới hạn |
|---|---|
| first | Số nguyên dương dạng chữ số ASCII; bỏ qua dùng FUZCAKE_WALLET_STATEMENT_PAGE_SIZE. Không vượt giá trị cấu hình. |
| cursor | Chuỗi ký số do server trả, 1..2048 ký tự. Bỏ qua bắt đầu trang đầu. Bind ownerScope, endpoint, nguồn chi tiết và toàn bộ bộ lọc. Không tự tạo hoặc dùng lại khi đổi tài khoản/bộ lọc. |
| entryId/id | ID nguyên local của entry/payment/hold tương ứng; không phải UUID offer hoặc native ID. ID không thuộc ví trả NOT_FOUND. |
| kind của transactions | OPENING_CREDIT, TOPUP, ORDER_DEBIT, ORDER_CREDIT, AUCTION_COMPENSATION_DEBIT, AUCTION_COMPENSATION_CREDIT, UNCLASSIFIED; bỏ qua đọc tất cả. |
| kind của obligations | ORDER mặc định hoặc AUCTION. Trong URL chi tiết là bắt buộc. |
| side | BUYER mặc định hoặc SELLER. AUCTION chỉ nhận BUYER: đây là phần giữ trong ví bidder. SELLER đọc các payment có ví nhận lịch sử là chính ví của mình. |
| status | Với ORDER: RESERVED, HELD, VOIDED, REFUNDED, RELEASED. Với AUCTION: HELD khi amount lớn hơn 0, RELEASED khi bằng 0. Bỏ qua đọc tất cả. |

Mới nhất theo ID trước; count tính trên toàn bộ scope/bộ lọc trước cursor, không là số dòng của trang. Metadata cuối trang không đồng nghĩa dữ liệu bị khóa qua nhiều request; có giao dịch mới thì count có thể đổi. Cursor trang chi tiết không được dùng cho nghĩa vụ khác. Tiền là chuỗi Decimal VND, có dấu đối với entry; không dùng float.

Ví dụ: `GET /api/fuzcake/wallet/obligations/?kind=AUCTION&status=HELD&first=20` giải thích khoản đang giữ cho đấu giá. Dùng id trả về với `GET /api/fuzcake/wallet/obligations/AUCTION/12/` để đọc các lần thay đổi. Không dùng `first=0`, `side=SELLER` với AUCTION hoặc cursor từ ví khác.

## Giao dịch và nguồn

Mỗi entry có id/reference/amount/currency/createdAt/kind/topup/source. Chỉ TOPUP trả topup với snapshot biên nhận đã lưu. source là null cho opening hoặc entry chưa phân loại; với nguồn hợp lệ chỉ trả các tham chiếu local thuộc nghĩa vụ của ví.

| Loại | Ý nghĩa và source |
|---|---|
| OPENING_CREDIT | Entry không có binding nghiệp vụ, reference canonical chính xác opening-credit, tiền không âm; không suy từ mọi entry dương. |
| TOPUP | Quan hệ WalletTopup COMPLETED cùng ví và đúng amount; source.type=TOPUP cùng reference UUID. |
| ORDER_DEBIT / ORDER_CREDIT | Quan hệ payment RELEASED đúng ví buyer/seller và đúng amount. Credit Seller trừ phí platform đã có ledger. source.type=ORDER, paymentId/orderId; auctionId/offerId/offerKind nếu đơn có binding đấu giá. |
| AUCTION_COMPENSATION_DEBIT / AUCTION_COMPENSATION_CREDIT | Quan hệ quyết định COMPENSATE đúng bên, đúng amount; source.type=AUCTION cùng auctionId/offerId/offerKind/decisionId. Không trả nội dung evidence hoặc lý do riêng tư của quyết định. |
| UNCLASSIFIED | Entry không có nguồn được chứng minh, binding nhiều nguồn hoặc binding/amount/chủ ví không khớp. Không đổi nhãn thành opening/topup/payment để che thiếu chứng cứ. |

Không phân loại bằng tiền tố wallet-order hoặc auction-review. Một reference trông giống payment nhưng thiếu quan hệ vẫn là UNCLASSIFIED. Đường GET ví gốc tiếp tục có transactions/nextBefore và giới hạn 50 dòng để tương thích; entry được phân loại bằng cùng logic, thêm id/source. Mở chi tiết từng nghĩa vụ dùng API này; không suy quyền điều khiển đơn hoặc gian hàng từ quyền xem lịch sử tiền.

## Khoản giữ và lịch sử xử lý

ORDER trả id/kind/side/status/amount/heldAmount/currency/orderId, liên kết auction/offer nếu có, revision, releaseReviewRequired và createdAt/updatedAt/completedAt. completedAt là null khi chưa kết thúc. platformFee/sellerAmount thể hiện khoản phí và phần Seller theo đơn; platformFeeCollected chỉ true khi có ledger thu phí. RESERVED/HELD giữ amount trong ví buyer; SELLER có heldAmount=0 vì khoản đó chưa vào ví Seller. VOIDED/REFUNDED/RELEASED có heldAmount=0. Event chỉ trả id/revision/status/kind/createdAt, không trả số dư kiểm toán của bên khác hoặc actor riêng tư.

AUCTION trả id/kind/side/status/amount/heldAmount/currency/auctionId/auctionStatus/creditPolicy, createdAt/updatedAt của event đầu/cuối hoặc null nếu thiếu, cùng offerId/offerKind/offerStatus nếu có offer của chính bidder. releaseReviewRequired phản ánh cờ review/dispute của offer. Event trả id/previousAmount/amount/createdAt của phần giữ này, không trả aggregate walletHeld. Amount bằng 0 giữ lịch sử giải tỏa; không xóa nghĩa vụ để làm số dư trông khớp.

Khi khoản bảo đảm chuyển sang đơn, phần giữ của auction giảm và payment tăng trong cùng giao dịch. Với hạn mức dư và native UNKNOWN, phần dư vẫn ở auction còn tiền đơn ở RESERVED; tổng đối soát cộng cả hai, không tính nguyên hạn mức cũ lần nữa. GET không gọi native reconcile hoặc kết luận UNKNOWN thất bại. Hoàn đơn chưa giải ngân giải tỏa phần giữ và có event REFUNDED; không cộng một entry dương lần hai vì balance chưa bị trừ. Xem hợp đồng thanh toán để thực hiện hủy/hoàn/giải ngân đúng quyền và căn cứ.

## Đối soát local

reconciliation trả status MATCHED hoặc REVIEW_REQUIRED, issues, currency=VND, testCredit=true, nativeVerified=false và observedAt. Các trường tiền balance/ledgerBalance/balanceDifference, heldBalance/obligationHeldBalance/heldDifference, orderHeldBalance/auctionHeldBalance đều là chuỗi Decimal. Có transactionCount/unclassifiedCount và activeOrderCount/activeAuctionCount.

- ledgerBalance là tổng toàn bộ WalletEntry, không chỉ trang đang xem. balanceDifference bằng balance trừ tổng sổ.
- orderHeldBalance là tổng payment của ví buyer ở RESERVED/HELD; auctionHeldBalance là tổng AuctionCreditHold dương của ví. heldDifference bằng heldBalance trừ hai tổng này.
- BALANCE_MISMATCH, HELD_MISMATCH hoặc UNCLASSIFIED_ENTRIES yêu cầu đối chiếu nguồn/binding và bản backup tương ứng. Không tự cộng bù, sửa balance hoặc giải phóng khoản UNKNOWN.

MATCHED chỉ có nghĩa các phép đối chiếu local trên khớp và entry có nguồn hợp lệ. Nó không xác nhận stock, việc giao hàng, native payment hoặc tiền thật. Không dựa vào kết quả này để bỏ consent, dispute latch hoặc điều kiện giải ngân. Phép tính đọc toàn bộ sổ/nghĩa vụ của một ví; chi phí tăng theo lịch sử, không dựa vào trang đầu để giảm sai lệch giả.

Operator có thể chạy `python manage.py check_fuzcake_wallets --batch-size 50 --after-id 0` từ backend đã cấu hình. Command chỉ đọc từng batch, khóa User rồi Wallet; không seed, sửa hoặc gọi provider. JSON chỉ có scanned/matched/reviewRequired/hasNextPage/nextAfterId/source/nativeVerified. Dùng nextAfterId làm --after-id cho batch tiếp; một ví lệch không làm bỏ qua các ví khác. batch-size 1..100, mặc định theo page size; after-id 0..2^63-1. Không có ví tiếp thì nextAfterId=null. Đây là quyền operator có môi trường backend, không phải Admin bypass qua HTTP. Command vẫn đọc được khi profile tắt để phục vụ đối soát dữ liệu đã có; HTTP giữ gate fuzcake.

## Cấu hình, lỗi và nâng cấp

FUZCAKE_WALLET_STATEMENT_PAGE_SIZE mặc định 50, từ 1 đến 100, khai báo ở hai template. Backend từ chối cấu hình sai lúc nạp. Setup chỉ áp giá trị profile được khai báo, giữ override runtime khi bỏ qua và từ chối giá trị sai trước thay file; thay page size cần backend nạp lại cấu hình. Không sửa env thật hoặc chạy setup chỉ để xem sổ.

Tắt top-up/checkout mới không chặn đọc nghĩa vụ cũ khi profile còn bật. FUZCAKE_ENABLED=false chặn HTTP ví; identity/session/active được kiểm lại theo backend chung. AUTH_REQUIRED trả 401, NOT_FOUND 404, VALIDATION_INVALID 400. Phương thức ghi trả 405. POST nạp vẫn có CSRF và walletScope theo hợp đồng riêng; GET statement không cấp capability ghi.

Cập nhật source, cấu hình bổ sung và khởi động process cùng phiên bản. Không có migration hoặc backfill tài chính, không dựng event quá khứ hoặc đổi tên reference cũ. Giữ database/activity/media theo [DATABASE_GUIDE](../DATABASE_GUIDE.md). Giao diện và provider khác tích hợp những API này theo scope riêng; các route đọc credit không thực hiện thanh toán nhiều shop, hoàn một phần, đổi/trả sau giải ngân hoặc đổi credit ra tiền thật.

[Navigation](../../NAVIGATION.md)

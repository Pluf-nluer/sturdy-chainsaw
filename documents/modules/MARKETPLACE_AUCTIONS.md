[Navigation](../../NAVIGATION.md)

# Đấu giá marketplace và Second Chance Offer

## Phạm vi và thẩm quyền

Backend fuzzy-pancake quản lý phiên, chủ gian hàng, thứ tự bid, đồng thuận, offer, tranh chấp và sổ credit. fuzcake là profile dựng sẵn sử dụng credit thử nghiệm VND. Saleor giữ catalog, warehouse, stock, checkout và order native. Các hoạt động marketplace đi qua backend có quyền theo Store, không chuyển quyền seller sang tài khoản staff Saleor.

Có hai đường thanh toán độc lập. `SIMULATED` giữ hợp đồng xác nhận mô phỏng, không giữ hàng hoặc ghi thu credit. `PARTICIPATION`, `BID_TOTAL` và `PREFUNDED_LIMIT` sử dụng ví fuzcake và giữ một sản phẩm native trước khi công bố. Credit thử nghiệm không là tiền ngân hàng. Các đường này không gọi PSP, tạo native payment hoặc đặt `isPaid=true`.

Phiên dùng một ManagedProduct và biến thể đã được backend liên kết. Không nhận variant, channel, checkout hoặc ví đích từ browser để mở rộng quyền. Một sản phẩm chỉ có một phiên còn hoạt động. Giá, phí, điều khoản, thời gian, nguồn tiền và policy của phiên đã công bố được giữ nguyên.

## Chính sách credit

| Giá trị | Khoản giữ khi tham gia | Khi bị vượt giá | Khi thắng hoặc nhận SCO |
|---|---|---|---|
| PARTICIPATION | guaranteeAmount, có thể bằng 0 nếu công bố như vậy | Giữ tới lúc đóng phiên | Khoản bảo đảm được cấn vào nghĩa vụ thanh toán |
| BID_TOTAL | Bid hiện tại cộng buyerFee | Giải tỏa khoản của người không còn dẫn đầu | Chuyển đúng tổng phải trả sang nghĩa vụ đơn |
| PREFUNDED_LIMIT | Hạn mức Buyer chủ động đăng ký, gồm phí | Hạn mức vẫn dành riêng cho phiên tới khi kết thúc | Chỉ chuyển tổng phải trả, giải tỏa phần dư sau khi đã biết kết quả native |

Số dư khả dụng bằng balance trừ heldBalance. AuctionCreditHold xác định phần giữ của từng phiên trong tổng đó. Tăng bid hoặc hạn mức chỉ điều chỉnh chênh lệch. Khoản đã giữ cho một phiên không được tiêu cho phiên hoặc đơn khác. Người không thắng được giải tỏa khi đóng phiên. SCO chưa chấp nhận không tạo nghĩa vụ trả tiền hoặc khoản phạt.

Policy credit `2.0.0` công bố phí của Buyer thuộc nền tảng. Phí này nằm trong giá native của dòng đấu giá và được tách khi quyết toán. `compensationLimit` mặc định 0, là trần credit có thể bồi thường cho Seller sau rà soát có bằng chứng. Với PARTICIPATION, trần không vượt guaranteeAmount. Hai policy còn lại yêu cầu trần không vượt startingPrice cộng buyerFee. Không tự thu toàn bộ khoản giữ hoặc dùng timeout làm quyết định vi phạm.

## Công bố và giữ hàng

Seller gọi `publishCreditMarketplaceAuction` với quyền sở hữu hiện hành, revision sản phẩm và đồng thuận điều khoản. Seller phải có persona và ví credit hợp lệ. Sản phẩm phải đồng bộ READY, có variant, được công bố native, thuộc shop đang hoạt động và dùng VND. Tài khoản có quyền Admin catalog vẫn chỉ công bố phiên cho shop của chính mình.

Backend commit intent RESERVING cùng tham chiếu native trước gửi RESERVE. Bộ mở rộng `fuzzy_saleor` dùng CheckoutCreate và Reservation của Saleor pin, giữ đúng một đơn vị của variant theo dõi tồn kho. Không nhận preorder. Sau khi xác nhận đúng checkout, variant, channel và lượng giữ, backend mới chuyển phiên OPEN và gửi thông báo công bố. Phiên chưa xác nhận giữ hàng không nằm trong danh sách công khai.

Native reservation tồn tại tới khi nghĩa vụ được giải quyết. Nó không bị tác vụ dọn checkout theo thời gian xóa mất. Lệnh RELEASE để lại một checkout rỗng có marker, kể cả khi lệnh reserve chưa đến, nhằm chặn lệnh cũ khôi phục khoản giữ đã hủy. Bộ mở rộng chỉ thay cấu hình và bề mặt native cần thiết, không sửa source upstream hoặc đưa bảng marketplace vào Saleor.

Kết quả SUBMITTING hoặc UNKNOWN giữ tham chiếu để đối chiếu. `reconcileMarketplaceInventory` đọc native và cập nhật kết quả, không gửi reserve lần hai. Owner có thể dùng `cancel=true` cho intent chưa công bố. Hủy chỉ hoàn tất khi đã có xác nhận native. Cùng lệnh hủy có thể gửi lại. Timeout hoặc không thấy checkout không tự chứng minh đã giải tỏa.

Sản phẩm có nghĩa vụ credit đang mở bị chặn sửa và xóa qua cả đường Seller và Admin. Sau khi chuyển thành đơn, xóa sản phẩm còn bị chặn tới khi khoản credit của đơn đã được giải quyết, để giữ bằng chứng native cho hoàn tiền hoặc quyết toán. Thay bid không giữ thêm sản phẩm. Trong SCO, lượng giữ vẫn thuộc cùng phiên. Khi chuyển thành order, native reservation được thay bằng allocation, không giữ cả hai. Hủy hoặc hoàn đơn không tự tăng quantity trong backend.

## Dữ liệu công bố

| Thuộc tính | Kiểu, bắt buộc và mặc định | Giới hạn, null và quyền | Ví dụ |
|---|---|---|---|
| productId | UUID, req | ManagedProduct của actor | ID sản phẩm đang quản lý |
| expectedRevision | Int, req | Khớp revision sản phẩm | 3 |
| creditPolicy | Enum, req | Ba policy credit trong bảng trên | BID_TOTAL |
| input.title, terms | String, req | 1–250 và 1–10.000 ký tự sau trim | Điều kiện của phiên |
| input.currency | String, req | VND cho credit | VND |
| input.startingPrice, bidIncrement | Decimal string, req | Dương, nguyên VND, tối đa 99.999.999.999.999 | 100000, 10000 |
| input.buyerFee, guaranteeAmount | Decimal string, req | Không âm, cùng currency và giới hạn giá | 5000, 20000 |
| input.startsAt, endsAt | ISO datetime, req | Có timezone, end sau start và sau lúc công bố, trong MARKETPLACE_AUCTION_MAX_DAYS | 2027-01-01T12:00:00Z |
| input.paymentHours | Int, req | 1–168 | 24 |
| compensationLimit | Decimal string, opt, def 0 | Nguyên, không âm, trong trần policy, null không hợp lệ | 10000 |
| clientReference | UUID, req | Nonce của actor, cùng nội dung khi gửi lại | UUID do client tạo |
| acceptedTerms | Boolean, req | Phải true | true |

Bỏ qua compensationLimit dùng mặc định 0. Chuỗi rỗng hoặc null không có nghĩa là 0. Thời gian và giới hạn của phiên được đóng băng, không lấy cấu hình mới để đổi nghĩa vụ cũ. `ok=true` ở mutation công bố xác nhận đã nhận intent, phải đọc thêm state. HELD chứng minh giữ hàng đã xác nhận, UNKNOWN yêu cầu đối chiếu.

Projection công khai chứa title, product snapshot, currency, terms, policyVersion, paymentMode, các mức giá/phí/bảo đảm, compensationLimit, thời gian, trạng thái và revision. `inventoryReserved` phản ánh trạng thái giữ đã biết, không là truy vấn kho mới tại thời điểm render. `realFundsHeld=false` vì nguồn tiền là credit thử nghiệm. BiddingOpen còn phụ thuộc giờ server, trạng thái shop/account và cổng module.

myCredit là phần riêng của tài khoản đang đọc, null khi khách chưa đăng nhập hoặc chưa có ví. auctionHeld, orderHeld và heldTotal là số nguyên VND dạng chuỗi, phân biệt bảo đảm còn giữ với khoản đã chuyển vào order. orderId là ID local để phục hồi, kèm placementState/paymentState. Query đọc các khoản này trong cùng snapshot database, không lộ số dư hoặc khoản giữ của bidder khác.

## Đặt giá và SCO

`actOnMarketplaceAuction` luôn nhận id, expectedRevision và clientReference. Với credit, `simulationAccepted` có thể false. BID và REGISTER_LIMIT yêu cầu termsAccepted, guaranteeAccepted cùng creditTermsDigest của phiên qua termsDigest. Thiếu digest bị từ chối. Digest khác bản đã công bố trả CONFLICT trước khi giữ tiền. Số tiền được chuẩn hóa trước tính digest, tránh khác biệt biểu diễn số nguyên và số có phần thập phân bằng 0.

BID kiểm mức tối thiểu, bước giá, thời gian và người mua không phải chủ phiên. REGISTER_LIMIT chỉ áp dụng PREFUNDED_LIMIT, không tự tăng hạn mức khi bid vượt trần. Các action cấp nghĩa vụ mới kiểm lại native reservation trước thay đổi tiền. Thiếu credit trả số thiếu trong params của lỗi WALLET_INSUFFICIENT_FUNDS, không chấp nhận bid hoặc số dư âm.

Worker đóng phiên theo giờ server. Bid hợp lệ cao nhất thắng, thứ tự ID xử lý mức bằng nhau trong dữ liệu đã có. Người thắng nhận PAYMENT_DUE cùng amount, fee, total và expiresAt. Hết hạn thanh toán chỉ ghi paymentReviewRequired. Offer còn giữ tiền nếu chưa có quyết định hoặc kết quả native chưa rõ.

Sau quyết định thất bại, Seller chủ động INVITE_SCO cho người đủ điều kiện có bid cao tiếp theo, loại người đã có offer. Người nhận đọc amount, fee, hạn và scoTermsDigest riêng. ACCEPT_SCO yêu cầu đồng thuận, digest đúng offer và giữ được credit mới. DECLINE_SCO hoặc hết hạn lời mời đưa phiên về SCO_READY, không ghi vi phạm hoặc thu tiền người chưa chấp nhận. Seller quyết định gửi tiếp hoặc CLOSE_UNSOLD. OPEN chưa có bid cũng có thể CLOSE_UNSOLD, giải tỏa hạn mức đã đăng ký rồi yêu cầu giải phóng native stock.

SCO dùng giá bid của người nhận, không dùng giá thắng của người trước. Khi mọi người đủ điều kiện đã được xử lý, phiên UNSOLD và native stock được giải phóng theo intent. Không tự gửi SCO sau khi đã tạo order hoặc sau hoàn tiền của order. Những trường hợp đó sử dụng vòng đời đơn và việc bán lại có công bố mới.

## Checkout và thanh toán offer

Buyer lấy checkoutTermsDigest của offer PAYMENT_DUE, rồi gọi prepareMarketplaceCheckout với offerId, revision phiên, nonce và acceptedTerms=true. Backend lưu đồng thuận trước lệnh sửa giá absolute tại native. Giá gross phải đúng amount cộng fee, một variant và quantity=1. Giá tính thuế khác tổng đã chấp thuận bị chặn để đối chiếu.

Checkout này tách khỏi giỏ thường. Các query/mutation checkout hiện có nhận thêm auctionOfferId tùy chọn. Khi bỏ qua, chúng tiếp tục dùng CartLink thường. Khi có, backend chỉ mở capability của offer thuộc Buyer, không nhận native checkout ID từ client. Cách chọn email, địa chỉ riêng, delivery quote và điều kiện vận chuyển Seller giữ hợp đồng checkout hiện hành. Đồng thuận giao hàng được lưu riêng theo checkout.

Khi đổi người nhận sang SCO, native checkout xóa email, địa chỉ và delivery của người trước. Mỗi lệnh cập nhật còn ràng buộc offer đang dùng checkout. Người trước không thể đọc checkout của người sau hoặc dùng lệnh đến muộn để sửa thông tin đó.

Buyer gửi placeMyWalletOrder cùng auctionOfferId, tổng và timestamp native hiện hành, walletScope, walletTermsDigest và điều khoản mua đã chấp nhận. Backend chuyển phần bảo đảm của phiên sang WalletOrderPayment trong cùng durable intent với OrderPlacement. Credit dư vẫn được giữ khi kết quả native chưa rõ. Giao dịch phải commit trước native orderCreateFromCheckout.

| Kết quả | Credit và hàng | Cách tiếp tục |
|---|---|---|
| SUBMITTING hoặc UNKNOWN | Giữ tổng nghĩa vụ và phần dư cần bảo toàn, chưa giải phóng stock | Reconcile cùng clientReference, không gửi create mới |
| REJECTED đã phân loại | Void khoản giữ của đơn, khôi phục đúng bảo đảm trước đó | Có thể sửa lỗi và gửi intent mới khi offer còn hợp lệ |
| CREATED, proof thiếu hoặc cần review | Giữ tiền và binding, không suy đã đủ điều kiện quyết toán | Refresh/proof read của đơn |
| CREATED với proof đúng | Offer và phiên ORDERED, stock CONVERTED, bảo đảm dư được giải tỏa | Vòng đời wallet order |

Offer ORDERED không là xác nhận native paid. Credit của đơn tiếp tục được giữ tới điều kiện nhận hàng hoặc giải ngân theo hợp đồng ví. Khi quyết toán, debit Buyer bằng credit Seller cộng phí nền tảng. Phí có ledger riêng gắn payment và tài khoản credit của nền tảng. Tài khoản cá nhân Admin không nhận khoản phí này. Hủy native đã có quyết định và đồng thuận đúng cho phép hoàn toàn bộ khoản giữ, không thu phí chưa quyết toán. Order có giá hoặc trạng thái khác dự kiến vẫn giữ khoản RESERVED. Với native order chưa thu tiền, chưa bàn giao và có đúng binding, Buyer/Seller có thể đồng thuận hủy qua quy trình chuẩn. Sau xác nhận CANCELED, hoàn khoản credit gốc và giải tỏa cả phần hạn mức dư, đóng phiên UNSOLD. Không giải ngân giá chưa được Buyer chấp thuận. Xem [wallet orders](WALLET_ORDER_PAYMENTS.md).

Giá chuẩn bị có trạng thái SUBMITTING, UNKNOWN, READY, CONSUMED hoặc NEEDS_CONSENT. Reconcile giá chỉ đọc native, kiểm cả context người nhận và giá. Đổi hạn trả qua quyết định RESUME làm mất hiệu lực xác nhận cũ, Buyer phải chấp thuận lại. Một request mất phản hồi không được thay nonce để bỏ qua binding đơn đang chờ.

## Tranh chấp, bằng chứng và quyết định

Buyer gửi DISPUTE_PAYMENT với offerId và reason thuộc ITEM_MISMATCH, SELLER_ISSUE, AUCTION_ISSUE, PAYMENT_ISSUE hoặc OTHER. Thao tác giữ nguyên tiền, mở chốt rà soát và thông báo riêng cho hai bên. Shop tạm nghỉ không chặn khiếu nại nghĩa vụ đã có. Nếu order intent đang chờ, chốt này cũng dừng giải ngân wallet sau khi tìm lại order.

`submitMarketplaceOfferEvidence` nhận offerId, clientReference và statement. Buyer và Seller chỉ gửi lời khai của mình. Admin có quyền review có thể ghi quan sát của chính mình. Không tạo lời khai hoặc consent thay người khác. Buyer/Seller đọc lời khai của mình qua marketplaceOfferReview, reviewer có quyền đọc hồ sơ đầy đủ. Nội dung không lộ trong danh sách auction công khai.

| Thuộc tính | Kiểu và yêu cầu | Giới hạn và quyền | Ví dụ |
|---|---|---|---|
| statement | String, req | 10 tới evidenceMaxLength, mỗi actor tối đa evidenceMaxCount trong một offer | Mô tả căn cứ cần xem xét |
| offerId | UUID, req | Đúng offer và scope actor | ID offer của Buyer |
| evidenceIds | List ID, req khi quyết định | Không rỗng, tối đa 100 ID có trong đúng offer | Danh sách ID đã đọc |
| action | String, req | RELEASE, RESUME hoặc COMPENSATE | RELEASE |
| expectedRevision | Int, req | Revision phiên hiện hành | 8 |
| reason | String, req | 10 tới reviewReasonMaxLength | Căn cứ quyết định |
| verified | Boolean, req | Phải true, do reviewer xác nhận | true |
| compensationAmount | Decimal string, opt, def 0 | Chỉ COMPENSATE nhận số dương, không vượt trần đã consent hoặc khoản đang giữ | 10000 |
| clientReference | UUID, req | Replay phải cùng nội dung | UUID của reviewer |

reviewMarketplaceOffer yêu cầu ADMIN cùng auctions.review_credit_offer. COMPENSATE cần thêm auctions.charge_auction_compensation. Buyer hoặc chủ phiên không tự duyệt. Quyết định lưu actor, lý do, các evidence ID, revision, nonce và ledger trong cùng transaction.

RELEASE giải tỏa bảo đảm và mở SCO_READY. RESUME giữ bảo đảm, xóa chốt tranh chấp và cấp hạn trả mới, yêu cầu consent mới. COMPENSATE chỉ debit phần có căn cứ trong trần, credit đối ứng Seller và giải tỏa phần còn lại. Timeout không tự gọi COMPENSATE. Cùng nonce và nội dung chỉ đọc lại kết quả.

Không quyết định giải tỏa hoặc bồi thường khi order intent hoặc lệnh chuẩn bị giá chưa có kết quả. Nếu order đã được chứng minh, RELEASE/COMPENSATE không thay quy trình hủy/hoàn của đơn. Rà soát RESUME có thể đóng tranh chấp đã chuyển sang order, nhưng không ký nhận hàng hoặc tự bật lại giải ngân tự động đã bị dừng. Các điều kiện native, đồng thuận và giao hàng của wallet vẫn được kiểm.

Endpoint releaseReviewedMarketplaceOffer giữ cho hồ sơ credit policy 1.0.0 có trước đường công bố native. Hồ sơ mới dùng reviewMarketplaceOffer có evidence. Nâng cấp không tự biến record cũ thành phiên đã giữ native stock hoặc tạo consent trong quá khứ.

## Quản lý kho có quyền

marketplaceProductInventory nhận productId, warehouseId tùy chọn, kind AUCTION/CHECKOUT/ORDER tùy chọn và cursor before. createdFrom/createdUntil lọc thời điểm tạo nguồn, expiresBefore lọc thời hạn reservation native. Datetime cần timezone và khoảng ngày đúng thứ tự. Product/SKU được chọn từ danh sách quản lý sản phẩm có quyền. Seller chỉ đọc product của shop mình, Admin cần catalog.manage_all_products cho phạm vi toàn nền tảng.

Kết quả trả từng warehouse với onHand, allocated, reserved, available và observedAt. Công thức available dùng native quantity trừ allocation và reservation còn hiệu lực, không cộng trùng nguồn kho qua channel. Variant không theo dõi kho hoặc preorder có available=null. Đây là quan sát có thời điểm, không là khóa giá/kho cho lệnh sau.

sources chứa khoản giữ và allocation thực, quantity, warehouse, trạng thái, mốc tạo/hạn và ID nguồn local khi đã có binding có quyền. Native checkout/order capability không được trả ra client. totalCount đếm toàn phạm vi đã lọc trước phân trang, tối đa 50 nguồn mỗi trang. Không suy nguồn chưa mapping là order của Seller hiện tại.

marketplaceInventoryIntents lọc product/state, tên/SKU qua search, khoảng ngày tạo, deadlineBefore và needsReview, đồng thời phân trang local, bao gồm cả intent UNKNOWN chưa xuất hiện trong danh sách giữ native. marketplaceInventoryIntent trả timeline có actor/action/time, chốt yêu cầu release, order local và quan sát gần nhất. businessDeadline là hạn xử lý phiên hoặc offer, không là thời điểm tự giải phóng hàng. Khoản giữ đấu giá có expiresAt=null và releaseRule=UNTIL_OBLIGATION_DISCHARGED. Timeline có cursor riêng và tổng eventCount. Snapshot kho cũ không được gắn thời điểm mới khi vừa chuyển sang order.

Buyer chỉ nhận tình trạng mua và khả năng bid, không nhận số kho quản lý. Đường đọc không tự reserve, giải phóng, thu tiền hoặc tạo thông báo tham gia.

## Cấu hình và vận hành

Backend dùng SALEOR_API_URL và SALEOR_ORDERS_APP_TOKEN. Order app cần HANDLE_CHECKOUTS, MANAGE_ORDERS và MANAGE_CHANNELS. Token không vào browser. API, worker và beat Saleor phải cùng nạp fuzzy_saleor.settings và package được phân phối. Compose cung cấp cùng cấu hình cho các process này.

Native SiteSettings.reserve_stock_duration_anonymous_user phải lớn hơn 0 để các đường checkout/order đều tính reservation. Đây là thiết lập vận hành native, không phải thời hạn giữ của phiên. Operator cấu hình bằng quyền settings native, giữ chính sách đã chọn cho checkout thường. `devctl saleor-check --channels --auction-stock` kiểm adapter, credential và cờ reservation mà không giữ hàng. Khi cờ này bị tắt trong lúc còn nghĩa vụ, backend chặn tạo đơn mới để bảo vệ các khoản giữ.

Channel cho order cần tắt tự confirm và tự fulfill gift card. Đường auction yêu cầu expireOrdersAfter=null để native không tự kết thúc đơn đang giữ credit ngoài quy trình đồng thuận. Các lỗi cấu hình trả mã từ chối trước tạo đơn, không tự đổi thiết lập của operator.

| Biến môi trường | Mặc định template | Giới hạn |
|---|---|---|
| POLICY_MARKETPLACE_AUCTIONS_ENABLED | true theo profile cấu hình | Boolean, chặn cấp nghĩa vụ mới khi false |
| POLICY_MARKETPLACE_AUCTIONS_PAGE_SIZE | 25 | 1–50 |
| POLICY_MARKETPLACE_AUCTIONS_BATCH_SIZE | 50 | 1–100 |
| POLICY_MARKETPLACE_AUCTIONS_EVIDENCE_MAX_LENGTH | 10000 | 10–10000 |
| POLICY_MARKETPLACE_AUCTIONS_EVIDENCE_MAX_COUNT | 100 | 1–100, mỗi actor và offer |
| POLICY_MARKETPLACE_AUCTIONS_REVIEW_REASON_MAX_LENGTH | 2000 | 10–2000 |

Policy được nạp và kiểm qua manifest marketplace_auctions.toml. Cổng wallet, FUZCAKE_ENABLED và quyền persona vẫn độc lập. Tắt auction mới không xóa đường đọc nghĩa vụ credit, tranh chấp, review hoặc đối chiếu đã có. Worker xử lý hạn mỗi 60 giây và luân chuyển lượt kiểm để hồ sơ lỗi không chặn các hồ sơ sau. Tác vụ xử lý hạn đồng thời đối chiếu native intents và tiếp tục release đã yêu cầu. Kết quả native UNKNOWN không được xóa theo tuổi bản ghi.

Backup và restore phối hợp database ứng dụng, database Saleor và các tệp liên quan, giữ nguyên UUID/reference/ledger. Dừng writer khi lấy mốc khôi phục. Reverse migration bị chặn khi đã có native intent, đồng thuận checkout, bằng chứng hoặc lịch sử tiền mới. Không xóa record để ép hạ phiên bản. Khôi phục bản backup phối hợp nếu cần quay về source cũ.

## Lỗi và tương thích

AUTH_REQUIRED/AUTH_FORBIDDEN kiểm identity và permission hiện hành. NOT_FOUND che tài nguyên ngoài phạm vi. VALIDATION_REQUIRED/VALIDATION_INVALID áp dụng điều khoản, số, hạn và bằng chứng. CONFLICT áp dụng revision, nonce hoặc digest khác. WALLET_INSUFFICIENT_FUNDS không ghi bid/intent mới. INTEGRATION_NOT_CONFIGURED và ORDER_CHANNEL_UNSAFE yêu cầu operator sửa cấu hình. UPSTREAM_NETWORK, PROVIDER_UNAVAILABLE và ORDER_OUTCOME_UNKNOWN yêu cầu đối chiếu cùng tham chiếu, không tự gửi lại native write.

createMarketplaceAuction, PAY_SIMULATED và các fixture mô phỏng giữ nhãn và hành vi cũ. Người dùng phải xác nhận simulationAccepted trên đường đó. Marketplace auction khác local simulator và auction plan/preview. Phê duyệt plan hoặc xem preview không tự cấp credit, reserve hoặc tạo bid. Xem [FUZCAKE](../FUZCAKE.md), [checkout](CHECKOUT_PREPARATION.md), [wallet orders](WALLET_ORDER_PAYMENTS.md) và [hướng dẫn vận hành](../../SCRIPTS.md).

[Navigation](../../NAVIGATION.md)

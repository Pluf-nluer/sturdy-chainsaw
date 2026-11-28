[🧭 Điều hướng tài liệu](../NAVIGATION.md)

# HTTP endpoints outside GraphQL

Tuyến chuẩn nằm trong `backend/config/urls.py`. GraphQL dùng session/CSRF theo [API_GUIDE](API_GUIDE.md).
Các endpoint dưới đây không thay thế domain mutation GraphQL và không cấp quyền chỉ từ URL.

| Endpoint | Method / scope | Response / contract |
|---|---|---|
| /auth/csrf/ | GET, cùng cookie jar | JSON csrfToken và cookie; no-store; lấy lại sau login/session rotation |
| /api/legal/policies/ | GET công khai | Bộ văn bản hiện hành, revision và toàn văn; [LEGAL_POLICIES](modules/LEGAL_POLICIES.md) |
| /api/legal/policies/{slug}/ | GET công khai | Một văn bản hiện hành |
| /api/legal/policies/{slug}/versions/{version}/ | GET công khai | Đúng bản đã công bố trong context; không đổi sang bản mới |
| /api/legal/acceptance/ | GET cần session | Nguyên văn Terms/Privacy được chính tài khoản chấp nhận khi đăng ký, hoặc null khi chưa có biên nhận; private/no-store |
| /graphql/ | POST cho query/mutation; GET chỉ query | GraphQL JSON; IDE chỉ theo DEBUG hiệu lực; không native Saleor token |
| /health/live/ | GET | status=ok; không probe dependency |
| /health/ready/ | GET | ready hoặc unavailable/503 sau DB/cache probe, không exception details |
| /api/activity/config/ | GET | Manifest loại event và cổng theo [ACTIVITY](modules/ACTIVITY.md) |
| /api/activity/preferences/me/ | GET/POST theo activity contract | Consent của caller; CSRF khi ghi |
| /api/activity/events/ | POST tường minh | Collector có consent/gates/quota; không tự ghi từ endpoint khác |
| /api/activity/history/me/ | GET | Owner history với retention/pagination |
| /api/activity/statistics/me/ | GET | Owner metrics hoặc unavailable rõ ràng; không giả 0 |
| /api/activity/ | Legacy placeholder | 501 FEATURE_UNAVAILABLE, không nhận event |
| /activity/, /activity/login/, /activity/logout/ | Session dashboard và Django auth form | UI thống kê riêng với quyền/allowlist/gates; không tự tracking |
| /api/stores/{storeId}/logo/{revision}/ | GET/HEAD | Normalized image đúng visibility/revision, không static media bypass; [STORE_LOGOS](modules/STORE_LOGOS.md) |
| /api/accounts/identity-images/{imageId}/ | GET/HEAD | Private owner/reviewer image, no-cache/retention/scope; [IDENTITY_EVIDENCE](modules/IDENTITY_EVIDENCE.md) |
| /api/grading/batch-proofs/{proofId}/ | GET/HEAD | Private/scoped batch evidence; [GRADING_BATCHES](modules/GRADING_BATCHES.md) |
| /api/grading/intake-images/{imageId}/ | GET/HEAD | Private intake image với role/owner binding; [GRADING_RECEIPTS](modules/GRADING_RECEIPTS.md) |
| /api/payments/vnpay-sandbox/ipn/ | Gateway callback theo ký số sandbox | Verify signature/amount/reference; idempotent result, không Saleor payment; [VNPAY_SANDBOX](modules/VNPAY_SANDBOX.md) |
| /api/payments/vnpay-sandbox/return/ | Browser return theo gateway contract | Không dùng browser return làm xác nhận tiền thật |

Path ID/revision không là permission; quyền và expiry luôn được kiểm trong view. Mọi URL image dùng nguồn
API tạo, không tự fetch URL người dùng cung cấp. JSON errors dùng machine code; mất kết nối có thể không
có response. Reverse proxy cần giữ cookie/CSRF/header và giới hạn payload của server. Không public static
private media hoặc tắt CSRF để thử API.

[🧭 Điều hướng tài liệu](../NAVIGATION.md)

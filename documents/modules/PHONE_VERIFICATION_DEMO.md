[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Local phone OTP demonstration

`apps.accounts.phone_demo` mô phỏng luồng OTP cho số điện thoại đã đăng ký trên tài khoản đang đăng nhập. Mã lấy trong **hộp thư SMS demo riêng của owner**, không gửi SMS thật, không gọi provider và không chứng minh người dùng sở hữu SIM/số điện thoại. source=DEMO_SMS_INBOX, isDemo=true, realSmsSent=false.

Kết quả lưu ở DemoPhoneProof riêng, **không gán hoặc xóa User.phone_verified**. Login, password recovery, account role/contacts/session verification policy không sử dụng proof demo. F011 vẫn chưa có real SMS possession verification. Không gọi activity collector, email/SMS bên ngoài hoặc tự sửa registration policy.

## Bật demo và quyền

Cần đồng thời POLICY_PHONE_DEMO_ENABLED=true, FUZZY_PANCAKE_ENVIRONMENT=local và DJANGO_DEBUG=true. Production hoặc DEBUG=false luôn FEATURE_DISABLED, kể cả có proof/challenge cũ và bật cờ policy. publicConfig.phoneDemo.enabled trả quyền bật hiệu lực sau gate, không chỉ raw env; realSmsEnabled luôn false.

Mọi API nghiệp vụ cần session active; User được query lại để kiểm tra trạng thái. Owner lấy từ session, không nhận userId/phoneNumber để chọn người khác. Admin/superuser cũng không vượt ownership của hộp thư/challenge. Không cần key hoặc tài khoản SMS provider.

Demo cần account đã có số điện thoại E.164 hợp lệ. Chưa có phone trả PHONE_CONTACT_REQUIRED; module không thêm/sửa contacts. Nếu policy thật phone_verification_required=true khiến account chưa verified không đăng nhập được, demo proof **không tháo chặn đó**. Dùng cấu hình local demo đã được operator chọn rõ (template hiện không bắt buộc real phone verification), không tự hạ policy qua API.

## API

| Operation | Input | Kết quả / tác dụng |
| --- | --- | --- |
| `myDemoPhoneVerification` | Không có | State/proof/challenge mới nhất của owner, không ghi hoặc phát mã ngầm |
| `requestMyDemoPhoneVerification` | clientReference:UUID!, demoAccepted:Boolean! | Tạo challenge mô phỏng, budget/cooldown, không trả mã trong mutation result |
| `myDemoSmsMessage` | challengeId:UUID! | Mã và message demo của chính owner nếu challenge còn PENDING hiệu lực; không có nếu đã dùng/khóa/hết hạn/invalid |
| `verifyMyDemoPhoneCode` | challengeId:UUID!, code:String!, demoAccepted:Boolean! | Kiểm tra đúng challenge/phone/stamp, tăng counter khi sai hoặc ghi demo proof khi đúng |

Input req không mặc định, không null; demoAccepted phải true. UUID sai/chuỗi rỗng bị VALIDATION_INVALID; UUID không thuộc owner trả NOT_FOUND. Code phải string ASCII digits, đúng độ dài được lưu trên challenge; không nhận integer để giữ leading zeros. Code Unicode digit/null/độ dài sai không được xác thực. Các mutation cần CSRF; query hộp thư vẫn cần session, không có public inbox cho admin/khách.

Mutation trả ok/changed/challenge/errors. Challenge DTO không có field code/digest/stamp/keyTag/full phone: id/clientReference/status/phoneMasked/expiresAt/createdAt/verifiedAt nullable/attemptsRemaining/digits/source/isDemo/realSmsSent. phoneMasked chỉ `***` + bốn số cuối. Inbox mới có code và message "Demo verification code: ... No real SMS was sent.", cùng challengeId/phoneMasked/expiresAt/source/isDemo/realSmsSent.

State trả phonePresent, realPhoneVerified (flag hiện có của User), demoPhoneVerified, demoVerifiedAt/demoExpiresAt nullable, source/isDemo và challenge nullable. Hai flag thật/demo độc lập. DemoPhoneVerified chỉ true khi proof còn hạn và phone snapshot khớp phone hiện tại. Proof cũ có thể còn hiệu lực trong khi một challenge mới đang pending; đó là kết quả demo trước, không real ownership claim.

## State, hạn và thử sai

| Challenge status | Ý nghĩa |
| --- | --- |
| PENDING | Chưa dùng, chưa quá hạn, đúng phone/security stamp/key |
| VERIFIED | Challenge demo đã dùng thành công; không tự nâng real verification |
| LOCKED | Đã hết max_attempts, đúng mã sau đó cũng không mở lại challenge |
| SUPERSEDED | Có yêu cầu mới sau cooldown, reference cũ không được xác thực |
| EXPIRED | Pending đã hết code_seconds |
| INVALIDATED | Phone/stamp/key không còn phù hợp |

Đọc state có thể tính EXPIRED/INVALIDATED cho row PENDING mà không sửa DB; khi confirm/resend thì chuyển trạng thái tương ứng được lưu. Thay phone làm proof cũ không còn match; thay password/session_version hoặc signing key làm pending challenge invalid. Verified proof không phải auth credential: nó hết hạn riêng, không có chức năng khôi phục tài khoản.

Mỗi owner chỉ một stored PENDING. Request mới sau cooldown chuyển pending trước thành SUPERSEDED/EXPIRED/INVALIDATED rồi tạo challenge mới trong cùng transaction. Digits/max_attempts/expiry là snapshot lúc cấp, không bị client thay đổi; proof_seconds áp dụng lúc confirm. Current feature/local/debug/active gates luôn kiểm tra, kể cả retry.

Mã sinh từ HMAC với SECRET_KEY, random UUID challenge và binding user/phone/security stamp; DB lưu keyed digest, không plaintext OTP. Inbox chỉ dựng message khi owner chủ động đọc và challenge còn hiệu lực. Key tag phát hiện đổi signing key để không trả một mã mới sai cho challenge cũ. API không trả SECRET_KEY/password hash/stamp/digest/keyTag và không log code.

Mã đúng được so sánh constant-time. Wrong well-formed code tăng attempts; đến max_attempts lưu LOCKED. Counter được **commit trước khi DomainError TOKEN_INVALID trả về**, không rollback bộ đếm chỉ vì response báo sai mã. Format-invalid input không tiêu một guess nhưng cũng không thể được xác thực. Quota gửi lại độc lập với số lần đoán mã, và không dùng chung namespace budget login/recovery.

Request/confirm dùng transaction.atomic(durable=True): không cho lồng trong transaction ứng dụng ngoài test có thể rollback counter đã báo thất bại. Không bật global ATOMIC_REQUESTS/Graphene ATOMIC_MUTATIONS cho các operation này hoặc bọc chúng trong transaction khác; sai cấu hình bị từ chối, không bỏ durable guard. Network/send không có trong transaction vì đây chỉ là local simulation.

## Retry và proof

clientReference là UUID retry của owner cho request. Cùng nonce trả challenge cũ với changed=false, không cấp mã mới, tiêu quota hoặc kéo dài hạn. Nếu code đã hết hạn/đã dùng/thay phone, replay vẫn là state cũ tương ứng, không resend vào phone mới. Muốn resend phải dùng UUID mới và qua cooldown/budget/cap.

Verify đúng reference/mã đã VERIFIED trả changed=false, giữ verifiedAt/proof expiry cũ; không gia hạn demo proof. Mã sai trên verified challenge vẫn TOKEN_INVALID. Proof ghi cùng transaction với VERIFIED; lỗi database rollback cả hai và lần thử đúng tiếp theo có thể thực hiện lại. Hai lần xác thực đồng thời serialize theo user → challenge, proof một row/user. Không hứa exactly-once cho provider SMS bên ngoài vì provider đó chưa được gọi.

Có giới hạn tổng retained challenges/user; cleanup cần chạy nếu chạm cap dù rate window đã reset. Đổi SECRET_KEY làm pending mã cũ không còn dùng được; request mới là cách khởi tạo lại demo, không tự repair/rotate credential hoặc hạ verification policy.

## Cleanup và dữ liệu

`python manage.py prune_demo_phone_challenges` xử lý một batch challenge quá retention_days, dùng transaction riêng mỗi owner/challenge theo user-first lock order. Expired associated proof được xóa trước; challenge còn được unexpired proof tham chiếu giữ lại đến khi proof hết hạn. User, real phone flag và các budget auth khác không bị xóa. Không có scheduler tự đăng ký; operator chạy command theo lịch local/demo hoặc lặp đến khi hết batch.

Query kiểm challenge không còn proof dùng outer join; Django select_for_update(of=('self',)) giới hạn khóa PostgreSQL vào bảng challenge. Khóa User trước đó vẫn đồng bộ với request/confirm và việc tạo proof, không cố khóa phía nullable của join hoặc bỏ điều kiện giữ proof còn hạn. SQLite không xác minh cùng hành vi khóa hàng.

Code TTL/proof TTL luôn được kiểm tra khi đọc/confirm, không phụ thuộc cleanup. Retention là ngưỡng đủ điều kiện dọn dữ liệu vật lý, không lời hứa xóa ngay khi qua ngưỡng. Nếu TTL hoặc retention policy được đổi, unexpired proof cũ vẫn giữ reference đến expiry đã lưu. Sau purge, nonce cũ không còn bảo đảm idempotency: client không được tự replay key cũ để resend.

Không lưu plaintext OTP trong source/DB/log; số điện thoại snapshot và stamp/digest/proof là dữ liệu private phục vụ demo, nằm trong database nghiệp vụ. Inbox/API response cần giữ private/no-store (GraphQL middleware hiện có); không chia sẻ code, screenshot, URL/body chứa code hoặc đưa dữ liệu này vào public demo feed.

## Ví dụ

```graphql
mutation {
  requestMyDemoPhoneVerification(
    clientReference: "4f3879eb-7343-4015-a711-507c01eaa377"
    demoAccepted: true
  ) {
    ok changed challenge { id status digits expiresAt phoneMasked isDemo realSmsSent }
    errors { code field message }
  }
}
```

```graphql
query DemoInbox($id: UUID!) {
  myDemoSmsMessage(challengeId: $id) { code message expiresAt isDemo realSmsSent }
}
```

```graphql
mutation VerifyDemo($id: UUID!, $code: String!) {
  verifyMyDemoPhoneCode(challengeId: $id, code: $code, demoAccepted: true) {
    ok changed challenge { status verifiedAt attemptsRemaining }
    errors { code field message }
  }
}
```

```graphql
query {
  myDemoPhoneVerification {
    phonePresent realPhoneVerified demoPhoneVerified demoVerifiedAt demoExpiresAt
    challenge { id status attemptsRemaining }
  }
}
```

## Policy và triển khai

`.env.template` → `backend/config/modules/phone_demo.toml` → validated policy. Merge biến mới bằng devctl init, giữ env/secrets/data; devctl up áp dụng accounts migration 0006. Migration chỉ thêm challenge/proof/constraints/index, không sửa real flags của tài khoản cũ, không gửi SMS hoặc tạo proof seed.

| Biến POLICY_PHONE_DEMO_* | Mặc định template | Giới hạn |
| --- | --- | --- |
| ENABLED | false | boolean, còn cần local + DEBUG |
| DIGITS | 6 | 6..8 |
| CODE_SECONDS | 300 | 60..600 |
| PROOF_SECONDS | 86400 | Từ code_seconds đến retention_days × 86400 |
| MAX_ATTEMPTS | 5 | 1..10 / challenge |
| COOLDOWN_SECONDS | 60 | 1..3600 |
| REQUESTS_PER_WINDOW | 5 | 1..50 / owner |
| WINDOW_SECONDS | 3600 | cooldown_seconds..86400 |
| MAX_CHALLENGES_PER_USER | 100 | 1..1000 retained rows |
| RETENTION_DAYS | 1 | 1..7 |
| CLEANUP_BATCH_SIZE | 200 | 1..1000 |

Các biến phải có trong env, không rỗng/null. publicConfig.phoneDemo xuất enabled hiệu lực/isDemo/realSmsEnabled/digits/codeSeconds/proofSeconds/cooldownSeconds; không secret/phone/account ID. Client không override entropy, hạn, attempts, provider hoặc real verification policy.

PHONE_DEMO_ACK_REQUIRED cần chấp nhận demo. PHONE_CONTACT_REQUIRED cần registered phone hợp lệ. PHONE_DEMO_COOLDOWN yêu cầu chờ resend. PHONE_DEMO_LIMIT là retained cap; RATE_LIMITED là request window budget. TOKEN_INVALID cho sai/hết hạn/khóa/superseded/invalid code, không tiết lộ thông tin tài khoản khác. Các lỗi auth/input/feature/not-found theo registry chung.

Kiểm thử dùng simulated inbox và key local, không chứng minh khả năng gửi SMS, sở hữu SIM hoặc production security/concurrency. Cần kiểm chứng PostgreSQL/Docker riêng; real phone verification/login recovery integration với SMS provider chưa được triển khai.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

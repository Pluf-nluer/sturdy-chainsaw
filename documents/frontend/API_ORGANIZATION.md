[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Marketplace API organization

## Hai lớp gọi API

| Đường dẫn | Trách nhiệm |
|---|---|
| `src/api/client.js` | Session/CSRF, HTTP và lỗi mất phản hồi; không tự retry mutation |
| `src/api/marketplace/request.js` | Kiểm GraphQL errors và payload ok/errors; phân biệt lỗi từ chối với lỗi chưa rõ kết quả |
| `src/api/marketplace/catalog.js` | Sản phẩm, tìm kiếm và shop công khai |
| `src/api/marketplace/account.js` | Session, đăng ký và sổ địa chỉ |
| `src/api/marketplace/cart.js` | Cart/checkout selection có money fields đầy đủ, quote, delivery, placement và reconciliation |
| `src/api/marketplace/orders.js` | Đơn customer, vận chuyển, hủy theo đồng thuận và khiếu nại |
| `src/api/marketplace/seller.js` | Hồ sơ seller, shop, inventory và chuẩn bị/bàn giao đơn |
| `src/marketplace/Auctions.jsx` + `src/api/operations/{marketplaceAuctions,marketplaceAuction,createMarketplaceAuction,actOnMarketplaceAuction}.js` | Luồng auction, polling, bid, simulated payment và SCO |
| `src/api/marketplace/notifications.js` | Inbox/category, summary, read state, preference, follow và tin shop; session/CSRF dùng chung |
| `src/api/marketplace/services.js` | Grading, storage, auction previews, buying requests, favorites và support |
| `src/api/marketplace/admin.js` | Queue, account list, review seller và moderation shop |
| `src/api/operations/<operation>.js` | Một GraphQL operation được sinh từ backend: document, metadata và execute |
| `src/api/registry.js`, `catalog.json`, `schema.graphql` | Lazy loading operation và contract được export từ backend |

Màn hình nằm trong `src/marketplace/`, không gọi fetch hoặc viết GraphQL trực tiếp trong JSX. Các file theo
chức năng ở `api/marketplace/` là nơi truy cập/cập nhật request cho màn hình. Cart có selection riêng để lấy
đúng giá tiền thay vì selection tối thiểu trong generic export. Không sửa generated module rồi quên exporter.

## Đồng bộ contract và kiểm chứng

Backend SDL là nguồn contract. Từ root project, dùng môi trường backend đã được cấu hình:

```bash
python scripts/export_contracts.py
python scripts/export_contracts.py --check
```

Lệnh export cần chạy bằng interpreter backend và environment hợp lệ như hướng dẫn TESTING chính. Nó cập
nhật contract/operation; không tự tạo màn hình cho API mới. Các file `api/marketplace/` được viết tay và giữ
nguyên. Khi sửa field selection riêng, chạy `npm test`: validate document cart/checkout với SDL và kiểm tên
mọi operation storefront. `npm run test:ui` kiểm hành vi trang/chặn submit/rejection bằng mock; `npm run build`
kiểm bundle. Các test này không thay thế chạy end-to-end với Saleor/PostgreSQL/Docker thật.

## Ranh giới dữ liệu

Không đưa Saleor token, admin password hoặc `.env.fuzcake` vào build. Storefront dùng cookie HttpOnly và CSRF.
Decimal từ backend giữ dạng chuỗi khi gửi lại; chuyển Number chỉ để hiển thị bằng Intl. Checkout cần snapshot
hiện tại, explicit terms consent và UUID; UUID đối chiếu là dữ liệu duy nhất của placement lưu sessionStorage.

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

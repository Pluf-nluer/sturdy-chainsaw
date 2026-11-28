[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

# Frontend dependencies and notices

Mã riêng của fuzzy-pancake giữ AGPL-3.0-only theo LICENSE/COPYRIGHT của project. Dependency có giấy phép riêng;
không đổi nhãn code upstream thành AGPL hoặc ngụ ý upstream bảo trợ cxtra. Giữ notice/license package khi phân phối.

| Package | Vai trò | Giấy phép package |
|---|---|---|
| react, react-dom | Component state/rendering | MIT |
| antd | Form, layout, table, modal | MIT |
| Google Material Symbols Rounded | Icon subset tải từ Google Fonts API, đóng gói cục bộ | Apache-2.0 |
| lucide-react | Official Lucide icons in the numbered frontend | ISC; LICENSES/LUCIDE_ISC.txt |
| graphql | Parse/validate documents và input variables | MIT |
| vite | Development server, proxy, build | MIT |
| vitest, @testing-library/react, @testing-library/user-event | Component tests | MIT |
| jsdom | Test DOM environment | MIT |

Phiên bản chính xác và dependency bắc cầu ở package-lock.json. npm ci tái tạo lock; không nâng dependency
ngầm khi build. Danh mục trên là dependency trực tiếp, không thay thế toàn bộ legal notice của dependency bắc cầu.
React 18 và Ant Design 5 được ghép theo phạm vi hỗ trợ; dialog mutation dùng component có state trong React tree.

Chế độ Docker build dùng `NODE_IMAGE` và phục vụ static/proxy bằng `FRONTEND_WEB_IMAGE` từ `.env` chính;
giữ nguyên notice/license của các base image. Dependency JavaScript vẫn được khóa bằng package-lock.json.
Xem [khởi động tích hợp](../BUILTIN_FRONTEND.md) trước khi đổi image hoặc cổng host.

Tài liệu nguồn: [Ant Design components](https://ant.design/components/overview/),
[Ant Design Form](https://ant.design/components/form/), [Vite proxy](https://vite.dev/config/server-options),
[React](https://react.dev/), [GraphQL.js](https://www.graphql-js.org/docs/).

[🧭 Điều hướng tài liệu](../../NAVIGATION.md)

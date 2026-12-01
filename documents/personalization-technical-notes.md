# 📘 Tài liệu Kỹ thuật — Module Personalization & Recommendation System

> **Dự án:** E-commerce Platform — NLU University  
> **Phạm vi:** `sturdy-chainsaw` (backend) + `auth` (frontend React)  
> **Ngày cập nhật:** 30/11/2026  
> **Trạng thái:** Phase 1 (Backend) — Hoàn thành ✅ | Phase 2 (Frontend) — Đang triển khai 🔄

---

## Mục lục

1. [Tổng quan hệ thống](#1-tổng-quan-hệ-thống)
2. [Kiến trúc Module hiện tại](#2-kiến-trúc-module-hiện-tại)
3. [Kỹ thuật ĐÃ triển khai](#3-kỹ-thuật-đã-triển-khai)
4. [Kỹ thuật ĐANG triển khai](#4-kỹ-thuật-đang-triển-khai)
5. [Vấn đề đặt ra — Phân tích kỹ thuật](#5-vấn-đề-đặt-ra--phân-tích-kỹ-thuật)
6. [Câu hỏi trọng tâm: Có cần huấn luyện dataset?](#6-câu-hỏi-trọng-tâm-có-cần-huấn-luyện-dataset)
7. [Lộ trình phát triển tương lai](#7-lộ-trình-phát-triển-tương-lai)
8. [Giải thích cấu trúc module để mở rộng](#8-giải-thích-cấu-trúc-module-để-mở-rộng)
9. [Tham chiếu tài liệu học thuật](#9-tham-chiếu-tài-liệu-học-thuật)

---

## 1. Tổng quan hệ thống

### Mục tiêu

Xây dựng hệ thống **cá nhân hóa (personalization)** dựa trên hành vi duyệt web của người dùng để:

1. **Đề xuất sản phẩm** mà người dùng đã quan tâm (xem nhiều lần) nhưng chưa mua
2. **Giữ chân người dùng** trong phiên dùng lâu (session time > 10 phút)
3. **Hỗ trợ admin** theo dõi hành vi duyệt sản phẩm của từng user để can thiệp chủ động

### Use case cốt lõi

```
User xem cùng 1 sản phẩm ≥ 3 lần trong 30 ngày
mà KHÔNG thực hiện đặt hàng
→ Hệ thống tăng score "intent boost" +5.0
→ Sản phẩm đó xuất hiện ở đầu danh sách đề xuất
→ Hiển thị tại Home / Product Detail / Cart
```

### Phạm vi dữ liệu

Hệ thống **chỉ sử dụng dữ liệu hành vi đã có sẵn** từ app `activity` (không cần dataset ngoài):

| Event Type | Signal | Dùng để |
|---|---|---|
| `PRODUCT_VIEW_HISTORY` | `target_id` = product ID | Đếm số lần xem |
| `PRODUCT_VIEWING_TIME` | `duration_ms` | Đo thời gian xem |
| `SEARCH_HISTORY` | `search_text` | Tăng điểm search relevance |
| `PAGE_VIEW_HISTORY` | `page_key` | Phân tích hành trình duyệt |
| `SESSION_USAGE_TIME` | `duration_ms` | Phát hiện phiên dùng lâu |

---

## 2. Kiến trúc Module hiện tại

### Sơ đồ tổng thể

```mermaid
flowchart TD
    subgraph "Frontend — auth (React)"
        U["User Browser"]
        RS["RecommendationSection.jsx\n(Phase 2)"]
        RD["RelatedRecommendations.jsx\n(Phase 2)"]
        SV["recommendationService.js\n(Phase 2)"]
        HK["useRecommendations.js\n(Phase 2)"]
    end

    subgraph "Backend — sturdy-chainsaw (Django)"
        subgraph "apps/activity (đã có sẵn)"
            ACT["Activity Collector\ncollector.py"]
            ADB[("Activity DB\nSQLite")]
            APREF["ActivityPreference\n(consent gate)"]
        end

        subgraph "apps/recommendations (MỚI)"
            ENG["engine.py\nRule-based Scoring"]
            SVC["services.py\nfetch / refresh"]
            VIEW["views.py\nREST API"]
            SCH["schema.py\nGraphQL"]
            TASK["tasks.py\nCelery Beat"]
            ADM["admin_schema.py\nAdmin Viewer"]
            RDB[("recommendations DB\nPostgres")]
        end

        subgraph "apps/accounts"
            ADMIN["administration.py\n+ admin resolvers"]
        end
    end

    U -->|emit events| ACT
    ACT --> ADB
    APREF -->|consent check| ENG
    ADB -->|read events| ENG
    ENG -->|scored list| SVC
    SVC --> RDB
    VIEW -->|REST| SV
    SCH -->|GraphQL| SV
    SV --> HK
    HK --> RS
    HK --> RD
    TASK -->|every 15min| SVC
    ADM --> ADMIN
```

### Cấu trúc file đã tạo

```
sturdy-chainsaw/backend/apps/recommendations/
├── __init__.py          — App package
├── models.py            — UserBrowsingProfile + RecommendationCache
├── engine.py            — Thuật toán scoring rule-based
├── services.py          — fetch() / refresh() / fetch_for_subject()
├── views.py             — REST: GET /api/recommendations/ + POST /refresh/
├── schema.py            — GraphQL: myRecommendations + refreshMyRecommendations
├── admin_schema.py      — GraphQL admin: adminUserActivity + adminUserRecommendations
├── tasks.py             — Celery: refresh mỗi 15 phút + cleanup hàng ngày
└── migrations/
    └── 0001_initial.py  — Tạo 2 bảng DB
```

### File đã tích hợp/sửa đổi

| File | Thay đổi |
|---|---|
| `config/settings.py` | Thêm `apps.recommendations` vào `INSTALLED_APPS` + beat schedule |
| `config/urls.py` | Thêm 2 URL route REST |
| `config/modules/recommendations.toml` | Policy config |
| `apps/core/schema.py` | Thêm `RecommendationQuery` + `RecommendationMutation` |
| `apps/accounts/administration.py` | Thêm `adminUserActivity` + `adminUserRecommendations` |

---

## 3. Kỹ thuật ĐÃ triển khai

### 3.1 Rule-based Scoring Engine

**Vị trí:** [`engine.py`](../sturdy-chainsaw/backend/apps/recommendations/engine.py)

**Phân loại:** *Heuristic-based Recommendation* — không học, không cần dữ liệu huấn luyện.

**Công thức:**

$$\text{score}(p) = v_p \cdot W_{\text{view}} + \frac{t_p}{60000} \cdot W_{\text{time}} + r_p \cdot W_{\text{recency}} + \delta_{\text{search}} \cdot W_{\text{search}} + \delta_{\text{intent}} \cdot B_{\text{intent}}$$

Trong đó:

| Ký hiệu | Giá trị | Ý nghĩa |
|---|---|---|
| $v_p$ | đếm từ DB | Số lần xem sản phẩm $p$ |
| $W_{\text{view}}$ | `1.0` | Trọng số lần xem |
| $t_p$ | ms từ DB | Tổng thời gian xem (ms) |
| $W_{\text{time}}$ | `2.0` | Trọng số thời gian xem |
| $r_p$ | $\max(0,\ 1 - \frac{d}{30})$ | Recency factor — $d$ = số ngày kể từ lần xem cuối |
| $W_{\text{recency}}$ | `3.0` | Trọng số recency |
| $\delta_{\text{search}}$ | 0 hoặc 1 | 1 nếu user có search term liên quan trước khi xem |
| $W_{\text{search}}$ | `1.5` | Trọng số search relevance |
| $\delta_{\text{intent}}$ | 0 hoặc 1 | 1 nếu $v_p \geq 3$ (xem ≥ 3 lần) |
| $B_{\text{intent}}$ | `5.0` | Intent boost — tín hiệu chưa mua |

**Recency decay** — suy giảm tuyến tính theo ngày:

$$r_p = \max\!\left(0,\ 1 - \frac{\text{days\_since\_last\_view}}{30}\right)$$

Sản phẩm xem hôm nay: $r = 1.0$ → 15 ngày trước: $r = 0.5$ → 30 ngày: $r = 0.0$

### 3.2 Consent-gated Data Access

**Vị trí:** `engine.py::_has_valid_consent()`

Trước khi truy vấn bất kỳ `ActivityEvent` nào, engine **bắt buộc kiểm tra**:

```python
ActivityPreference.consent == True
AND ActivityPreference.scope == consent_scope()   # hash version hiện tại
```

Nếu user chưa đồng ý hoặc đã thu hồi consent → `compute_scores()` trả `[]` ngay lập tức, không truy vấn DB.

**Lý do kỹ thuật:** `subject_id` trong Activity DB là `SHA-256(namespace:user.pk:date_joined)` — không phải user ID thật. Đây là thiết kế privacy-by-design của hệ thống activity.

### 3.3 Implicit Feedback Signal

Hệ thống sử dụng **implicit feedback** (không hỏi user, chỉ quan sát hành vi):

- ✅ Số lần xem trang sản phẩm
- ✅ Thời gian dừng lại xem
- ✅ Từ khóa tìm kiếm trước khi xem
- ❌ Không dùng rating trực tiếp (explicit feedback)
- ❌ Không dùng "thêm vào yêu thích" trong scoring (chưa implement)

### 3.4 Admin Activity Viewer

**Vị trí:** `admin_schema.py` + `accounts/administration.py`

Admin có thể gọi:
- `adminUserActivity(userId, type, first, beforeId)` — xem paginated event log của user bất kỳ
- `adminUserRecommendations(userId, limit)` — xem recommendation cache của user bất kỳ

**Bảo vệ:** Double-guard — `role == ADMIN` + `has_perm('accounts.view_platform_accounts')` + re-read từ DB (không cache).

### 3.5 Celery Background Refresh

**Vị trí:** `tasks.py` + `config/settings.py` (beat schedule)

| Task | Schedule | Mô tả |
|---|---|---|
| `refresh_active_users_recommendations` | Mỗi **15 phút** | Tìm user có activity trong 24h, recompute scores |
| `cleanup_stale_recommendations` | Hàng ngày **02:00** | Xóa cache > 30 ngày |

---

## 4. Kỹ thuật ĐANG triển khai

### 4.1 Frontend Integration (Phase 2 — đang làm)

**Các file cần tạo trong `auth/src/`:**

```
services/recommendationService.js   ← Gọi GET /api/recommendations/
hooks/useRecommendations.js         ← React hook bọc service
features/home/
  RecommendationSection.jsx         ← Widget Home page
features/product/
  RelatedRecommendations.jsx        ← Widget cuối Product Detail
```

**Luồng dữ liệu frontend:**

```
useRecommendations() 
  → GET /api/recommendations/?limit=10
  → { items: [{productId, score, reason}] }
  → GraphQL products(ids: [...])    ← lấy tên, thumbnail, giá
  → Render RecommendationSection
```

### 4.2 Admin User Browsing Tab (Phase 2 — đang làm)

Thêm tab "HÀNH VI DUYỆT" vào `AdminUserProfile.jsx` hiện có, hiển thị:
- Top sản phẩm xem nhiều nhất (kèm badge "⚠ Quan tâm cao" nếu ≥ 3 lần)
- Timeline event log với filter theo loại

---

## 5. Vấn đề đặt ra — Phân tích kỹ thuật

### 5.1 Cold Start Problem ⚠️ (Vấn đề lớn nhất)

**Định nghĩa:** Hệ thống không thể đề xuất gì khi chưa có đủ dữ liệu.

| Loại Cold Start | Biểu hiện | Mức độ ảnh hưởng |
|---|---|---|
| **User cold start** | User mới đăng ký → 0 events → `[]` | 🔴 Cao |
| **Item cold start** | Sản phẩm mới lên sàn → chưa ai xem | 🟡 Trung bình |
| **Session cold start** | User quay lại sau >30 ngày | 🟡 Trung bình |

**Giải pháp đang xem xét:**

```
Fallback chain (ưu tiên từ trên xuống):
  1. Personalized (rule-based) — nếu có activity
  2. Category trending — sản phẩm bán chạy theo category yêu thích
  3. Platform bestsellers — top sản phẩm toàn sàn trong 7 ngày
  4. Random new arrivals — sản phẩm mới nhất
```

### 5.2 Subject ID Mapping ⚠️

`subject_id` trong `ActivityEvent` **KHÔNG phải** `user.pk`. Nó là:

```python
SHA-256(f"{ACTIVITY_ACCOUNT_NAMESPACE}:{user.pk}:{user.date_joined.isoformat()}")
```

**Hệ quả:** Mọi component cần đọc activity **phải dùng** `collector.subject(user)` để tính hash. Không thể query trực tiếp bằng user ID.

### 5.3 Dual Database Architecture

Activity chạy trên **SQLite riêng biệt** (`activity.sqlite3`), business logic chạy trên **Postgres** chính.

```
Vấn đề: Không thể JOIN giữa 2 database
Hệ quả: Engine không thể lấy product name/category trong lúc tính score
Giải pháp: Engine chỉ trả product_id → Frontend fetch tên/ảnh từ GraphQL catalog
```

### 5.4 Privacy & Consent

```
Dữ liệu activity CHỈ được đọc khi:
  1. ActivityPreference.consent == True
  2. ActivityPreference.scope == consent_scope() (đúng version)
  3. Dữ liệu còn trong retention_days window

Khi user xóa history:
  → ActivityEvent bị xóa
  → RecommendationCache bị xóa (không tự động, cần trigger)
  ← TODO: thêm signal xóa cache khi user revoke consent
```

### 5.5 Scoring Weight Sensitivity

Hiện tại weights được hardcode trong `engine.py`. Thay đổi weights ảnh hưởng ngay lập tức đến tất cả users:

```python
W_VIEW = 1.0      # Nếu tăng → favors sản phẩm xem nhiều lần
W_TIME = 2.0      # Nếu tăng → favors sản phẩm xem lâu
W_RECENCY = 3.0   # Nếu tăng → favors sản phẩm xem gần đây
INTENT_BOOST = 5.0 # Nếu tăng → đẩy mạnh sản phẩm "bị bỏ quên"
```

**TODO tương lai:** Đưa weights vào `recommendations.toml` để điều chỉnh không cần deploy.

---

## 6. Câu hỏi trọng tâm: Có cần huấn luyện dataset?

### Trả lời ngắn gọn

> **Với đồ án hiện tại: KHÔNG cần.** Hệ thống rule-based hoạt động hoàn toàn trên activity data tự sinh ra từ người dùng thực.

### Phân tích chi tiết

**Hệ thống hiện tại (Rule-based) — 0% Machine Learning:**

```
Input:  ActivityEvent rows (đọc từ SQLite)
Process: Công thức toán học deterministic
Output: Ranked product list
Training: KHÔNG CÓ
Dataset: KHÔNG CẦN
```

**Khi nào CẦN ML/Training:**

| Điều kiện | Kỹ thuật cần dùng | Dataset cần |
|---|---|---|
| ≥ 100 users + ≥ 500 events | Collaborative Filtering (ALS) | Chính activity DB |
| Muốn giải User cold-start | Content-based Filtering | Product catalog metadata |
| Muốn tăng accuracy đáng kể | Hybrid (CF + CBF) | Cả hai |
| Muốn real-time personalization | Deep Learning (NCF, BERT4Rec) | Dataset lớn ≥ 1M events |

**Lý do KHÔNG cần training ngay:**

```
1. Dữ liệu tự generate — Mỗi user action là 1 training signal mới (online learning)
2. Rule-based = interpretable — Có thể giải thích tại sao sản phẩm được đề xuất
3. Cold-start không nghiêm trọng — Hệ thống đồ án có số user giới hạn
4. Không cần GPU, không cần infrastructure ML phức tạp
5. Dễ debug và demo cho giảng viên
```

### Nếu muốn thêm ML trong tương lai (không phá vỡ cấu trúc hiện tại)

```python
# engine.py — Chỉ cần thêm 1 hàm, giữ nguyên compute_scores()
def compute_scores_ml(subject_id: str) -> list[dict]:
    """Collaborative Filtering với implicit ALS."""
    from implicit import als
    # Load pre-trained model (train offline mỗi đêm)
    model = load_model('recommendations_als.pkl')
    user_vector = build_user_vector(subject_id)  # từ activity DB
    recommendations = model.recommend(user_vector, N=20)
    return recommendations

# services.py — Thêm strategy pattern
def fetch(user, limit=10, strategy='rule_based'):
    if strategy == 'collaborative':
        return fetch_collaborative(user, limit)
    return fetch_rule_based(user, limit)   # hiện tại
```

---

## 7. Lộ trình phát triển tương lai

```mermaid
flowchart LR
    P1["Phase 1 ✅\nBackend\nRule-based engine\nAdmin Activity API\nCelery refresh"]
    P2["Phase 2 🔄\nFrontend\nrecommendationService\nuseRecommendations\nHome + Product widget"]
    P3["Phase 3 📋\nIdle Shopper\nDetection\nToast notification\nInline banner"]
    P4["Phase 4 🔮\nCollaborative\nFiltering (ALS)\nCold-start fallback\nTrending products"]
    P5["Phase 5 🔮\nHybrid Model\nContent-based\nA/B Testing\nMetrics dashboard"]

    P1 --> P2 --> P3 --> P4 --> P5
```

### Chi tiết Phase 3 — Idle Shopper Detection

```javascript
// useIdleShopper.js
const IDLE_THRESHOLD_MS = 10 * 60 * 1000;  // 10 phút

export function useIdleShopperDetect() {
  // Nếu user active ≥ 10 phút + có repeat_view products
  // → hiện toast: "Bạn vẫn chưa quyết định? Xem lại sản phẩm đang quan tâm"
  // → link tới RecommendationSection
}
```

### Chi tiết Phase 4 — Collaborative Filtering

**Thư viện:** `implicit` (Python, ALS matrix factorization, không cần GPU)

```python
# Train offline mỗi đêm bằng Celery task
def train_collaborative_model():
    from implicit.als import AlternatingLeastSquares
    import scipy.sparse as sp
    
    # Build user-item matrix từ RecommendationCache
    # rows = subjects, cols = product_ids, values = implicit rating
    # implicit_rating = log(1 + view_count) × log(1 + viewing_seconds)
    
    model = AlternatingLeastSquares(factors=50, iterations=20)
    model.fit(user_item_matrix)
    # Save model, load lại trong compute_scores_ml()
```

**Không cần dataset ngoài** — dùng chính `ActivityEvent` đã tích lũy.

---

## 8. Giải thích cấu trúc module để mở rộng

### Tại sao cấu trúc hiện tại dễ nâng cấp

```
apps/recommendations/
├── engine.py        ← THAY hoặc THÊM thuật toán mới vào đây
│                       (thêm compute_scores_collaborative, không xóa cũ)
├── services.py      ← THÊM strategy parameter, không đổi interface
│                       fetch(user, strategy='rule_based'|'collaborative'|'hybrid')
├── schema.py        ← GIỮ NGUYÊN — GraphQL contract không đổi
├── views.py         ← GIỮ NGUYÊN — REST endpoint không đổi
├── models.py        ← THÊM field nếu cần, không xóa
└── tasks.py         ← THÊM task train_model, giữ refresh task
```

### Interface ổn định — Frontend không cần sửa khi backend nâng cấp

```
Dù engine là Rule-based hay Collaborative Filtering hay Hybrid,
frontend luôn nhận cùng 1 response format:

GET /api/recommendations/?limit=10
→ {
    "ok": true,
    "items": [
      { "productId": "UHJ...", "score": 8.5, "reason": "repeat_view" },
      ...
    ],
    "count": 10
  }
```

### Database Design — Không cần migration khi thêm ML

`RecommendationCache` lưu **kết quả cuối** (scored list), không lưu intermediate ML state. Khi thay engine, chỉ cần:

```
1. Train model mới (offline, không affect production)
2. Chạy refresh task với engine mới
3. RecommendationCache tự động cập nhật
4. Frontend nhận kết quả mới → không cần deploy frontend
```

---

## 9. Tham chiếu tài liệu học thuật

| Kỹ thuật | Tài liệu tham khảo |
|---|---|
| Implicit feedback recommendation | Hu, Y., Koren, Y., & Volinsky, C. (2008). *Collaborative Filtering for Implicit Feedback Datasets*. IEEE ICDM. |
| Matrix Factorization (ALS) | Koren, Y., Bell, R., & Volinsky, C. (2009). *Matrix Factorization Techniques for Recommender Systems*. IEEE Computer. |
| Recency decay trong scoring | Agarwal, D., & Chen, B. C. (2009). *Regression-based Latent Factor Models*. ACM KDD. |
| Cold-start problem | Lam, X. N., et al. (2008). *Addressing Cold-Start Problem in Recommendation Systems*. ACM ICUIMC. |
| Privacy-preserving recommendation | Friedman, A., et al. (2016). *Differential Privacy*. Survey. |
| Rule-based vs ML recommendation | Zhang, S., et al. (2019). *Deep Learning based Recommender System: A Survey*. ACM Computing Surveys. |

---

> [!NOTE]
> File này được tạo tự động dựa trên trạng thái triển khai thực tế của codebase tại ngày 30/11/2026.
> Cập nhật file này khi hoàn thành mỗi Phase.

> [!TIP]
> Để demo cho giảng viên: chạy `POST /api/recommendations/refresh/` sau khi có ít nhất 3 lần xem 1 sản phẩm. Kết quả sẽ hiện sản phẩm đó với `reason: "repeat_view"` và score cao nhất.

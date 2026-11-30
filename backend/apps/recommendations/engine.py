# SPDX-License-Identifier: AGPL-3.0-only
"""Rule-based + Expansion personalization scoring engine.

Combines 4 signal layers so recommendations stay diverse and never feel static:
  1. Personal recent history  — last 50 ActivityEvent rows (views, time, searches)
  2. Saved Favorites          — user's catalog.Favorite bookmarks
  3. Crowd co-occurrence      — anonymized products frequently viewed by users with similar taste
  4. Category & Store expand  — new items from the user's top categories, followed/viewed stores,
                                and recent search keywords (via Saleor catalog & ManagedProduct)

No raw user IDs ever touch the activity database; subject_id is always the SHA-256 hash.
"""
from collections import Counter
from datetime import timedelta
from django.utils import timezone
from apps.activity.models import ActivityEvent, ActivityPreference
from apps.activity.storage import storage
from apps.activity.collector import consent_scope

# ── Scoring weights & bounds ─────────────────────────────────────────────────
W_VIEW = 1.0
W_TIME = 2.0
W_RECENCY = 3.0
W_SEARCH = 1.5
W_FAVORITE = 4.0
INTENT_BOOST = 5.0
INTENT_THRESHOLD = 3

# Expansion weights (kept slightly below repeat_view+intent so core items lead,
# while new discoveries interleave naturally)
W_CROWD = 2.8
W_SAME_CATEGORY = 3.2
W_SAME_STORE = 3.0
W_SEARCH_DISCOVERY = 2.6

RECENT_EVENTS_LIMIT = 50
CROWD_SAMPLE_LIMIT = 300
MAX_RESULTS = 20
LOOKBACK_DAYS = 30


def _reason(
    view_count: int,
    viewing_ms: int,
    days_ago: float,
    search_boosted: bool,
    is_favorite: bool,
) -> str:
    if view_count >= INTENT_THRESHOLD:
        return 'repeat_view'
    if is_favorite:
        return 'favorited'
    if viewing_ms >= 120_000:
        return 'long_view'
    if search_boosted:
        return 'search_related'
    if days_ago <= 2:
        return 'recent_view'
    return 'viewed'


def _has_valid_consent(subject_id: str) -> bool:
    try:
        with storage():
            pref = ActivityPreference.objects.filter(subject_id=subject_id).first()
            return bool(pref and pref.consent and pref.scope == consent_scope())
    except Exception:
        return False


def _load_favorite_ids(user) -> set[str]:
    if user is None:
        return set()
    try:
        from apps.catalog.models import Favorite
        return set(
            Favorite.objects.filter(user=user)
            .order_by('-created_at')
            .values_list('product_id', flat=True)[:RECENT_EVENTS_LIMIT]
        )
    except Exception:
        return set()


def _expand_crowd_cooccurrence(subject_id: str, seed_pids: list[str], cutoff) -> dict[str, float]:
    """Find products frequently viewed by other users who also viewed `seed_pids`."""
    if not seed_pids:
        return {}
    try:
        with storage():
            peer_subjects = list(
                ActivityEvent.objects.filter(
                    type='PRODUCT_VIEW_HISTORY',
                    target_id__in=seed_pids[:5],
                    received_at__gte=cutoff,
                )
                .exclude(subject_id=subject_id)
                .values_list('subject_id', flat=True)
                .distinct()[:40]
            )
            if not peer_subjects:
                return {}
            peer_targets = list(
                ActivityEvent.objects.filter(
                    type='PRODUCT_VIEW_HISTORY',
                    subject_id__in=peer_subjects,
                    received_at__gte=cutoff,
                    target_id__isnull=False,
                )
                .exclude(target_id__in=seed_pids)
                .order_by('-occurred_at')
                .values_list('target_id', flat=True)[:CROWD_SAMPLE_LIMIT]
            )
        counts = Counter(peer_targets)
        return {
            pid: round(W_CROWD + min(cnt, 5) * 0.4, 4)
            for pid, cnt in counts.most_common(6)
        }
    except Exception:
        return {}


def _expand_store_products(seed_pids: list[str]) -> dict[str, float]:
    """Find other active products from the same store(s) as `seed_pids`."""
    if not seed_pids:
        return {}
    try:
        from apps.catalog.models import ManagedProduct
        store_ids = list(
            ManagedProduct.objects.filter(
                saleor_id__in=seed_pids[:5],
                sync_status='READY',
                desired_published=True,
            )
            .values_list('store_id', flat=True)
            .distinct()[:3]
        )
        if not store_ids:
            return {}
        siblings = list(
            ManagedProduct.objects.filter(
                store_id__in=store_ids,
                sync_status='READY',
                desired_published=True,
                saleor_id__isnull=False,
            )
            .exclude(saleor_id__in=seed_pids)
            .order_by('-updated_at')
            .values_list('saleor_id', flat=True)[:6]
        )
        return {pid: W_SAME_STORE for pid in siblings if pid}
    except Exception:
        return {}


def _expand_category_and_search(seed_pids: list[str], search_terms: list[str]) -> tuple[dict[str, float], dict[str, float]]:
    """Expand via Saleor catalog: products in the same category and matching recent searches."""
    cat_hits: dict[str, float] = {}
    search_hits: dict[str, float] = {}
    try:
        from apps.catalog.schema import CatalogQuery
        from apps.catalog.schema import ProductOrder

        # 1. Category expansion from top 2 seed products
        seen_cats: set[str] = set()
        for pid in seed_pids[:2]:
            prod = CatalogQuery.resolve_product(None, None, pid)
            cat = (prod or {}).get('category') if isinstance(prod, dict) else getattr(prod, 'category', None)
            cat_id = cat.get('id') if isinstance(cat, dict) else getattr(cat, 'id', None)
            if not cat_id or cat_id in seen_cats:
                continue
            seen_cats.add(cat_id)
            conn = CatalogQuery.resolve_products(
                None, None, first=8, category_id=cat_id, order=ProductOrder.RECENTLY_PUBLISHED
            )
            edges = (conn or {}).get('edges', []) if isinstance(conn, dict) else getattr(conn, 'edges', [])
            for idx, edge in enumerate(edges):
                node = edge.get('node') if isinstance(edge, dict) else getattr(edge, 'node', None)
                nid = node.get('id') if isinstance(node, dict) else getattr(node, 'id', None)
                if nid and nid not in seed_pids and nid not in cat_hits:
                    cat_hits[nid] = round(W_SAME_CATEGORY - idx * 0.1, 4)

        # 2. Search-term expansion from the most recent keyword
        for term in search_terms[:2]:
            conn = CatalogQuery.resolve_products(
                None, None, first=6, search=term, order=ProductOrder.RECENTLY_PUBLISHED
            )
            edges = (conn or {}).get('edges', []) if isinstance(conn, dict) else getattr(conn, 'edges', [])
            for idx, edge in enumerate(edges):
                node = edge.get('node') if isinstance(edge, dict) else getattr(edge, 'node', None)
                nid = node.get('id') if isinstance(node, dict) else getattr(node, 'id', None)
                if nid and nid not in seed_pids and nid not in search_hits:
                    search_hits[nid] = round(W_SEARCH_DISCOVERY - idx * 0.1, 4)
    except Exception:
        # Catalog/Saleor unavailable (e.g. offline unit test) -> degrade gracefully
        pass
    return cat_hits, search_hits


def compute_scores(subject_id: str, user=None) -> list[dict]:
    """Compute diverse personalized recommendations for subject_id."""
    cutoff = timezone.now() - timedelta(days=LOOKBACK_DAYS)
    events = []
    if _has_valid_consent(subject_id):
        try:
            with storage():
                events = list(
                    ActivityEvent.objects.filter(
                        subject_id=subject_id,
                        type__in=['PRODUCT_VIEW_HISTORY', 'PRODUCT_VIEWING_TIME', 'SEARCH_HISTORY'],
                        received_at__gte=cutoff,
                    )
                    .order_by('-occurred_at', '-id')
                    .values('type', 'target_id', 'search_text', 'duration_ms', 'occurred_at')[:RECENT_EVENTS_LIMIT]
                )
        except Exception:
            events = []

    favorite_ids = _load_favorite_ids(user)

    if not events and not favorite_ids:
        return []

    # ── 1. Extract recent unique search keywords ─────────────────────────────
    search_terms_ordered: list[str] = []
    search_terms_set: set[str] = set()
    for event in events:
        if event['type'] == 'SEARCH_HISTORY' and event['search_text']:
            term = event['search_text'].strip().lower()
            if term and term not in search_terms_set:
                search_terms_set.add(term)
                search_terms_ordered.append(term)

    # ── 2. Aggregate personal product interactions ───────────────────────────
    stats: dict[str, dict] = {}
    for event in events:
        if event['type'] == 'SEARCH_HISTORY':
            continue
        pid = event['target_id']
        if not pid:
            continue
        s = stats.setdefault(pid, {'views': 0, 'time_ms': 0, 'last_seen': None})
        if event['type'] == 'PRODUCT_VIEW_HISTORY':
            s['views'] += 1
        elif event['type'] == 'PRODUCT_VIEWING_TIME' and event['duration_ms']:
            s['time_ms'] += event['duration_ms']
        occurred = event['occurred_at']
        if occurred and (s['last_seen'] is None or occurred > s['last_seen']):
            s['last_seen'] = occurred

    for fav_pid in favorite_ids:
        if fav_pid and fav_pid not in stats:
            stats[fav_pid] = {'views': 0, 'time_ms': 0, 'last_seen': None}

    now = timezone.now()
    scored_map: dict[str, dict] = {}
    for pid, s in stats.items():
        days_ago = (now - s['last_seen']).total_seconds() / 86400 if s['last_seen'] else LOOKBACK_DAYS
        recency = max(0.0, 1.0 - days_ago / LOOKBACK_DAYS) if s['last_seen'] else 0.5
        viewing_minutes = s['time_ms'] / 60_000
        search_boosted = any(term in pid.lower() for term in search_terms_set) if search_terms_set else False
        is_favorite = pid in favorite_ids

        score = s['views'] * W_VIEW + viewing_minutes * W_TIME + recency * W_RECENCY
        if search_boosted:
            score += W_SEARCH
        if is_favorite:
            score += W_FAVORITE
        if s['views'] >= INTENT_THRESHOLD:
            score += INTENT_BOOST

        scored_map[pid] = {
            'product_id': pid,
            'score': round(score, 4),
            'view_count': s['views'],
            'total_viewing_ms': s['time_ms'],
            'reason': _reason(s['views'], s['time_ms'], days_ago, search_boosted, is_favorite),
        }

    # Sort personal seeds so expansion uses the user's highest-interest items
    personal_sorted = sorted(scored_map.values(), key=lambda x: -x['score'])
    seed_pids = [item['product_id'] for item in personal_sorted]

    # ── 3. Expand beyond already-viewed items (Category, Store, Crowd, Search)
    crowd_hits = _expand_crowd_cooccurrence(subject_id, seed_pids, cutoff)
    store_hits = _expand_store_products(seed_pids)
    cat_hits, search_hits = _expand_category_and_search(seed_pids, search_terms_ordered)

    def _merge_expansion(hits: dict[str, float], reason: str):
        for pid, exp_score in hits.items():
            if pid in scored_map:
                # Boost existing item slightly if multiple signals agree
                scored_map[pid]['score'] = round(scored_map[pid]['score'] + 0.5, 4)
            else:
                scored_map[pid] = {
                    'product_id': pid,
                    'score': exp_score,
                    'view_count': 0,
                    'total_viewing_ms': 0,
                    'reason': reason,
                }

    _merge_expansion(cat_hits, 'same_category')
    _merge_expansion(store_hits, 'same_store')
    _merge_expansion(crowd_hits, 'crowd_popular')
    _merge_expansion(search_hits, 'search_discovery')

    final_list = sorted(scored_map.values(), key=lambda x: -x['score'])
    return final_list[:MAX_RESULTS]

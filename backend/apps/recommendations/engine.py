# SPDX-License-Identifier: AGPL-3.0-only
"""Rule-based personalization scoring engine.

Reads ActivityEvent rows for a given subject and produces a ranked product list.

Scoring formula (all weights are tunable):
  score = view_count        × W_VIEW
        + viewing_minutes   × W_TIME
        + recency_factor    × W_RECENCY
        + search_boost      (if user searched then viewed this product)
        + intent_boost      (if view_count >= INTENT_THRESHOLD)

intent_boost fires when the user has viewed the same product many times
without purchasing — the primary use case for this module.

No catalog or order data is loaded here; product_id strings are returned as-is.
The caller is responsible for fetching product details from the catalog.
"""
import math
from datetime import timedelta
from django.utils import timezone
from apps.activity.models import ActivityEvent, ActivityPreference
from apps.activity.storage import storage
from apps.activity.collector import consent_scope

# ── Scoring weights ──────────────────────────────────────────────────────────
W_VIEW = 1.0        # points per product view event
W_TIME = 2.0        # points per minute of viewing time
W_RECENCY = 3.0     # maximum recency bonus (decays linearly over retention window)
W_SEARCH = 1.5      # bonus when a search preceded a product view (search relevance)
INTENT_BOOST = 5.0  # bonus when view_count >= INTENT_THRESHOLD
INTENT_THRESHOLD = 3  # number of views to trigger intent boost
MAX_RESULTS = 20    # hard cap on returned items
LOOKBACK_DAYS = 30  # rolling window; must be <= activity.retention_days


def _reason(view_count: int, viewing_ms: int, days_ago: float, search_boosted: bool) -> str:
    """Return a human-readable primary signal label for this product."""
    if view_count >= INTENT_THRESHOLD:
        return 'repeat_view'
    if viewing_ms >= 120_000:   # 2 minutes+
        return 'long_view'
    if search_boosted:
        return 'search_related'
    if days_ago <= 2:
        return 'recent_view'
    return 'viewed'


def _has_valid_consent(subject_id: str) -> bool:
    """Return True only when the user has an active, in-scope consent record.

    Per plan §8: 'Luôn kiểm tra ActivityPreference.consent == True trước khi truy vấn data.'
    """
    try:
        with storage():
            pref = ActivityPreference.objects.filter(subject_id=subject_id).first()
            return bool(pref and pref.consent and pref.scope == consent_scope())
    except Exception:
        return False


def compute_scores(subject_id: str) -> list[dict]:
    """Compute recommendation scores for all products viewed by subject_id.

    Returns [] immediately if the user has not given (or has revoked) consent.

    Returns a list of dicts sorted by descending score:
        [{'product_id': str, 'score': float, 'view_count': int,
          'total_viewing_ms': int, 'reason': str}, ...]

    Reads from the activity SQLite database via the storage() context manager.
    Never raises; returns [] when there is no data or storage is unavailable.
    """
    # ── Consent gate (plan §8) ───────────────────────────────────────────────
    if not _has_valid_consent(subject_id):
        return []

    cutoff = timezone.now() - timedelta(days=LOOKBACK_DAYS)

    try:
        with storage():
            events = list(
                ActivityEvent.objects.filter(
                    subject_id=subject_id,
                    type__in=['PRODUCT_VIEW_HISTORY', 'PRODUCT_VIEWING_TIME', 'SEARCH_HISTORY'],
                    received_at__gte=cutoff,
                ).values('type', 'target_id', 'search_text', 'duration_ms', 'occurred_at')
            )
    except Exception:
        return []

    if not events:
        return []

    # ── Extract search terms (for search_relevance signal) ───────────────────
    # Build a set of lowercased search terms the user typed in this window.
    # We'll use this to detect "searched then viewed" correlations.
    search_terms: set[str] = set()
    for event in events:
        if event['type'] == 'SEARCH_HISTORY' and event['search_text']:
            search_terms.add(event['search_text'].lower())

    # ── Aggregate per product ────────────────────────────────────────────────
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

    # ── Score each product ───────────────────────────────────────────────────
    now = timezone.now()
    scored = []
    for pid, s in stats.items():
        days_ago = (now - s['last_seen']).total_seconds() / 86400 if s['last_seen'] else LOOKBACK_DAYS
        # Linear recency decay: 1.0 when just seen, 0.0 at LOOKBACK_DAYS
        recency = max(0.0, 1.0 - days_ago / LOOKBACK_DAYS)
        viewing_minutes = s['time_ms'] / 60_000

        # Search relevance: did the user search for something related to this product?
        # Simple heuristic: check if any search term is a substring of the product_id
        # (In production, this would match against product name/category from catalog)
        search_boosted = any(term in pid.lower() for term in search_terms) if search_terms else False

        score = (
            s['views'] * W_VIEW
            + viewing_minutes * W_TIME
            + recency * W_RECENCY
        )
        if search_boosted:
            score += W_SEARCH
        if s['views'] >= INTENT_THRESHOLD:
            score += INTENT_BOOST

        scored.append({
            'product_id': pid,
            'score': round(score, 4),
            'view_count': s['views'],
            'total_viewing_ms': s['time_ms'],
            'reason': _reason(s['views'], s['time_ms'], days_ago, search_boosted),
        })

    scored.sort(key=lambda x: -x['score'])
    return scored[:MAX_RESULTS]

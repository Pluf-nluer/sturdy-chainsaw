# SPDX-License-Identifier: AGPL-3.0-only
"""GraphQL schema for the recommendations app.

Exposes:
  myRecommendations(limit: Int)  — authenticated user fetches their own list
  refreshMyRecommendations       — mutation to trigger a recompute
"""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import services


class RecommendationItem(graphene.ObjectType):
    """One scored product recommendation."""
    product_id = graphene.String(required=True)
    score = graphene.Float(required=True)
    view_count = graphene.Int(required=True)
    total_viewing_ms = graphene.Int(required=True)
    # 'repeat_view' | 'long_view' | 'recent_view' | 'viewed'
    reason = graphene.String(required=True)
    computed_at = graphene.String(required=True)


class RecommendationResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    items = graphene.List(graphene.NonNull(RecommendationItem), required=True)
    count = graphene.Int(required=True)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


class RecommendationQuery(graphene.ObjectType):
    """Owner-only recommendation queries."""

    my_recommendations = graphene.Field(
        RecommendationResult,
        limit=graphene.Int(),
        required=True,
        description='Return the authenticated user\'s cached product recommendations.',
    )

    @staticmethod
    def resolve_my_recommendations(root, info, limit=None):
        try:
            from apps.accounts.services import require_user
            user = require_user(info.context)
            kwargs = {'limit': limit} if limit is not None else {}
            data = services.fetch(user, **kwargs)
            items = [RecommendationItem(**{
                'product_id': i['productId'],
                'score': i['score'],
                'view_count': i['viewCount'],
                'total_viewing_ms': i['totalViewingMs'],
                'reason': i['reason'],
                'computed_at': i['computedAt'],
            }) for i in data['items']]
            return RecommendationResult(ok=True, items=items, count=data['count'], errors=[])
        except DomainError as error:
            return RecommendationResult(ok=False, items=[], count=0, errors=[error.as_dict()])


# ── Mutation ─────────────────────────────────────────────────────────────────

class RefreshMyRecommendations(graphene.Mutation):
    """Trigger an immediate recompute of the caller's recommendation cache."""

    ok = graphene.Boolean(required=True)
    count = graphene.Int(required=True)
    computed_at = graphene.String()
    errors = graphene.List(graphene.NonNull(IssueType), required=True)

    @staticmethod
    def mutate(root, info):
        try:
            from apps.accounts.services import require_user
            user = require_user(info.context)
            result = services.refresh(user)
            return RefreshMyRecommendations(
                ok=True,
                count=result['count'],
                computed_at=result['computedAt'],
                errors=[],
            )
        except DomainError as error:
            return RefreshMyRecommendations(ok=False, count=0, errors=[error.as_dict()])


class RecommendationMutation(graphene.ObjectType):
    refresh_my_recommendations = RefreshMyRecommendations.Field()

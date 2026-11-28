# SPDX-License-Identifier: AGPL-3.0-only
"""Activity capability and statistics contracts without implicit telemetry writes."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from .services import access_for, statistics_for


class ActivityAccess(graphene.ObjectType):
    """The authenticated caller's eligibility, distinct from data availability."""

    enabled = graphene.Boolean(required=True)
    role = graphene.String(required=True)
    allowed = graphene.Boolean(required=True)
    collection_enabled = graphene.Boolean(required=True)
    statistics_available = graphene.Boolean(required=True)


class ActivityMetrics(graphene.ObjectType):
    """Nullable metric schema; absent data must never be represented by fake zeroes."""

    interaction_count = graphene.Int()
    search_count = graphene.Int()
    product_view_count = graphene.Int()
    product_view_seconds = graphene.Decimal()


class ActivityStatisticsResult(graphene.ObjectType):
    """No available metrics implies ok=false and a stable explanation code."""

    ok = graphene.Boolean(required=True)
    metrics = graphene.Field(ActivityMetrics)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


class ActivityQuery(graphene.ObjectType):
    """Owner-only access status and recorded statistics with explicit unavailable states."""

    my_activity_access = graphene.Field(ActivityAccess, required=True)
    my_activity_statistics = graphene.Field(ActivityStatisticsResult, required=True)

    @staticmethod
    def resolve_my_activity_access(root, info):
        """Read effective eligibility from the current session and module policy."""
        return access_for(info.context)

    @staticmethod
    def resolve_my_activity_statistics(root, info):
        """Do not return success or numeric metrics without a collection source."""
        try:
            metrics = statistics_for(info.context)
            return ActivityStatisticsResult(ok=True, metrics=metrics, errors=[])
        except DomainError as error:
            return ActivityStatisticsResult(ok=False, metrics=None, errors=[error.as_dict()])

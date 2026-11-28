# SPDX-License-Identifier: AGPL-3.0-only
"""Aggregate-only platform and seller reporting contracts; no arbitrary seller/account selector."""
import graphene
from . import services


class ReportStatusCount(graphene.ObjectType):
    status=graphene.String(required=True)
    count=graphene.Int(required=True)


class ReportCurrencyGroup(graphene.ObjectType):
    currency=graphene.String(required=True)
    order_count=graphene.Int(required=True)
    fully_paid_order_count=graphene.Int(required=True)
    partially_charged_order_count=graphene.Int(required=True)
    returned_order_count=graphene.Int(required=True)
    payment_review_order_count=graphene.Int(required=True)
    missing_line_snapshot_count=graphene.Int(required=True)
    missing_paid_line_snapshot_count=graphene.Int(required=True)
    stale_order_count=graphene.Int(required=True)
    observed_gross_value=graphene.Decimal()
    fully_paid_order_gross_value=graphene.Decimal()
    observed_native_charged_amount=graphene.Decimal()
    line_quantity=graphene.Int()
    status_counts=graphene.List(graphene.NonNull(ReportStatusCount),required=True)


class ReportDay(graphene.ObjectType):
    date=graphene.Date(required=True)
    currency_groups=graphene.List(graphene.NonNull(ReportCurrencyGroup),required=True)


class OrderOverview(graphene.ObjectType):
    scope=graphene.String(required=True)
    store_id=graphene.ID()
    date_from=graphene.Date(required=True)
    date_to=graphene.Date(required=True)
    time_zone=graphene.String(required=True)
    time_basis=graphene.String(required=True)
    source=graphene.String(required=True)
    gross_value_basis=graphene.String(required=True)
    generated_at=graphene.DateTime(required=True)
    observed_from=graphene.DateTime()
    observed_to=graphene.DateTime()
    order_count=graphene.Int(required=True)
    intent_count=graphene.Int()
    unresolved_intent_count=graphene.Int()
    rejected_intent_count=graphene.Int()
    demo_handover_count=graphene.Int(required=True)
    sandbox_succeeded_attempt_count=graphene.Int()
    orders_on_cancellation_hold=graphene.Int(required=True)
    coverage_complete=graphene.Boolean(required=True)
    warnings=graphene.List(graphene.NonNull(graphene.String),required=True)
    currency_groups=graphene.List(graphene.NonNull(ReportCurrencyGroup),required=True)
    daily=graphene.List(graphene.NonNull(ReportDay),required=True)
    settlement_verified=graphene.Boolean(required=True)


class ReportingQuery(graphene.ObjectType):
    admin_order_overview=graphene.Field(OrderOverview,date_from=graphene.Date(required=True),date_to=graphene.Date(required=True),required=True)
    my_store_sales_overview=graphene.Field(OrderOverview,date_from=graphene.Date(required=True),date_to=graphene.Date(required=True),required=True)
    @staticmethod
    def resolve_admin_order_overview(root,info,**values):return services.overview(info.context,platform=True,**values)
    @staticmethod
    def resolve_my_store_sales_overview(root,info,**values):return services.overview(info.context,**values)

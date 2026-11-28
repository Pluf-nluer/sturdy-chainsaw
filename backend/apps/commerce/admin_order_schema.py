# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit admin order scope; buyer/seller operations never impersonate owners."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from .order_schema import BuyerOrder, BuyerOrderLine
from . import admin_orders


class PlatformOrderSummary(graphene.ObjectType):
    id=graphene.ID(required=True)
    number=graphene.String()
    state=graphene.String(required=True)
    native_status=graphene.String()
    payment_method=graphene.String(required=True)
    is_paid=graphene.Boolean()
    total=graphene.Field(Money,required=True)
    buyer_name=graphene.String(required=True)
    buyer_username=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    observed_at=graphene.DateTime()
    attention_reasons=graphene.List(graphene.NonNull(graphene.String),required=True)


class PlatformOrderSeller(graphene.ObjectType):
    is_demo=graphene.Boolean(required=True)
    source=graphene.String(required=True)
    id=graphene.ID(required=True)
    store_name=graphene.String(required=True)
    seller_name=graphene.String(required=True)
    status=graphene.String(required=True)
    quantity=graphene.Int(required=True)
    carrier=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    lines=graphene.List(graphene.NonNull(BuyerOrderLine),required=True)


class PlatformOrder(PlatformOrderSummary):
    client_reference=graphene.UUID(required=True)
    failure_code=graphene.String(required=True)
    order=graphene.Field(BuyerOrder)
    sellers=graphene.List(graphene.NonNull(PlatformOrderSeller),required=True)
    can_manage_cancellations=graphene.Boolean(required=True)
    can_manage_shipments=graphene.Boolean(required=True)


class PlatformOrderPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(PlatformOrderSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class PlatformOrderCounts(graphene.ObjectType):
    total=graphene.Int(required=True)
    pending=graphene.Int(required=True)
    review_required=graphene.Int(required=True)
    unconfirmed=graphene.Int(required=True)
    canceled=graphene.Int(required=True)


class AdminOrderQuery(graphene.ObjectType):
    admin_platform_orders=graphene.Field(PlatformOrderPage,first=graphene.Int(),before_id=graphene.ID(),state=graphene.String(),native_status=graphene.String(),search=graphene.String(),required=True)
    admin_platform_order=graphene.Field(PlatformOrder,id=graphene.ID(required=True),required=True)
    admin_platform_order_summary=graphene.Field(PlatformOrderCounts,required=True)
    @staticmethod
    def resolve_admin_platform_orders(root,info,**values):return admin_orders.listing(info.context,**values)
    @staticmethod
    def resolve_admin_platform_order(root,info,**values):return admin_orders.detail(info.context,**values)
    @staticmethod
    def resolve_admin_platform_order_summary(root,info):return admin_orders.summary(info.context)


class RefreshPlatformOrder(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    ok=graphene.Boolean(required=True)
    order=graphene.Field(PlatformOrder)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:return RefreshPlatformOrder(ok=True,order=admin_orders.refresh(info.context,**values),errors=[])
        except DomainError as error:return RefreshPlatformOrder(ok=False,order=None,errors=[error.as_dict()])


class AdminOrderMutation(graphene.ObjectType):
    admin_refresh_platform_order=RefreshPlatformOrder.Field()

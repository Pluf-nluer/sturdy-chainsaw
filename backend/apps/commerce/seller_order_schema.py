# SPDX-License-Identifier: AGPL-3.0-only
"""Private seller order slices, explicit demo processing and buyer-safe progress."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from .order_schema import BuyerOrderLine
from . import seller_orders


class SellerOrder(graphene.ObjectType):
    delivery_revision=graphene.Int(required=True)
    selected_carrier_code=graphene.String(required=True)
    selected_carrier_name=graphene.String(required=True)
    delivery_option_name=graphene.String(required=True)
    delivery_instructions=graphene.String(required=True)
    delivery_fee_notice=graphene.String(required=True)
    delivery_fee_payer=graphene.String(required=True)
    handover_reference=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    item_count=graphene.Int(required=True)
    carrier_fee_external=graphene.Boolean(required=True)
    carrier=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    display_status=graphene.String(required=True)
    shipping_fee=graphene.Decimal()
    shipping_currency=graphene.String(required=True)
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    store_id=graphene.ID(required=True)
    number=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    snapshot_revision=graphene.Int(required=True)
    has_snapshot=graphene.Boolean(required=True)
    lines=graphene.List(graphene.NonNull(BuyerOrderLine),required=True)
    native_status=graphene.String(required=True)
    observed_at=graphene.DateTime()
    source=graphene.String(required=True)
    line_source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    native_write_performed=graphene.Boolean(required=True)
    hold_reasons=graphene.List(graphene.NonNull(graphene.String),required=True)
    can_advance=graphene.Boolean(required=True)
    shipment_id=graphene.ID()


class SellerOrdersPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(SellerOrder),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class SellerWorkEvent(graphene.ObjectType):
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    snapshot_revision=graphene.Int(required=True)
    snapshot=GenericScalar(required=True)
    message=graphene.String(required=True)
    internal_note=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class BuyerSellerProgressEvent(graphene.ObjectType):
    status=graphene.String(required=True)
    message=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)


class BuyerSellerProgress(graphene.ObjectType):
    carrier_fee_external=graphene.Boolean(required=True)
    tracking_url=graphene.String()
    carrier=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    display_status=graphene.String(required=True)
    shipping_fee=graphene.Decimal()
    shipping_currency=graphene.String(required=True)
    store_id=graphene.ID(required=True)
    store_name=graphene.String(required=True)
    status=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    source=graphene.String(required=True)
    shipment_id=graphene.ID()
    events=graphene.List(graphene.NonNull(BuyerSellerProgressEvent),required=True)


class SellerOrderSummary(graphene.ObjectType):
    total=graphene.Int(required=True)
    new=graphene.Int(required=True)
    preparing=graphene.Int(required=True)
    ready=graphene.Int(required=True)
    handed_over=graphene.Int(required=True)
    review_required=graphene.Int(required=True)


class SellerOrderQuery(graphene.ObjectType):
    my_seller_order_summary=graphene.Field(SellerOrderSummary,required=True)
    @staticmethod
    def resolve_my_seller_order_summary(root,info):return seller_orders.summary(info.context)

    my_seller_orders=graphene.Field(SellerOrdersPage,first=graphene.Int(),before_id=graphene.ID(),status=graphene.String(),search=graphene.String(),required=True)
    my_seller_order=graphene.Field(SellerOrder,id=graphene.ID(required=True),required=True)
    my_seller_order_history=graphene.List(graphene.NonNull(SellerWorkEvent),id=graphene.ID(required=True),required=True)
    my_order_seller_progress=graphene.List(graphene.NonNull(BuyerSellerProgress),order_id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_my_seller_orders(root,info,**values):return seller_orders.listing(info.context,**values)
    @staticmethod
    def resolve_my_seller_order(root,info,**values):return seller_orders.detail(info.context,**values)
    @staticmethod
    def resolve_my_seller_order_history(root,info,**values):return seller_orders.history(info.context,**values)
    @staticmethod
    def resolve_my_order_seller_progress(root,info,**values):return seller_orders.buyer_progress(info.context,**values)


class SellerOrderOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    order=graphene.Field(SellerOrder)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class RefreshMySellerOrder(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    Output=SellerOrderOperation
    @staticmethod
    def mutate(root,info,**values):
        try:return SellerOrderOperation(ok=True,changed=False,order=seller_orders.refresh(info.context,**values),errors=[])
        except DomainError as error:return SellerOrderOperation(ok=False,changed=False,order=None,errors=[error.as_dict()])


class AdvanceMySellerOrder(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_snapshot_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        demo_accepted=graphene.Boolean(required=True)
        message=graphene.String(default_value='')
        internal_note=graphene.String(default_value='')
        carrier=graphene.String(default_value='')
        tracking_number=graphene.String(default_value='')
    Output=SellerOrderOperation
    @staticmethod
    def mutate(root,info,**values):
        try:
            order,changed=seller_orders.advance(info.context,**values)
            return SellerOrderOperation(ok=True,changed=changed,order=order,errors=[])
        except DomainError as error:return SellerOrderOperation(ok=False,changed=False,order=None,errors=[error.as_dict()])


class SellerOrderMutation(graphene.ObjectType):
    refresh_my_seller_order=RefreshMySellerOrder.Field()
    advance_my_seller_order=AdvanceMySellerOrder.Field()

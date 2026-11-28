# SPDX-License-Identifier: AGPL-3.0-only
"""Separate buyer, seller and courier-operator contracts; contacts are never public."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from . import fuzcake_delivery as service


class FuzcakeDeliveryEventView(graphene.ObjectType):
    status=graphene.String(required=True)
    kind=graphene.String(required=True)
    revision=graphene.Int(required=True)
    display_name=graphene.String(required=True)
    fee=graphene.Field(Money,required=True)
    fee_finalized=graphene.Boolean(required=True)
    location=graphene.String(required=True)
    message=graphene.String(required=True)
    occurred_at=graphene.DateTime(required=True)
    recorded_at=graphene.DateTime(required=True)


class FuzcakeDeliveryView(graphene.ObjectType):
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    entitlement_id=graphene.ID(required=True)
    store_name=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    delivery_revision=graphene.Int(required=True)
    fee=graphene.Field(Money,required=True)
    fee_finalized=graphene.Boolean(required=True)
    fee_payer=graphene.String(required=True)
    fee_notice=graphene.String(required=True)
    source=graphene.String(required=True)
    is_fuzcake=graphene.Boolean(required=True)
    carrier_verified=graphene.Boolean(required=True)
    native_fulfillment_created=graphene.Boolean(required=True)
    shipment_id=graphene.ID()
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)
    events=graphene.List(graphene.NonNull(FuzcakeDeliveryEventView),required=True)


class SellerFuzcakeDelivery(FuzcakeDeliveryView):
    pickup_address=GenericScalar(required=True)


class OperatorFuzcakeDelivery(SellerFuzcakeDelivery):
    destination=GenericScalar(required=True)
    tariff=GenericScalar(required=True)


class FuzcakeDeliveryPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(FuzcakeDeliveryView),required=True)
    total_count=graphene.Int(required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class SellerFuzcakeDeliveryPage(FuzcakeDeliveryPage):
    items=graphene.List(graphene.NonNull(SellerFuzcakeDelivery),required=True)


class OperatorFuzcakeDeliveryPage(FuzcakeDeliveryPage):
    items=graphene.List(graphene.NonNull(OperatorFuzcakeDelivery),required=True)


class FuzcakeDeliverySummary(graphene.ObjectType):
    total=graphene.Int(required=True)
    requested=graphene.Int(required=True)
    active=graphene.Int(required=True)
    exceptions=graphene.Int(required=True)
    delivered=graphene.Int(required=True)
    returned=graphene.Int(required=True)
    canceled=graphene.Int(required=True)


def page_arguments():
    return dict(first=graphene.Int(),before_id=graphene.ID(),order_id=graphene.ID(),status=graphene.String(),search=graphene.String())


class FuzcakeDeliveryQuery(graphene.ObjectType):
    my_fuzcake_deliveries=graphene.Field(FuzcakeDeliveryPage,required=True,**page_arguments())
    my_fuzcake_delivery=graphene.Field(FuzcakeDeliveryView,id=graphene.ID(required=True),required=True)
    my_seller_fuzcake_deliveries=graphene.Field(SellerFuzcakeDeliveryPage,required=True,**page_arguments())
    my_seller_fuzcake_delivery=graphene.Field(SellerFuzcakeDelivery,id=graphene.ID(required=True),required=True)
    admin_fuzcake_deliveries=graphene.Field(OperatorFuzcakeDeliveryPage,required=True,**page_arguments())
    admin_fuzcake_delivery=graphene.Field(OperatorFuzcakeDelivery,id=graphene.ID(required=True),required=True)
    admin_fuzcake_delivery_summary=graphene.Field(FuzcakeDeliverySummary,required=True)

    @staticmethod
    def resolve_my_fuzcake_deliveries(root,info,**values):return service.listing(info.context,**values)
    @staticmethod
    def resolve_my_fuzcake_delivery(root,info,**values):return service.detail(info.context,**values)
    @staticmethod
    def resolve_my_seller_fuzcake_deliveries(root,info,**values):return service.listing(info.context,side='seller',**values)
    @staticmethod
    def resolve_my_seller_fuzcake_delivery(root,info,**values):return service.detail(info.context,side='seller',**values)
    @staticmethod
    def resolve_admin_fuzcake_deliveries(root,info,**values):return service.listing(info.context,side='operator',**values)
    @staticmethod
    def resolve_admin_fuzcake_delivery(root,info,**values):return service.detail(info.context,side='operator',**values)
    @staticmethod
    def resolve_admin_fuzcake_delivery_summary(root,info):return service.summary(info.context)


class FuzcakeDeliveryResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    recorded=graphene.Boolean(required=True)
    delivery=graphene.Field(SellerFuzcakeDelivery)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class OperatorFuzcakeDeliveryResult(FuzcakeDeliveryResult):
    delivery=graphene.Field(OperatorFuzcakeDelivery)


def execute(operation,result_type,request,**values):
    try:
        row,recorded=operation(request,**values)
        return result_type(ok=True,recorded=recorded,delivery=row,errors=[])
    except DomainError as error:
        return result_type(ok=False,recorded=False,delivery=None,errors=[error.as_dict()])


class RequestMyFuzcakePickup(graphene.Mutation):
    class Arguments:
        entitlement_id=graphene.ID(required=True)
        pickup_address_id=graphene.Int(required=True)
        expected_address_updated_at=graphene.DateTime(required=True)
        expected_revision=graphene.Int(required=True)
        expected_snapshot_revision=graphene.Int(required=True)
        client_reference=graphene.UUID(required=True)
    Output=FuzcakeDeliveryResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.request_pickup,FuzcakeDeliveryResult,info.context,**values)


class CancelMyFuzcakePickup(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        client_reference=graphene.UUID(required=True)
    Output=FuzcakeDeliveryResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.cancel,FuzcakeDeliveryResult,info.context,**values)


class UpdateAdminFuzcakeDelivery(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        client_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        fee=graphene.Decimal()
        location=graphene.String(default_value='')
        message=graphene.String(default_value='')
        occurred_at=graphene.DateTime()
        correction=graphene.Boolean(default_value=False)
    Output=OperatorFuzcakeDeliveryResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.update,OperatorFuzcakeDeliveryResult,info.context,**values)


class FuzcakeDeliveryMutation(graphene.ObjectType):
    request_my_fuzcake_pickup=RequestMyFuzcakePickup.Field()
    cancel_my_fuzcake_pickup=CancelMyFuzcakePickup.Field()
    update_admin_fuzcake_delivery=UpdateAdminFuzcakeDelivery.Field()

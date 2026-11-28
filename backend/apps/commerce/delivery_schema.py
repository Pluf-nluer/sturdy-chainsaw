# SPDX-License-Identifier: AGPL-3.0-only
"""Private fulfillment views and explicit buyer receipt statements."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import delivery


class OrderShipmentLine(graphene.ObjectType):
    product_name=graphene.String(required=True)
    variant_name=graphene.String(required=True)
    sku=graphene.String()
    quantity=graphene.Int(required=True)
    shipping_required=graphene.Boolean(required=True)


class OrderShipment(graphene.ObjectType):
    reference=graphene.String(required=True)
    status=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    lines=graphene.List(graphene.NonNull(OrderShipmentLine),required=True)


class BuyerOrderDelivery(graphene.ObjectType):
    id=graphene.ID(required=True)
    revision=graphene.Int(required=True)
    order_status=graphene.String(required=True)
    order_updated_at=graphene.DateTime(required=True)
    shipping_method=graphene.String()
    source=graphene.String(required=True)
    observed_at=graphene.DateTime(required=True)
    can_confirm_receipt=graphene.Boolean(required=True)
    confirmation_issues=graphene.List(graphene.NonNull(graphene.String),required=True)
    shipments=graphene.List(graphene.NonNull(OrderShipment),required=True)


class BuyerOrderReceipt(graphene.ObjectType):
    source=graphene.String(required=True)
    id=graphene.ID(required=True)
    client_reference=graphene.UUID(required=True)
    delivery_revision=graphene.Int(required=True)
    confirmed_at=graphene.DateTime(required=True)
    order_status_at_confirmation=graphene.String(required=True)
    order_updated_at=graphene.DateTime(required=True)


class DeliveryQuery(graphene.ObjectType):
    my_order_delivery=graphene.Field(BuyerOrderDelivery,id=graphene.ID(required=True))
    my_order_receipt=graphene.Field(BuyerOrderReceipt,id=graphene.ID(required=True))
    @staticmethod
    def resolve_my_order_delivery(root,info,**values):return delivery.get(info.context,**values)
    @staticmethod
    def resolve_my_order_receipt(root,info,**values):return delivery.get_receipt(info.context,**values)


class RefreshMyOrderDelivery(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    ok=graphene.Boolean(required=True)
    delivery=graphene.Field(BuyerOrderDelivery)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:return RefreshMyOrderDelivery(ok=True,delivery=delivery.refresh(info.context,**values),errors=[])
        except DomainError as error:return RefreshMyOrderDelivery(ok=False,delivery=None,errors=[error.as_dict()])


class ConfirmMyOrderReceived(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_delivery_revision=graphene.Int(required=True)
        received=graphene.Boolean(required=True)
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    receipt=graphene.Field(BuyerOrderReceipt)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:
            receipt,changed=delivery.confirm(info.context,**values)
            return ConfirmMyOrderReceived(ok=True,changed=changed,receipt=receipt,errors=[])
        except DomainError as error:return ConfirmMyOrderReceived(ok=False,changed=False,receipt=None,errors=[error.as_dict()])


class DeliveryMutation(graphene.ObjectType):
    refresh_my_order_delivery=RefreshMyOrderDelivery.Field()
    confirm_my_order_received=ConfirmMyOrderReceived.Field()

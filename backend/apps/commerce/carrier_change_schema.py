# SPDX-License-Identifier: AGPL-3.0-only
"""Private buyer/seller delivery agreements with explicit participant decisions."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import carrier_changes as service


class CarrierChangeArrangement(graphene.ObjectType):
    option_name = graphene.String(required=True)
    carrier_code = graphene.String(required=True)
    carrier_name = graphene.String(required=True)
    fee_payer = graphene.String(required=True)
    fee_notice = graphene.String(required=True)
    instructions = graphene.String(required=True)


class CarrierChangeEvent(graphene.ObjectType):
    status = graphene.String(required=True)
    display_name = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)


class CarrierChange(graphene.ObjectType):
    id = graphene.ID(required=True)
    order_id = graphene.ID(required=True)
    entitlement_id = graphene.ID(required=True)
    store_id = graphene.ID(required=True)
    store_name = graphene.String(required=True)
    status = graphene.String(required=True)
    revision = graphene.Int(required=True)
    base_delivery_revision = graphene.Int(required=True)
    applied_delivery_revision = graphene.Int()
    reason = graphene.String(required=True)
    previous = graphene.Field(CarrierChangeArrangement,required=True)
    proposed = graphene.Field(CarrierChangeArrangement,required=True)
    requested_by = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)
    decided_at = graphene.DateTime()
    events = graphene.List(graphene.NonNull(CarrierChangeEvent),required=True)


class CarrierChangePage(graphene.ObjectType):
    items = graphene.List(graphene.NonNull(CarrierChange),required=True)
    total_count = graphene.Int(required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class CarrierChangeQuery(graphene.ObjectType):
    my_carrier_change = graphene.Field(CarrierChange,id=graphene.ID(required=True),required=True)
    my_seller_carrier_change = graphene.Field(CarrierChange,id=graphene.ID(required=True),required=True)
    my_carrier_changes = graphene.Field(CarrierChangePage,first=graphene.Int(),before_id=graphene.ID(),order_id=graphene.ID(),status=graphene.String(),required=True)
    my_seller_carrier_changes = graphene.Field(CarrierChangePage,first=graphene.Int(),before_id=graphene.ID(),order_id=graphene.ID(),status=graphene.String(),required=True)

    @staticmethod
    def resolve_my_carrier_change(root,info,**values):return service.detail(info.context,**values)
    @staticmethod
    def resolve_my_seller_carrier_change(root,info,**values):return service.detail(info.context,seller=True,**values)
    @staticmethod
    def resolve_my_carrier_changes(root,info,**values):return service.listing(info.context,**values)
    @staticmethod
    def resolve_my_seller_carrier_changes(root,info,**values):return service.listing(info.context,seller=True,**values)


class CarrierChangeResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    recorded = graphene.Boolean(required=True)
    change = graphene.Field(CarrierChange)
    errors = graphene.List(graphene.NonNull(IssueType),required=True)


def execute(operation,request,**values):
    try:
        row,recorded = operation(request,**values)
        return CarrierChangeResult(ok=True,recorded=recorded,change=row,errors=[])
    except DomainError as error:
        return CarrierChangeResult(ok=False,recorded=False,change=None,errors=[error.as_dict()])


class RequestMySellerCarrierChange(graphene.Mutation):
    class Arguments:
        entitlement_id = graphene.ID(required=True)
        option_id = graphene.ID(required=True)
        expected_option_revision = graphene.Int(required=True)
        expected_delivery_revision = graphene.Int(required=True)
        reason = graphene.String(required=True)
        client_reference = graphene.UUID(required=True)
    Output = CarrierChangeResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.propose,info.context,**values)


class RespondMyCarrierChange(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
        accept = graphene.Boolean(required=True)
    Output = CarrierChangeResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.decide,info.context,**values)


class WithdrawMySellerCarrierChange(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
    Output = CarrierChangeResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.decide,info.context,withdraw=True,**values)


class CarrierChangeMutation(graphene.ObjectType):
    request_my_seller_carrier_change = RequestMySellerCarrierChange.Field()
    respond_my_carrier_change = RespondMyCarrierChange.Field()
    withdraw_my_seller_carrier_change = WithdrawMySellerCarrierChange.Field()

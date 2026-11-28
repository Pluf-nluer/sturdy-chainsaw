# SPDX-License-Identifier: AGPL-3.0-only
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import Result,execute
from . import seller_delivery as s
from apps.notifications.schema import numeric
from .carrier_change_schema import CarrierChangeQuery, CarrierChangeMutation
from .fuzcake_delivery_schema import FuzcakeDeliveryQuery, FuzcakeDeliveryMutation


class SellerDeliveryInput(graphene.InputObjectType):
    name=graphene.String(required=True)
    carrier_code=graphene.String(required=True)
    fee_payer=graphene.String(required=True)
    instructions=graphene.String(required=True)
    active=graphene.Boolean(required=True)


class SellerDeliveryQuery(CarrierChangeQuery,FuzcakeDeliveryQuery,graphene.ObjectType):
    official_delivery_carriers=GenericScalar(required=True)
    my_store_delivery_options=GenericScalar(required=True)
    my_checkout_seller_delivery=GenericScalar(auction_offer_id=graphene.UUID(),required=True)
    my_order_seller_delivery=GenericScalar(order_id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_official_delivery_carriers(root,info):return list(s.available_carriers().values())
    @staticmethod
    def resolve_my_store_delivery_options(root,info):return s.mine(info.context)
    @staticmethod
    def resolve_my_checkout_seller_delivery(root,info,**values):return s.choices(info.context,**values)
    @staticmethod
    def resolve_my_order_seller_delivery(root,info,order_id):return s.order_choices(info.context,numeric(order_id))


class SaveMyDeliveryOption(graphene.Mutation):
    class Arguments:
        code=graphene.String(required=True)
        expected_revision=graphene.Int(required=True)
        input=SellerDeliveryInput(required=True)
    Output=Result
    @staticmethod
    def mutate(root,info,**values):return execute(s.save,request=info.context,**values)


class SelectMySellerDelivery(graphene.Mutation):
    class Arguments:
        auction_offer_id=graphene.UUID()
        option_id=graphene.ID(required=True)
        expected_revision=graphene.Int(required=True)
    Output=Result
    @staticmethod
    def mutate(root,info,option_id,**values):return execute(s.select,request=info.context,option_id=numeric(option_id),**values)


class SellerDeliveryMutation(CarrierChangeMutation,FuzcakeDeliveryMutation,graphene.ObjectType):
    save_my_delivery_option=SaveMyDeliveryOption.Field()
    select_my_seller_delivery=SelectMySellerDelivery.Field()

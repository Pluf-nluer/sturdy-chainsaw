# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-safe simulated timelines and permissioned administration API."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from . import demo_shipping as demo


class DemoShipmentEventType(graphene.ObjectType):
    evidence_reference=graphene.UUID()
    id=graphene.ID(required=True)
    revision=graphene.Int(required=True)
    status=graphene.String(required=True)
    location=graphene.String(required=True)
    message=graphene.String(required=True)
    occurred_at=graphene.DateTime(required=True)
    recorded_at=graphene.DateTime(required=True)
    actor_id=graphene.ID()


class DemoShipmentType(graphene.ObjectType):
    carrier_verified=graphene.Boolean(required=True)
    native_fulfillment_created=graphene.Boolean(required=True)
    store_id=graphene.ID()
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    carrier=graphene.String(required=True)
    tracking_number=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)
    events=graphene.List(graphene.NonNull(DemoShipmentEventType),required=True)


class DemoOrderSummary(graphene.ObjectType):
    id=graphene.ID(required=True)
    number=graphene.String(required=True)
    status=graphene.String(required=True)
    total=graphene.Field(Money,required=True)


class DemoOrderPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(DemoOrderSummary),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class DemoShippingQuery(graphene.ObjectType):
    admin_demo_orders=graphene.Field(DemoOrderPage,first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_demo_shipments=graphene.List(graphene.NonNull(DemoShipmentType),order_id=graphene.ID(required=True),required=True)
    my_demo_shipments=graphene.List(graphene.NonNull(DemoShipmentType),order_id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_admin_demo_orders(root,info,**values):return demo.admin_orders(info.context,**values)
    @staticmethod
    def resolve_admin_demo_shipments(root,info,**values):return demo.listing(info.context,admin=True,**values)
    @staticmethod
    def resolve_my_demo_shipments(root,info,**values):return demo.listing(info.context,**values)


class DemoShipmentResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    shipment=graphene.Field(DemoShipmentType)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,request,**values):
    try:
        shipment,changed=fn(request,**values)
        return DemoShipmentResult(ok=True,changed=changed,shipment=shipment,errors=[])
    except DomainError as error:return DemoShipmentResult(ok=False,changed=False,shipment=None,errors=[error.as_dict()])


class CreateDemoShipment(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        carrier=graphene.String(required=True)
        tracking_number=graphene.String(default_value='')
    Output=DemoShipmentResult
    @staticmethod
    def mutate(root,info,**values):return execute(demo.create,info.context,**values)


class UpdateDemoShipment(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        location=graphene.String(default_value='')
        message=graphene.String(default_value='')
        occurred_at=graphene.DateTime()
    Output=DemoShipmentResult
    @staticmethod
    def mutate(root,info,**values):return execute(demo.update,info.context,**values)


class DemoShippingMutation(graphene.ObjectType):
    admin_create_demo_shipment=CreateDemoShipment.Field()
    admin_update_demo_shipment=UpdateDemoShipment.Field()

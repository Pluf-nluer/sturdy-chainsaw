# SPDX-License-Identifier: AGPL-3.0-only
"""Canonical actual-operations APIs; legacy demo APIs remain provenance-bound."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError, ErrorCode
from apps.auctions import plans, previews
from apps.auctions.schema import AuctionConfigurationInput, PlanOperation, execute as plan_execute
from apps.auctions.preview_schema import PublicationOperation, FollowOperation, PublicPreviewPage, PublicAuctionPreview, AuctionFollowPage, publication, follow_result
from apps.commerce import demo_shipping as demo, seller_orders
from apps.commerce.demo_shipping_schema import DemoShipmentType, DemoShipmentEventType, DemoOrderPage
from apps.commerce.seller_order_schema import SellerOrderOperation
from apps.grading import returns
from apps.grading.return_schema import ReturnOperation, ReturnPage, GradingReturn, execute as return_execute


class ShipmentRecordEvent(DemoShipmentEventType):
    """Actual operator timeline with role-restricted audit references."""


class ShipmentOrderPage(DemoOrderPage):
    """Minimal native-linked order discovery for operator recordkeeping."""


class ShipmentRecord(DemoShipmentType):
    """Actual operator-reported events; never a carrier booking or native fulfillment assertion."""
    handover_reference=graphene.String()
    events=graphene.List(graphene.NonNull(ShipmentRecordEvent),required=True)


class ShipmentRecordOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    shipment=graphene.Field(ShipmentRecord)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def shipment_execute(fn,request,**values):
    try:
        value,changed=fn(request,**values)
        return ShipmentRecordOperation(ok=True,changed=changed,shipment=value,errors=[])
    except DomainError as error:return ShipmentRecordOperation(ok=False,changed=False,errors=[error.as_dict()])


class CreateAuctionPlan(graphene.Mutation):
    class Arguments:
        product_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        input=AuctionConfigurationInput(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return plan_execute(plans.create,info=info,**values)




class EditAuctionPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        input=AuctionConfigurationInput(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return plan_execute(plans.change,info=info,action='EDIT',**values)




class SubmitAuctionPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return plan_execute(plans.change,info=info,action='SUBMIT',**values)




class CancelAuctionPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return plan_execute(plans.change,info=info,action='CANCEL',**values)




class ReviewAuctionPlan(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        message=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=PlanOperation
    @staticmethod
    def mutate(root,info,decision,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        if decision not in ('APPROVED','NEEDS_INFO','REJECTED','CANCELLED'):
            return PlanOperation(ok=False,changed=False,errors=[DomainError(ErrorCode.VALIDATION_INVALID,'decision').as_dict()])
        return plan_execute(plans.change,info=info,action='ADMIN_CANCEL' if decision=='CANCELLED' else decision,**values)




class PublishAuctionPreview(graphene.Mutation):
    class Arguments:
        plan_id=graphene.ID(required=True)
        expected_plan_revision=graphene.Int(required=True)
        client_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        public_accepted=graphene.Boolean(required=True)
    Output=PublicationOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return publication(previews.publish,info=info,**values)




class WithdrawAuctionPreview(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=PublicationOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return publication(previews.remove,request=info.context,**values)




class HideAuctionPreview(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        reason=graphene.String(required=True)
    Output=PublicationOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return publication(previews.remove,request=info.context,staff=True,**values)




class FollowAuctionPreview(graphene.Mutation):
    class Arguments:
        id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=FollowOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return follow_result(previews.follow,info=info,**values)




class UnfollowAuctionPreview(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    Output=FollowOperation
    @staticmethod
    def mutate(root,info,**values):
        values['mode']='MANUAL'
        return follow_result(previews.unfollow,request=info.context,**values)




class CreateShipmentRecord(graphene.Mutation):
    class Arguments:
        operations_confirmed=graphene.Boolean(required=True)
        evidence_reference=graphene.UUID(required=True)
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        carrier=graphene.String(required=True)
        tracking_number=graphene.String(default_value='')
    Output=ShipmentRecordOperation
    @staticmethod
    def mutate(root,info,**values):
        values['mode']='MANUAL'
        return shipment_execute(demo.create,info.context,**values)




class RecordShipmentProgress(graphene.Mutation):
    class Arguments:
        operations_confirmed=graphene.Boolean(required=True)
        evidence_reference=graphene.UUID(required=True)
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        location=graphene.String(default_value='')
        message=graphene.String(default_value='')
        occurred_at=graphene.DateTime(required=True)
    Output=ShipmentRecordOperation
    @staticmethod
    def mutate(root,info,**values):
        values['mode']='MANUAL'
        return shipment_execute(demo.update,info.context,**values)




class RefreshSellerOrderRecord(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    Output=SellerOrderOperation
    @staticmethod
    def mutate(root,info,**values):
        values['mode']='MANUAL'
        try:return SellerOrderOperation(ok=True,changed=False,order=seller_orders.refresh(info.context,**values),errors=[])
        except DomainError as error:return SellerOrderOperation(ok=False,changed=False,order=None,errors=[error.as_dict()])




class RecordSellerOrderPreparation(graphene.Mutation):
    class Arguments:
        handover_reference=graphene.String(default_value='')
        evidence_reference=graphene.UUID()
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_snapshot_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        message=graphene.String(default_value='')
        internal_note=graphene.String(default_value='')
        carrier=graphene.String(default_value='')
        tracking_number=graphene.String(default_value='')
        shipping_fee=graphene.Decimal()
        shipping_currency=graphene.String(default_value='')
    Output=SellerOrderOperation
    @staticmethod
    def mutate(root,info,**values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        try:
            order,changed=seller_orders.advance(info.context,**values)
            return SellerOrderOperation(ok=True,changed=changed,order=order,errors=[])
        except DomainError as error:return SellerOrderOperation(ok=False,changed=False,order=None,errors=[error.as_dict()])




class RequestGradingReturn(graphene.Mutation):
    class Arguments:
        submission_id = graphene.ID(required=True)
        address_id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_submission_revision = graphene.Int(required=True)
        operations_confirmed = graphene.Boolean(required=True)
        confirm_address = graphene.Boolean(required=True)
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return return_execute(returns.create, info.context, **values)




class ProgressGradingReturn(graphene.Mutation):
    class Arguments:
        evidence_reference=graphene.UUID(required=True)
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        status = graphene.String(required=True)
        observed_at = graphene.DateTime(required=True)
        operations_confirmed = graphene.Boolean(required=True)
        message = graphene.String(required=True)
        location = graphene.String(default_value='')
        carrier = graphene.String(default_value='')
        tracking_number = graphene.String(default_value='')
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return return_execute(returns.update, info.context, staff=True, **values)




class CancelGradingReturn(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        operations_confirmed = graphene.Boolean(required=True)
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return return_execute(returns.update, info.context, status='CANCELLED', **values)




class ConfirmGradingReturn(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        client_reference = graphene.UUID(required=True)
        expected_revision = graphene.Int(required=True)
        operations_confirmed = graphene.Boolean(required=True)
    Output = ReturnOperation

    @staticmethod
    def mutate(root, info, **values):
        values['demo_accepted']=values.pop('operations_confirmed')
        values['mode']='MANUAL'
        return return_execute(returns.update, info.context, status='OWNER_CONFIRMED', **values)




class ManualOperationsMutation(graphene.ObjectType):
    create_my_auction_plan=CreateAuctionPlan.Field()
    edit_my_auction_plan=EditAuctionPlan.Field()
    submit_my_auction_plan=SubmitAuctionPlan.Field()
    cancel_my_auction_plan=CancelAuctionPlan.Field()
    review_auction_plan=ReviewAuctionPlan.Field()
    publish_my_auction_preview=PublishAuctionPreview.Field()
    withdraw_my_auction_preview=WithdrawAuctionPreview.Field()
    hide_auction_preview=HideAuctionPreview.Field()
    follow_auction_preview=FollowAuctionPreview.Field()
    unfollow_my_auction_preview=UnfollowAuctionPreview.Field()
    admin_create_shipment_record=CreateShipmentRecord.Field()
    admin_record_shipment_progress=RecordShipmentProgress.Field()
    refresh_my_seller_order_record=RefreshSellerOrderRecord.Field()
    record_my_seller_order_preparation=RecordSellerOrderPreparation.Field()
    request_my_grading_return=RequestGradingReturn.Field()
    admin_progress_grading_return=ProgressGradingReturn.Field()
    cancel_my_grading_return=CancelGradingReturn.Field()
    confirm_my_grading_return=ConfirmGradingReturn.Field()


class ManualOperationsQuery(graphene.ObjectType):
    auction_previews=graphene.Field(PublicPreviewPage,before_id=graphene.UUID(),search=graphene.String(),currency=graphene.String(),required=True)
    auction_preview=graphene.Field(PublicAuctionPreview,id=graphene.UUID(required=True),required=True)
    my_auction_follows=graphene.Field(AuctionFollowPage,before_id=graphene.ID(),include_unfollowed=graphene.Boolean(default_value=False),required=True)
    admin_shipment_orders=graphene.Field(ShipmentOrderPage,first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_shipment_records=graphene.List(graphene.NonNull(ShipmentRecord),order_id=graphene.ID(required=True),required=True)
    my_shipment_records=graphene.List(graphene.NonNull(ShipmentRecord),order_id=graphene.ID(required=True),required=True)
    my_grading_returns=graphene.Field(ReturnPage,before_id=graphene.ID(),status=graphene.String(),required=True)
    admin_grading_returns=graphene.Field(ReturnPage,before_id=graphene.ID(),status=graphene.String(),required=True)
    my_grading_return=graphene.Field(GradingReturn,id=graphene.ID(required=True),required=True)
    admin_grading_return=graphene.Field(GradingReturn,id=graphene.ID(required=True),required=True)
    @staticmethod
    def resolve_auction_previews(root,info,**values):return previews.listing(info,mode='MANUAL',**values)
    @staticmethod
    def resolve_auction_preview(root,info,**values):return previews.detail(info,mode='MANUAL',**values)
    @staticmethod
    def resolve_my_auction_follows(root,info,**values):return previews.follows(info,mode='MANUAL',**values)
    @staticmethod
    def resolve_admin_shipment_orders(root,info,**values):return demo.admin_orders(info.context,mode='MANUAL',**values)
    @staticmethod
    def resolve_admin_shipment_records(root,info,**values):return demo.listing(info.context,admin=True,mode='MANUAL',**values)
    @staticmethod
    def resolve_my_shipment_records(root,info,**values):return demo.listing(info.context,mode='MANUAL',**values)
    @staticmethod
    def resolve_my_grading_returns(root,info,**values):return returns.listing(info.context,mode='MANUAL',**values)
    @staticmethod
    def resolve_admin_grading_returns(root,info,**values):return returns.listing(info.context,staff=True,mode='MANUAL',**values)
    @staticmethod
    def resolve_my_grading_return(root,info,**values):return returns.detail(info.context,mode='MANUAL',**values)
    @staticmethod
    def resolve_admin_grading_return(root,info,**values):return returns.detail(info.context,staff=True,mode='MANUAL',**values)

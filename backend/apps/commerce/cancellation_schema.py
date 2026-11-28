# SPDX-License-Identifier: AGPL-3.0-only
"""Private cancellation review, separately authorized COD execution and native outcome observation."""
import graphene
from graphene.types.generic import GenericScalar
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import cancellations as service


class Cancellation(graphene.ObjectType):
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    requester_kind=graphene.String(required=True)
    store_id=graphene.ID()
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    reason=graphene.String(required=True)
    message=graphene.String(required=True)
    context=GenericScalar(required=True)
    native_status=graphene.String(required=True)
    native_updated_at=graphene.DateTime(required=True)
    observed_at=graphene.DateTime(required=True)
    attention_reasons=graphene.List(graphene.NonNull(graphene.String),required=True)
    source=graphene.String(required=True)
    native_write_performed=graphene.Boolean(required=True)
    execution_state=graphene.String(required=True)
    closed_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class AdminCancellation(Cancellation):
    requester_id=graphene.ID(required=True)


class CancellationPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(Cancellation),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminCancellationPage(CancellationPage):
    items=graphene.List(graphene.NonNull(AdminCancellation),required=True)


class CancellationEvent(graphene.ObjectType):
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    reason=graphene.String(required=True)
    source=graphene.String(required=True)
    message=graphene.String(required=True)
    revision=graphene.Int(required=True)
    created_at=graphene.DateTime(required=True)


class AdminCancellationEvent(CancellationEvent):
    actor_id=graphene.ID(required=True)
    internal_note=graphene.String(required=True)


class CancellationHistory(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(CancellationEvent),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminCancellationHistory(CancellationHistory):
    items=graphene.List(graphene.NonNull(AdminCancellationEvent),required=True)


class SellerCancellationOrder(graphene.ObjectType):
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    store_id=graphene.ID(required=True)
    number=graphene.String(required=True)
    native_status=graphene.String(required=True)
    order_updated_at=graphene.DateTime(required=True)
    observed_at=graphene.DateTime(required=True)
    can_request=graphene.Boolean(required=True)
    source=graphene.String(required=True)


class SellerCancellationOrders(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(SellerCancellationOrder),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class CancellationQuery(graphene.ObjectType):
    my_order_cancellations=graphene.Field(CancellationPage,status=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_order_cancellations=graphene.Field(AdminCancellationPage,status=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_order_cancellation_history=graphene.Field(CancellationHistory,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_order_cancellation_history=graphene.Field(AdminCancellationHistory,id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    my_seller_cancellation_orders=graphene.Field(SellerCancellationOrders,first=graphene.Int(),before_id=graphene.ID(),required=True)
    @staticmethod
    def resolve_my_order_cancellations(root,info,**values):return service.listing(info.context,**values)
    @staticmethod
    def resolve_admin_order_cancellations(root,info,**values):return service.listing(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_order_cancellation_history(root,info,**values):return service.history(info.context,**values)
    @staticmethod
    def resolve_admin_order_cancellation_history(root,info,**values):return service.history(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_seller_cancellation_orders(root,info,**values):return service.seller_orders(info.context,**values)


class CancellationResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    request=graphene.Field(Cancellation)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,request,**values):
    try:
        row,changed=fn(request,**values)
        return CancellationResult(ok=True,changed=changed,request=row,errors=[])
    except DomainError as error:return CancellationResult(ok=False,changed=False,request=None,errors=[error.as_dict()])


class OpenBuyerCancellation(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_order_updated_at=graphene.DateTime(required=True)
        reason=graphene.String(required=True)
        message=graphene.String(default_value='')
        counterparty_message=graphene.String(default_value='')
        share_with_counterparties=graphene.Boolean(default_value=False)
    Output=CancellationResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.open_request,info.context,**values)


class OpenSellerCancellation(OpenBuyerCancellation):
    class Arguments(OpenBuyerCancellation.Arguments):
        store_id=graphene.ID(required=True)
    @staticmethod
    def mutate(root,info,**values):return execute(service.open_request,info.context,kind='SELLER',**values)


class RefreshCancellation(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
    Output=CancellationResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.observe,info.context,**values)


class AdminRefreshCancellation(RefreshCancellation):
    @staticmethod
    def mutate(root,info,**values):return execute(service.observe,info.context,staff=True,**values)


class ReviewCancellation(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        status=graphene.String(required=True)
        message=graphene.String(required=True)
        internal_note=graphene.String(default_value='')
    Output=CancellationResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.review,info.context,**values)


class WithdrawCancellation(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
    Output=CancellationResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.withdraw,info.context,**values)


class ExecuteCancellation(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_order_updated_at=graphene.DateTime(required=True)
        message=graphene.String(required=True)
        internal_note=graphene.String(default_value='')
    Output=CancellationResult
    @staticmethod
    def mutate(root,info,**values):
        from .cancellation_execution import execute as run
        return execute(run,info.context,**values)


class RefreshSellerCancellationOrder(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        store_id=graphene.ID(required=True)
    ok=graphene.Boolean(required=True)
    order=graphene.Field(SellerCancellationOrder)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)
    @staticmethod
    def mutate(root,info,**values):
        try:return RefreshSellerCancellationOrder(ok=True,order=service.refresh_seller_order(info.context,**values),errors=[])
        except DomainError as error:return RefreshSellerCancellationOrder(ok=False,order=None,errors=[error.as_dict()])


class CancellationMutation(graphene.ObjectType):
    request_my_order_cancellation=OpenBuyerCancellation.Field()
    request_my_seller_order_cancellation=OpenSellerCancellation.Field()
    refresh_my_order_cancellation=RefreshCancellation.Field()
    admin_refresh_order_cancellation=AdminRefreshCancellation.Field()
    admin_review_order_cancellation=ReviewCancellation.Field()
    admin_execute_order_cancellation=ExecuteCancellation.Field()
    withdraw_my_order_cancellation=WithdrawCancellation.Field()
    refresh_my_seller_cancellation_order=RefreshSellerCancellationOrder.Field()

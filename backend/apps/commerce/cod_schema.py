# SPDX-License-Identifier: AGPL-3.0-only
"""Private buyer visibility and permission-separated actual COD cash administration."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from . import cod_collections as service


class CodCashRecord(graphene.ObjectType):
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    amount=graphene.Field(Money,required=True)
    collected_at=graphene.DateTime(required=True)
    message=graphene.String(required=True)
    voided_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    native_payment_updated=graphene.Boolean(required=True)


class AdminCodCashRecord(CodCashRecord):
    recorded_by_id=graphene.ID(required=True)
    evidence_reference=graphene.UUID(required=True)
    receipt_id=graphene.ID(required=True)
    native_updated_at=graphene.DateTime(required=True)


class CodCashEvent(graphene.ObjectType):
    id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    amount=graphene.Field(Money,required=True)
    collected_at=graphene.DateTime(required=True)
    message=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    source=graphene.String(required=True)


class AdminCodCashEvent(CodCashEvent):
    actor_id=graphene.ID(required=True)
    evidence_reference=graphene.UUID(required=True)
    internal_note=graphene.String(required=True)
    native_updated_at=graphene.DateTime(required=True)


class CodCashHistory(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(CodCashEvent),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminCodCashHistory(CodCashHistory):
    items=graphene.List(graphene.NonNull(AdminCodCashEvent),required=True)


class AdminCodCashPage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(AdminCodCashRecord),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class CodQuery(graphene.ObjectType):
    my_order_cod_collection=graphene.Field(CodCashRecord,order_id=graphene.ID(required=True))
    admin_order_cod_collection=graphene.Field(AdminCodCashRecord,order_id=graphene.ID(required=True))
    my_order_cod_collection_history=graphene.Field(CodCashHistory,order_id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_order_cod_collection_history=graphene.Field(AdminCodCashHistory,order_id=graphene.ID(required=True),first=graphene.Int(),before_id=graphene.ID(),required=True)
    admin_cod_collections=graphene.Field(AdminCodCashPage,status=graphene.String(),first=graphene.Int(),before_id=graphene.ID(),required=True)
    @staticmethod
    def resolve_my_order_cod_collection(root,info,**values):return service.get(info.context,**values)
    @staticmethod
    def resolve_admin_order_cod_collection(root,info,**values):return service.get(info.context,staff=True,**values)
    @staticmethod
    def resolve_my_order_cod_collection_history(root,info,**values):return service.history(info.context,**values)
    @staticmethod
    def resolve_admin_order_cod_collection_history(root,info,**values):return service.history(info.context,staff=True,**values)
    @staticmethod
    def resolve_admin_cod_collections(root,info,**values):return service.listing(info.context,**values)


class CodCashResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    collection=graphene.Field(AdminCodCashRecord)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


def execute(fn,request,**values):
    try:
        row,changed=fn(request,**values)
        return CodCashResult(ok=True,changed=changed,collection=row,errors=[])
    except DomainError as error:return CodCashResult(ok=False,changed=False,collection=None,errors=[error.as_dict()])


class RecordCodCash(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_order_updated_at=graphene.DateTime(required=True)
        amount=graphene.String(required=True)
        currency=graphene.String(required=True)
        collected_at=graphene.DateTime(required=True)
        message=graphene.String(required=True)
        evidence_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        internal_note=graphene.String(default_value='')
    Output=CodCashResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.record,info.context,**values)


class VoidCodCash(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        message=graphene.String(required=True)
        evidence_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        incorrect_entry_confirmed=graphene.Boolean(required=True)
        internal_note=graphene.String(default_value='')
    Output=CodCashResult
    @staticmethod
    def mutate(root,info,**values):return execute(service.void,info.context,**values)


class CodMutation(graphene.ObjectType):
    admin_record_cod_collection=RecordCodCash.Field()
    admin_void_cod_collection_entry=VoidCodCash.Field()

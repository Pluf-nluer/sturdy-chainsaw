# SPDX-License-Identifier: AGPL-3.0-only
"""Second-admin COD native posting and private read-only reconciliation metadata."""
import graphene
from apps.accounts.schema import IssueType
from apps.catalog.schema import Money
from apps.core.errors import DomainError
from . import cod_native_posting as service


class CodPosting(graphene.ObjectType):
    id=graphene.ID(required=True)
    order_id=graphene.ID(required=True)
    state=graphene.String(required=True)
    revision=graphene.Int(required=True)
    source=graphene.String(required=True)
    confirmation_source=graphene.String()
    confirmed_at=graphene.DateTime()
    last_observed_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    updated_at=graphene.DateTime(required=True)


class AdminCodPosting(CodPosting):
    actor_id=graphene.ID(required=True)
    collection_id=graphene.ID(required=True)
    collection_revision=graphene.Int(required=True)
    evidence_reference=graphene.UUID(required=True)
    internal_note=graphene.String(required=True)
    transaction_reference=graphene.String(required=True)


class CodPostingQuote(graphene.ObjectType):
    order_id=graphene.ID(required=True)
    collection_id=graphene.ID(required=True)
    collection_revision=graphene.Int(required=True)
    amount=graphene.Field(Money,required=True)
    order_updated_at=graphene.DateTime(required=True)
    observed_at=graphene.DateTime(required=True)


class CodPostingQuery(graphene.ObjectType):
    my_order_cod_native_posting=graphene.Field(CodPosting,order_id=graphene.ID(required=True))
    admin_order_cod_native_posting=graphene.Field(AdminCodPosting,order_id=graphene.ID(required=True))
    @staticmethod
    def resolve_my_order_cod_native_posting(root,info,**values):return service.get(info.context,**values)
    @staticmethod
    def resolve_admin_order_cod_native_posting(root,info,**values):return service.get(info.context,staff=True,**values)


class CodPostingResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    posting=graphene.Field(AdminCodPosting)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class PreviewResult(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    quote=graphene.Field(CodPostingQuote)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class PreviewCodPosting(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
    Output=PreviewResult
    @staticmethod
    def mutate(root,info,**values):
        try:return PreviewResult(ok=True,quote=service.preview(info.context,**values),errors=[])
        except DomainError as error:return PreviewResult(ok=False,quote=None,errors=[error.as_dict()])


class PostCodCash(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_collection_revision=graphene.Int(required=True)
        expected_order_updated_at=graphene.DateTime(required=True)
        evidence_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        record_verified=graphene.Boolean(required=True)
        internal_note=graphene.String(default_value='')
    Output=CodPostingResult
    @staticmethod
    def mutate(root,info,**values):
        try:
            row,changed=service.post(info.context,**values)
            return CodPostingResult(ok=True,changed=changed,posting=row,errors=[])
        except DomainError as error:return CodPostingResult(ok=False,changed=False,posting=None,errors=[error.as_dict()])


class ReconcileCodPosting(graphene.Mutation):
    class Arguments:
        order_id=graphene.ID(required=True)
    Output=CodPostingResult
    @staticmethod
    def mutate(root,info,**values):
        try:
            row,changed=service.reconcile(info.context,staff=True,**values)
            return CodPostingResult(ok=True,changed=changed,posting=row,errors=[])
        except DomainError as error:return CodPostingResult(ok=False,changed=False,posting=None,errors=[error.as_dict()])


class CodPostingMutation(graphene.ObjectType):
    admin_preview_cod_native_posting=PreviewCodPosting.Field()
    admin_post_cod_collection_to_saleor=PostCodCash.Field()
    admin_refresh_cod_native_posting=ReconcileCodPosting.Field()

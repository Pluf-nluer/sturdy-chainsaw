# SPDX-License-Identifier: AGPL-3.0-only
"""Private actual storage contracts, custody and extension API."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import services as s


class StorageContract(graphene.ObjectType):
    fee_basis=graphene.String(required=True)
    terms_version=graphene.String(required=True)
    terms=graphene.String(required=True)
    currency=graphene.String(required=True)
    daily_fee=graphene.String(required=True)
    initial_days=graphene.Int(required=True)
    free_days=graphene.Int(required=True)
    initial_fee=graphene.String(required=True)
    max_extension_days=graphene.Int(required=True)
    max_total_days=graphene.Int(required=True)
    max_extensions=graphene.Int(required=True)
    max_events=graphene.Int(required=True)


class StorageOffer(graphene.ObjectType):
    submission_id=graphene.ID(required=True)
    result_id=graphene.ID(required=True)
    submission_revision=graphene.Int(required=True)
    contract=graphene.Field(StorageContract,required=True)
    terms_digest=graphene.String(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    payment_collected=graphene.Boolean(required=True)


class StorageCard(graphene.ObjectType):
    reference=graphene.String(required=True)
    name=graphene.String(required=True)
    outcome=graphene.String(required=True)
    grade=graphene.String(required=True)
    certificate_number=graphene.String(required=True)
    certificate_verified=graphene.Boolean(required=True)
    @staticmethod
    def resolve_certificate_verified(root,info):return False


class StorageExtension(graphene.ObjectType):
    id=graphene.UUID(required=True)
    days=graphene.Int(required=True)
    fee=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    original_ends_at=graphene.DateTime(required=True)
    proposed_ends_at=graphene.DateTime(required=True)
    message=graphene.String(required=True)
    created_at=graphene.DateTime(required=True)
    closed_at=graphene.DateTime()


class StorageEvent(graphene.ObjectType):
    action=graphene.String(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    extension_id=graphene.UUID()
    ends_at=graphene.DateTime()
    agreed_fee_total=graphene.String(required=True)
    occurred_at=graphene.DateTime(required=True)
    created_at=graphene.DateTime(required=True)
    message=graphene.String(required=True)


class AdminStorageEvent(StorageEvent):
    actor_id=graphene.ID(required=True)
    internal_note=graphene.String(required=True)
    evidence_reference=graphene.UUID()


class StorageHolding(graphene.ObjectType):
    id=graphene.ID(required=True)
    submission_id=graphene.ID(required=True)
    result_id=graphene.ID(required=True)
    status=graphene.String(required=True)
    revision=graphene.Int(required=True)
    currency=graphene.String(required=True)
    agreed_fee_total=graphene.String(required=True)
    total_days=graphene.Int(required=True)
    stored_at=graphene.DateTime()
    ends_at=graphene.DateTime()
    last_observed_at=graphene.DateTime()
    overdue=graphene.Boolean(required=True)
    closed_at=graphene.DateTime()
    private_expires_at=graphene.DateTime()
    created_at=graphene.DateTime(required=True)
    source=graphene.String(required=True)
    is_demo=graphene.Boolean(required=True)
    payment_collected=graphene.Boolean(required=True)
    automatic_overdue_fee=graphene.Boolean(required=True)
    contract=graphene.Field(StorageContract)
    cards=graphene.List(graphene.NonNull(StorageCard))
    extensions=graphene.List(graphene.NonNull(StorageExtension))
    events=graphene.List(graphene.NonNull(StorageEvent))


class AdminStorageHolding(StorageHolding):
    owner_id=graphene.ID(required=True)
    internal_location=graphene.String(required=True)
    events=graphene.List(graphene.NonNull(AdminStorageEvent))


class StoragePage(graphene.ObjectType):
    items=graphene.List(graphene.NonNull(StorageHolding),required=True)
    has_next_page=graphene.Boolean(required=True)
    end_id=graphene.ID()


class AdminStoragePage(StoragePage):
    items=graphene.List(graphene.NonNull(AdminStorageHolding),required=True)


class WarehouseQuery(graphene.ObjectType):
    my_storage_offer=graphene.Field(StorageOffer,submission_id=graphene.ID(required=True),required=True)
    my_storage_holding=graphene.Field(StorageHolding,id=graphene.ID(required=True),required=True)
    my_storage_holdings=graphene.Field(StoragePage,before_id=graphene.ID(),status=graphene.String(),required=True)
    admin_storage_holding=graphene.Field(AdminStorageHolding,id=graphene.ID(required=True),required=True)
    admin_storage_holdings=graphene.Field(AdminStoragePage,before_id=graphene.ID(),status=graphene.String(),required=True)
    @staticmethod
    def resolve_my_storage_offer(root,info,**values):return s.offer(info.context,**values)
    @staticmethod
    def resolve_my_storage_holding(root,info,**values):return s.detail(info.context,**values)
    @staticmethod
    def resolve_my_storage_holdings(root,info,**values):return s.listing(info.context,**values)
    @staticmethod
    def resolve_admin_storage_holding(root,info,**values):return s.detail(info.context,staff=True,**values)
    @staticmethod
    def resolve_admin_storage_holdings(root,info,**values):return s.listing(info.context,staff=True,**values)


class HoldingOperation(graphene.ObjectType):
    ok=graphene.Boolean(required=True)
    changed=graphene.Boolean(required=True)
    holding=graphene.Field(StorageHolding)
    errors=graphene.List(graphene.NonNull(IssueType),required=True)


class AdminHoldingOperation(HoldingOperation):
    holding=graphene.Field(AdminStorageHolding)


def execute(fn,info,output=HoldingOperation,**values):
    try:
        value,changed=fn(info.context,**values)
        return output(ok=True,changed=changed,holding=value,errors=[])
    except DomainError as error:return output(ok=False,changed=False,errors=[error.as_dict()])


class RequestStorage(graphene.Mutation):
    class Arguments:
        submission_id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_submission_revision=graphene.Int(required=True)
        terms_digest=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=HoldingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.create,info,**values)


class ChangeStorage(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        action=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        message=graphene.String(default_value='')
    Output=HoldingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.change,info,**values)


class ProcessStorage(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        action=graphene.String(required=True)
        observed_at=graphene.DateTime(required=True)
        evidence_reference=graphene.UUID(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        message=graphene.String(required=True)
        internal_note=graphene.String(default_value='')
        internal_location=graphene.String(default_value='')
    Output=AdminHoldingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.change,info,output=AdminHoldingOperation,staff=True,**values)


class ExtendStorage(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        days=graphene.Int(required=True)
        accepted_fee=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=HoldingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.extend,info,**values)


class WithdrawStorageExtension(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        extension_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_extension_revision=graphene.Int(required=True)
        operations_confirmed=graphene.Boolean(required=True)
    Output=HoldingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.review_extension,info,decision='WITHDRAWN',**values)


class ReviewStorageExtension(graphene.Mutation):
    class Arguments:
        id=graphene.ID(required=True)
        extension_id=graphene.UUID(required=True)
        client_reference=graphene.UUID(required=True)
        expected_revision=graphene.Int(required=True)
        expected_extension_revision=graphene.Int(required=True)
        decision=graphene.String(required=True)
        operations_confirmed=graphene.Boolean(required=True)
        message=graphene.String(required=True)
        evidence_reference=graphene.UUID(required=True)
    Output=AdminHoldingOperation
    @staticmethod
    def mutate(root,info,**values):return execute(s.review_extension,info,output=AdminHoldingOperation,staff=True,**values)


class WarehouseMutation(graphene.ObjectType):
    request_my_storage_holding=RequestStorage.Field()
    change_my_storage_holding=ChangeStorage.Field()
    admin_process_storage_holding=ProcessStorage.Field()
    request_my_storage_extension=ExtendStorage.Field()
    withdraw_my_storage_extension=WithdrawStorageExtension.Field()
    admin_review_storage_extension=ReviewStorageExtension.Field()

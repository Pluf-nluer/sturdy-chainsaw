# SPDX-License-Identifier: AGPL-3.0-only
"""Owner availability and dedicated admin status contracts with separate audit projections."""
import graphene
from apps.accounts.schema import IssueType
from apps.core.errors import DomainError
from . import status as services


class StoreStatus(graphene.ObjectType):
    id = graphene.ID(required=True)
    active = graphene.Boolean(required=True)
    suspended = graphene.Boolean(required=True)
    revision = graphene.Int(required=True)
    locally_available = graphene.Boolean(required=True)


class StoreStatusEvent(graphene.ObjectType):
    id = graphene.ID(required=True)
    source = graphene.String(required=True)
    reason = graphene.String(required=True)
    previous_active = graphene.Boolean(required=True)
    previous_suspended = graphene.Boolean(required=True)
    active = graphene.Boolean(required=True)
    suspended = graphene.Boolean(required=True)
    revision = graphene.Int(required=True)
    created_at = graphene.DateTime(required=True)


class AdminStoreStatusEvent(StoreStatusEvent):
    actor_id = graphene.ID(required=True)


class StoreStatusHistory(graphene.ObjectType):
    status = graphene.Field(StoreStatus, required=True)
    events = graphene.List(graphene.NonNull(StoreStatusEvent), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AdminStoreStatusHistory(StoreStatusHistory):
    events = graphene.List(graphene.NonNull(AdminStoreStatusEvent), required=True)


class StoreStatusQuery(graphene.ObjectType):
    my_store_status_history = graphene.Field(StoreStatusHistory, first=graphene.Int(), before_id=graphene.ID(), required=True)
    admin_store_status_history = graphene.Field(AdminStoreStatusHistory, store_id=graphene.ID(required=True), first=graphene.Int(), before_id=graphene.ID(), required=True)

    @staticmethod
    def resolve_my_store_status_history(root, info, **values):
        return services.history(info.context, **values)

    @staticmethod
    def resolve_admin_store_status_history(root, info, **values):
        return services.history(info.context, **values)


class StoreStatusResult(graphene.ObjectType):
    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    status = graphene.Field(StoreStatus)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)


def result(request, **values):
    try:
        status, changed = services.change(request, **values)
        return StoreStatusResult(ok=True, changed=changed, status=status, errors=[])
    except DomainError as error:
        return StoreStatusResult(ok=False, changed=False, errors=[error.as_dict()])


class SetMyStoreAvailability(graphene.Mutation):
    class Arguments:
        active = graphene.Boolean(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
    Output = StoreStatusResult

    @staticmethod
    def mutate(root, info, active, **values):
        return result(info.context, value=active, **values)


class SetStoreModerationStatus(graphene.Mutation):
    class Arguments:
        store_id = graphene.ID(required=True)
        suspended = graphene.Boolean(required=True)
        reason = graphene.String(required=True)
        expected_revision = graphene.Int(required=True)
        client_reference = graphene.UUID(required=True)
    Output = StoreStatusResult

    @staticmethod
    def mutate(root, info, suspended, **values):
        return result(info.context, value=suspended, **values)


class StoreStatusMutation(graphene.ObjectType):
    set_my_store_availability = SetMyStoreAvailability.Field()
    set_store_moderation_status = SetStoreModerationStatus.Field()

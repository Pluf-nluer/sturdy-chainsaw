# SPDX-License-Identifier: AGPL-3.0-only
"""Permission-separated platform account lookup and transactional status changes."""
from datetime import timedelta
import graphene
from django.utils import timezone
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from apps.core.errors import DomainError, ErrorCode
from .models import User, AccountStatusEvent
from .services import require_user
from .schema import IssueType
from apps.recommendations.admin_schema import (
    AdminActivityPage, AdminRecommendationPage,
    AdminActivityEventType, AdminRecommendationItem,
    resolve_admin_user_activity, resolve_admin_user_recommendations,
)

REASONS = ('POLICY_VIOLATION', 'SECURITY_REVIEW', 'USER_REQUEST', 'ADMIN_CORRECTION')


def identifier(value, field='id'):
    """Accept only positive signed-64-bit database identifiers."""
    if len(str(value)) > 19 or not str(value).isascii() or not str(value).isdigit() or not 0 < int(value) <= 9223372036854775807:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return int(value)


def administrator(request, permission='view_platform_accounts'):
    """Re-read the actor so in-request permission caches cannot grant stale access."""
    actor = require_user(request)
    actor = User.objects.get(pk=actor.pk)
    if not actor.is_active or actor.role != 'ADMIN' or not actor.has_perm('accounts.' + permission):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not settings.POLICY['account_admin']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return actor


def limit(first):
    policy = settings.POLICY['account_admin']
    value = policy['default_page_size'] if first is None else first
    if not 1 <= value <= policy['max_page_size']:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'first')
    return value


def project(account, actor, contacts=False):
    """Explicit projection; never attach model objects to contact-bearing outputs."""
    visible = contacts and actor.has_perm('accounts.view_account_contacts')
    return dict(id=account.pk, username=account.username, display_name=account.display_name,
                role=account.role, is_active=account.is_active, revision=account.session_version,
                email_verified=account.email_verified, phone_verified=account.phone_verified,
                date_joined=account.date_joined, updated_at=account.updated_at,
                contacts_visible=visible, email=account.email if visible else None,
                phone_number=account.phone_number if visible else None)


class AdminAccount(graphene.ObjectType):
    """Administrative summary; private contacts are masked unless explicitly allowed."""
    id = graphene.ID(required=True)
    username = graphene.String(required=True)
    display_name = graphene.String(required=True)
    role = graphene.String(required=True)
    is_active = graphene.Boolean(required=True)
    revision = graphene.Int(required=True)
    email_verified = graphene.Boolean(required=True)
    phone_verified = graphene.Boolean(required=True)
    date_joined = graphene.DateTime(required=True)
    updated_at = graphene.DateTime(required=True)
    contacts_visible = graphene.Boolean(required=True)
    email = graphene.String()
    phone_number = graphene.String()


class AdminAccountPage(graphene.ObjectType):
    accounts = graphene.List(graphene.NonNull(AdminAccount), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AccountStatusHistory(graphene.ObjectType):
    id = graphene.ID(required=True)
    actor_id = graphene.ID(required=True)
    target_id = graphene.ID(required=True)
    previous_active = graphene.Boolean(required=True)
    active = graphene.Boolean(required=True)
    revision = graphene.Int(required=True)
    reason = graphene.String(required=True)
    created_at = graphene.DateTime(required=True)


class AccountStatusPage(graphene.ObjectType):
    events = graphene.List(graphene.NonNull(AccountStatusHistory), required=True)
    has_next_page = graphene.Boolean(required=True)
    end_id = graphene.ID()


class AccountAdministrationQuery(graphene.ObjectType):
    admin_accounts = graphene.Field(AdminAccountPage, first=graphene.Int(), after_id=graphene.ID(),
                                   search=graphene.String(), active=graphene.Boolean(), role=graphene.String(), required=True)
    admin_account = graphene.Field(AdminAccount, id=graphene.ID(required=True), required=True)
    account_status_history = graphene.Field(AccountStatusPage, user_id=graphene.ID(required=True),
                                           first=graphene.Int(), before_id=graphene.ID(), required=True)
    # ── Personalization: admin can inspect any user's browsing activity ──────
    admin_user_activity = graphene.Field(
        AdminActivityPage,
        user_id=graphene.ID(required=True),
        type=graphene.String(),
        first=graphene.Int(),
        before_id=graphene.ID(),
        required=True,
        description='Admin: paginated activity event log for a given user (requires ADMIN role).',
    )
    admin_user_recommendations = graphene.Field(
        AdminRecommendationPage,
        user_id=graphene.ID(required=True),
        limit=graphene.Int(),
        required=True,
        description='Admin: cached recommendation list for a given user (requires ADMIN role).',
    )

    @staticmethod
    def resolve_admin_accounts(root, info, first=None, after_id=None, search=None, active=None, role=None):
        actor = administrator(info.context)
        size = limit(first)
        rows = User.objects.order_by('id')
        if after_id is not None:
            rows = rows.filter(id__gt=identifier(after_id, 'afterId'))
        if search is not None:
            if len(search) > settings.POLICY['account_admin']['search_max_length']:
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'search')
            text = search.strip()
            rows = rows.filter(Q(username__icontains=text) | Q(display_name__icontains=text))
        if active is not None:
            rows = rows.filter(is_active=active)
        if role is not None:
            if role not in User.Role.values:
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'role')
            rows = rows.filter(role=role)
        batch = list(rows[:size + 1])
        return dict(accounts=[project(row, actor) for row in batch[:size]], has_next_page=len(batch) > size,
                    end_id=batch[min(size, len(batch)) - 1].pk if batch else None)

    @staticmethod
    def resolve_admin_account(root, info, id):
        actor = administrator(info.context)
        account = User.objects.filter(pk=identifier(id)).first()
        if account is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'id')
        return project(account, actor, contacts=True)

    @staticmethod
    def resolve_account_status_history(root, info, user_id, first=None, before_id=None):
        administrator(info.context)
        size = limit(first)
        target_id = identifier(user_id, 'userId')
        if not User.objects.filter(pk=target_id).exists():
            raise DomainError(ErrorCode.NOT_FOUND, 'userId')
        rows = AccountStatusEvent.objects.filter(target_id=target_id, created_at__gte=timezone.now() - timedelta(days=settings.POLICY['account_admin']['audit_retention_days'])).order_by('-id')
        if before_id is not None:
            rows = rows.filter(id__lt=identifier(before_id, 'beforeId'))
        batch = list(rows[:size + 1])
        return dict(events=batch[:size], has_next_page=len(batch) > size,
                    end_id=batch[min(size, len(batch)) - 1].pk if batch else None)

    # ── Personalization resolvers ─────────────────────────────────────────────
    @staticmethod
    def resolve_admin_user_activity(root, info, user_id, type=None, first=None, before_id=None):
        return resolve_admin_user_activity(root, info, user_id, type=type, first=first, before_id=before_id)

    @staticmethod
    def resolve_admin_user_recommendations(root, info, user_id, limit=10):
        return resolve_admin_user_recommendations(root, info, user_id, limit=limit)


@transaction.atomic
def set_account_active(request, id, active, expected_revision, reason):
    """Change a non-admin account's status, revoke sessions and append an audit row.

    Optimistic revision checks prevent a stale operator view from overwriting a
    later decision. Existing passwords, roles, verification and content are kept.
    """
    actor = administrator(request, 'manage_account_status')
    target_id = identifier(id)
    rows = {u.pk: u for u in User.objects.select_for_update().filter(pk__in=[actor.pk, target_id]).order_by('pk')}
    actor = rows[actor.pk]
    if not actor.is_active or actor.role != 'ADMIN' or not actor.has_perm('accounts.manage_account_status'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    target = rows.get(target_id)
    if target is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if target.pk == actor.pk or target.role == 'ADMIN' or target.is_staff or target.is_superuser or target.is_local_admin:
        raise DomainError(ErrorCode.ACCOUNT_PROTECTED, 'id')
    if expected_revision < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    if expected_revision != target.session_version:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if reason not in REASONS:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'reason')
    changed = target.is_active != active
    if changed:
        old = target.is_active
        target.is_active = active
        target.session_version += 1
        target.save(update_fields=['is_active', 'session_version', 'updated_at'])
        AccountStatusEvent.objects.create(actor=actor, target=target, previous_active=old,
                                         active=active, revision=target.session_version, reason=reason)
    # A status operator need not also have permission to read private contacts.
    return dict(ok=True, changed=changed, account=project(target, actor), errors=[])


class SetAccountActive(graphene.Mutation):
    class Arguments:
        id = graphene.ID(required=True)
        active = graphene.Boolean(required=True)
        expected_revision = graphene.Int(required=True)
        reason = graphene.String(required=True)

    ok = graphene.Boolean(required=True)
    changed = graphene.Boolean(required=True)
    account = graphene.Field(AdminAccount)
    errors = graphene.List(graphene.NonNull(IssueType), required=True)

    @staticmethod
    def mutate(root, info, **values):
        try:
            return SetAccountActive(**set_account_active(info.context, **values))
        except DomainError as error:
            return SetAccountActive(ok=False, changed=False, errors=[error.as_dict()])


class AccountAdministrationMutation(graphene.ObjectType):
    set_account_active = SetAccountActive.Field()

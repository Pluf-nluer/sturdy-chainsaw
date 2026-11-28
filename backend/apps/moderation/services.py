# SPDX-License-Identifier: AGPL-3.0-only
"""Private reporting with bounded intake and explicit, non-enforcing decisions."""
import hashlib
import unicodedata
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user
from apps.catalog.schema import CatalogQuery, page_size
from apps.conversations.models import ProductComment
from apps.stores.models import Store
from apps.core.errors import DomainError, ErrorCode
from .models import ViolationReport, ReportDecision

REASONS = {
    'PRODUCT_REVIEW': ('SPAM','ABUSE','PERSONAL_DATA','MISLEADING','OTHER'),
    'PRODUCT_REPLY': ('SPAM','ABUSE','PERSONAL_DATA','MISLEADING','OTHER'),
    'PRODUCT': ('COUNTERFEIT', 'MISLEADING', 'PROHIBITED', 'OTHER'),
    'COMMENT': ('SPAM', 'ABUSE', 'PERSONAL_DATA', 'OTHER'),
    'STORE': ('FRAUD', 'IMPERSONATION', 'ABUSE', 'OTHER'),
    'USER': ('FRAUD','IMPERSONATION','ABUSE','SPAM','OTHER'),
    'CERTIFICATE': ('SUSPECTED_FAKE','WRONG_CARD','MISLEADING','OTHER'),
    'BUYING_REQUEST': ('FRAUD', 'SPAM', 'ABUSE', 'PERSONAL_DATA', 'OTHER'),
    'SELLER_PROPOSAL': ('FRAUD', 'SPAM', 'ABUSE', 'PERSONAL_DATA', 'OTHER'),
}
PRIVATE_REVIEW_PERMISSIONS = {
    'CERTIFICATE': 'moderation.review_certificate_reports',
    'SELLER_PROPOSAL': 'moderation.review_proposal_reports',
}
DECISIONS = {
    'IN_REVIEW': ('TRIAGE',),
    'CONFIRMED': ('VERIFIED', 'OTHER'),
    'DISMISSED': ('NO_VIOLATION', 'INSUFFICIENT_EVIDENCE', 'DUPLICATE', 'OTHER'),
}


def current_actor(request, lock=False):
    """Re-read active identity; caller cannot provide a reporter or reviewer ID."""
    from apps.commerce.orders import actor
    return actor(request,lock=lock)


def reviewer(request, lock=False):
    user = current_actor(request, lock)
    if user.role != 'ADMIN' or not user.has_perm('moderation.review_violation_reports'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def identity(value, field='id'):
    value = str(value)
    if not value.isascii() or not value.isdigit() or len(value) > 19 or not 0 < int(value) <= 9223372036854775807:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    return int(value)


def expired_filter():
    """Private sharing has a fixed deadline; public-resource retention remains policy-based."""
    from django.db.models import Q
    now=timezone.now();cutoff=now-timedelta(days=settings.POLICY['moderation']['retention_days'])
    private = Q(target_kind__in=PRIVATE_REVIEW_PERMISSIONS)
    return (private & Q(private_expires_at__lte=now)) | (~private & Q(created_at__lt=cutoff))


def retained():
    """Expired cases are inaccessible before cleanup; changing policy cannot revive private consent."""
    return ViolationReport.objects.exclude(expired_filter())


def normalized_details(value):
    maximum = settings.POLICY['moderation']['details_max_length']
    if not isinstance(value, str) or len(value) > maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'details')
    value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n')).strip()
    if not value or len(value) > maximum or any(unicodedata.category(c) in ('Cc','Cs') and c not in '\n\t' for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'details')
    return value


def check_target(info, kind, reference):
    """Resolve only publicly reportable resources; never fetch URLs or private identities.

    Product references use anonymous Saleor access, including unmanaged products.
    Store/comment references use public local IDs. No evidence body is copied.
    """
    if kind in ('PRODUCT_REVIEW','PRODUCT_REPLY'):
        from apps.catalog.product_reviews import report_subject
        return report_subject(info,kind,reference)
    if kind == 'PRODUCT':
        row = CatalogQuery.resolve_product(None, info, id=reference)
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
        if row.get('id') != reference:
            raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
        from apps.catalog.models import ManagedProduct
        return ManagedProduct.objects.filter(saleor_id=reference).values_list('store__owner_id', flat=True).first()
    elif kind == 'STORE':
        store = Store.objects.filter(pk=identity(reference, 'targetReference'), is_active=True,
                                     is_suspended=False, owner__is_active=True).first()
        if store is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
        return store.owner_id
    else:
        from apps.conversations.services import visible_product, public_root
        if not settings.POLICY['comments']['enabled']:
            raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
        row = ProductComment.objects.select_related('product').filter(
            pk=identity(reference, 'targetReference'), status='PUBLISHED', author__is_active=True).first()
        if row is None:
            raise DomainError(ErrorCode.NOT_FOUND, 'targetReference')
        product = visible_product(info, row.product.saleor_id)
        if row.parent_id is not None:
            public_root(product, row.parent_id)
        return row.author_id


def normalize_reference(kind,value):
    """Use public context references or an owned result/card pair; never an arbitrary account or certificate ID."""
    if kind=='PRODUCT':return value
    if kind in ('COMMENT','STORE','BUYING_REQUEST','SELLER_PROPOSAL','PRODUCT_REVIEW','PRODUCT_REPLY'):return str(identity(value,'targetReference'))
    if kind=='USER':
        tag,separator,reference=value.partition(':')
        if not separator or tag not in ('COMMENT','STORE'):raise DomainError(ErrorCode.VALIDATION_INVALID,'targetReference')
        return tag+':'+str(identity(reference,'targetReference'))
    if kind=='CERTIFICATE':
        parts=value.split(':',2)
        if len(parts)!=3 or parts[0]!='RESULT':raise DomainError(ErrorCode.VALIDATION_INVALID,'targetReference')
        from apps.grading.submissions import text
        return 'RESULT:'+str(identity(parts[1],'targetReference'))+':'+text(parts[2],'cardReference',64)
    raise DomainError(ErrorCode.VALIDATION_INVALID,'targetKind')


def resolve_target(info,user,kind,reference):
    """Resolve minimum context; private-source sharing requires explicit owner or recipient consent."""
    if kind in ('BUYING_REQUEST', 'SELLER_PROPOSAL'):
        from .buying_reports import resolve
        return resolve(user, kind, reference)
    if kind=='USER':
        tag,source_reference=reference.split(':',1)
        subject=check_target(info,tag,source_reference)
        if subject==user.pk:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
        return subject,dict(source_kind=tag,source_reference=source_reference),None
    if kind=='CERTIFICATE':
        if not settings.POLICY['moderation']['certificate_reports_enabled'] or not settings.POLICY['grading_results']['enabled']:
            raise DomainError(ErrorCode.FEATURE_DISABLED)
        from apps.grading.models import GradingResult
        _,result_id,card_reference=reference.split(':',2)
        result=GradingResult.objects.filter(pk=identity(result_id),submission__owner=user,mode='MANUAL').first()
        if result is None:raise DomainError(ErrorCode.NOT_FOUND,'targetReference')
        card=next((c for c in result.payload['cards'] if c['reference']==card_reference and c['outcome']=='GRADED' and c['certificate_number']),None)
        if card is None:raise DomainError(ErrorCode.NOT_FOUND,'targetReference')
        context=dict(source_kind='MANUAL_GRADING_RESULT',result_id=result.pk,result_version=result.version,
            card_reference=card['reference'],organization=result.payload['organization'],grade=card['grade'],
            certificate_number=card['certificate_number'],certificate_verified=False,sharing_consent=True)
        # The operator is a conflict participant, not an alleged issuer or automatically accused account.
        return None,context,result.recorded_by_id
    return check_target(info,kind,reference),{},None


def review_scope(user,rows=None):
    """Filter new sensitive kinds by permission and conflict; legacy public-resource cases retain existing read rules."""
    from django.db.models import Q
    rows=retained() if rows is None else rows
    for kind, permission in PRIVATE_REVIEW_PERMISSIONS.items():
        if not user.has_perm(permission):rows=rows.exclude(target_kind=kind)
    conflict=Q(reporter=user)|Q(subject=user)|Q(source_actor=user)
    return rows.exclude(Q(target_kind__in=['USER','CERTIFICATE','BUYING_REQUEST','SELLER_PROPOSAL'])&conflict)


def report_comment_author(info,comment_id,reason,details,client_reference):
    return submit(info,'USER','COMMENT:'+str(identity(comment_id,'commentId')),reason,details,client_reference)


def report_store_owner(info,store_id,reason,details,client_reference):
    return submit(info,'USER','STORE:'+str(identity(store_id,'storeId')),reason,details,client_reference)


def report_certificate(info,result_id,card_reference,reason,details,client_reference,share_certificate_details):
    from apps.grading.submissions import text
    reference='RESULT:'+str(identity(result_id,'resultId'))+':'+text(card_reference,'cardReference',64)
    return submit(info,'CERTIFICATE',reference,reason,details,client_reference,share_certificate_details)


def report_buying_request(info, request_id, reason, details, client_reference):
    """Report a currently public buying post without copying its text or exposing an account selector."""
    return submit(info, 'BUYING_REQUEST', str(identity(request_id, 'requestId')), reason, details, client_reference)


def report_seller_proposal(info, proposal_id, reason, details, client_reference, share_proposal_details):
    """Only the recipient can share an active proposal through this explicit-consent path."""
    return submit(info, 'SELLER_PROPOSAL', str(identity(proposal_id, 'proposalId')), reason, details,
                  client_reference, share_proposal_details=share_proposal_details)


def consume_budget(user):
    """Serialize on the reporter's row; only committed new reports consume budget."""
    config = settings.POLICY['moderation']
    now = timezone.now()
    key = hashlib.sha256(f'violation-reports:{user.pk}'.encode()).hexdigest()
    bucket, _ = RateBucket.objects.get_or_create(key=key, defaults={
        'resets_at': now + timedelta(seconds=config['window_seconds'])})
    if bucket.resets_at <= now:
        bucket.count = 0
        bucket.resets_at = now + timedelta(seconds=config['window_seconds'])
    if bucket.count >= config['reports_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    bucket.count += 1
    bucket.save(update_fields=['count', 'resets_at'])


@transaction.atomic
def submit(info, target_kind, target_reference, reason, details, client_reference, share_certificate_details=False,
           share_proposal_details=False):
    """Persist a private allegation, not a finding; replay never enforces a sanction."""
    user = current_actor(info.context, lock=True)
    if target_kind not in REASONS:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'targetKind')
    if reason not in REASONS[target_kind]:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'reason')
    if not isinstance(target_reference, str) or not target_reference or len(target_reference) > 255:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'targetReference')
    target_reference = normalize_reference(target_kind,target_reference)
    try:client_reference=uuid.UUID(str(client_reference))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'clientReference') from None
    if target_kind=='CERTIFICATE' and share_certificate_details is not True:
        raise DomainError(ErrorCode.REPORT_CONSENT_REQUIRED,'shareCertificateDetails')
    if target_kind=='SELLER_PROPOSAL' and share_proposal_details is not True:
        raise DomainError(ErrorCode.REPORT_MESSAGE_CONSENT_REQUIRED,'shareProposalDetails')
    details = normalized_details(details)
    # Include expired rows to refuse replay until physical cleanup removes the key.
    existing = ViolationReport.objects.filter(reporter=user, client_reference=client_reference).first()
    if existing is not None:
        if not retained().filter(pk=existing.pk).exists():
            raise DomainError(ErrorCode.REPORT_EXPIRED, 'clientReference')
        if (existing.target_kind, existing.target_reference, existing.reason, existing.details) != (
                target_kind, target_reference, reason, details):
            raise DomainError(ErrorCode.CONFLICT, 'clientReference')
        return existing, False
    if not settings.POLICY['moderation']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    consume_budget(user)
    subject_id,source_context,source_actor_id = resolve_target(info,user,target_kind,target_reference)
    current_actor(info.context,lock=True)
    private_expiry=timezone.now()+timedelta(days=settings.POLICY['moderation']['retention_days']) if target_kind in PRIVATE_REVIEW_PERMISSIONS else None
    if private_expiry:source_context['sharing_expires_at']=private_expiry.isoformat()
    row = ViolationReport.objects.create(reporter=user, client_reference=client_reference,private_expires_at=private_expiry,
        subject_id=subject_id, source_context=source_context, source_actor_id=source_actor_id,target_kind=target_kind, target_reference=target_reference, reason=reason, details=details)
    return row, True


@transaction.atomic
def decide(request, id, expected_revision, status, reason):
    """Record one atomic human decision; account/product/comment state is unchanged."""
    user = reviewer(request, lock=True)
    if status not in DECISIONS or reason not in DECISIONS[status]:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'reason' if status in DECISIONS else 'status')
    if type(expected_revision) is not int or expected_revision < 1:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    row = retained().select_for_update().filter(pk=identity(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    private_permission = PRIVATE_REVIEW_PERMISSIONS.get(row.target_kind)
    if private_permission and not user.has_perm(private_permission):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if user.pk in (row.reporter_id, row.subject_id, row.source_actor_id):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if row.revision != expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if row.status == status and row.decision_reason == reason:
        return row, False
    if row.status in ('CONFIRMED', 'DISMISSED') or row.status == status:
        raise DomainError(ErrorCode.CONFLICT, 'status')
    previous = row.status
    row.status, row.decision_reason = status, reason
    row.revision += 1
    row.save(update_fields=['status', 'decision_reason', 'revision', 'updated_at'])
    ReportDecision.objects.create(report=row, actor=user, previous_status=previous,
                                 status=status, reason=reason, revision=row.revision)
    return row, True


def page(rows, first=None, before_id=None):
    size = page_size(first)
    if before_id is not None:
        rows = rows.filter(id__lt=identity(before_id, 'beforeId'))
    rows = list(rows.order_by('-id')[:size + 1])
    batch = rows[:size]
    return batch, len(rows) > size


def prune():
    """Delete expired allegations and decisions, including shared private context; never modify source resources."""
    predicate=expired_filter();count=0
    while True:
        ids=list(ViolationReport.objects.filter(predicate).order_by('id').values_list('pk',flat=True)[:500])
        if not ids:return count
        _,deleted=ViolationReport.objects.filter(pk__in=ids).filter(predicate).delete()
        count+=deleted.get('moderation.ViolationReport',0)

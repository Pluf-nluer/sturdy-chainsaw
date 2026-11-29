# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-scoped registration and pre-shipping review; no custody, charge or activity side effects."""
import hashlib
import json
import unicodedata
import uuid
from datetime import timedelta
from decimal import Decimal
from .contract import CURRENCY_SCALES
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.grading import access
from . import services as guide
from .models import ServicePackage, Submission, SubmissionEvent

STATUSES = ('SUBMITTED','IN_REVIEW','READY_TO_SEND','REJECTED','CANCELLED','RECEIPT_REVIEW','RECEIPT_DISPUTED','RECEIPT_CONFIRMED','BATCHED','SENT_TO_GRADER','AT_GRADER','RESULT_REVIEW','RESULT_DISPUTED','RESULT_CONFIRMED')
TRANSITIONS = {'SUBMITTED': ('IN_REVIEW','READY_TO_SEND','REJECTED'),
               'IN_REVIEW': ('READY_TO_SEND','REJECTED')}
REASONS = {'IN_REVIEW': ('REVIEW_STARTED',), 'READY_TO_SEND': ('INTAKE_APPROVED',),
           'REJECTED': ('INVALID_DETAILS','SERVICE_UNAVAILABLE','OTHER')}
CARD_LIMITS = {'reference':64,'name':150,'set_name':120,'number':80,'language':40,'notes':500}


def config():
    """Return only the validated intake manifest; clients cannot override policy."""
    return settings.POLICY['grading_submissions']


def actor(request, lock=False, review=False):
    """Re-read identity and optional review permission before private data access."""
    user = require_user(request)
    rows = User.objects.select_for_update() if lock else User.objects
    user = rows.get(pk=user.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if review and (user.role != 'ADMIN' or not user.has_perm('grading.review_grading_submissions')):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def text(value, field, maximum, empty=False):
    """Normalize bounded plain text; reject null, controls and unpaired surrogates."""
    if not isinstance(value,str) or len(value)>maximum:
        guide.invalid(field)
    value=unicodedata.normalize('NFC',value.replace('\r\n','\n').replace('\r','\n')).strip()
    if (not empty and not value) or len(value)>maximum or any(unicodedata.category(c) in ('Cc','Cs') and c not in '\n\t' for c in value):
        guide.invalid(field)
    return value


def normalize_cards(cards):
    """One entry per physical card; reference is the sender's label, never proof of custody."""
    if not isinstance(cards,(list,tuple)) or not 1<=len(cards)<=config()['max_cards']:
        guide.invalid('cards')
    result=[]; seen=set()
    for card in cards:
        if not isinstance(card,dict) or set(card)!=set(CARD_LIMITS)|{'declared_value'}:
            guide.invalid('cards')
        row={key:text(card[key],'cards',maximum,empty=key not in ('reference','name')) for key,maximum in CARD_LIMITS.items()}
        if row['reference'] in seen:
            guide.invalid('cards')
        seen.add(row['reference'])
        # Currency-specific normalization is deferred until the package is resolved.
        row['declared_value']=card['declared_value']
        result.append(row)
    return result


def revision(row, value):
    """Require the current local revision before a lifecycle state change."""
    if type(value) is not int or value<1:
        guide.invalid('expected_revision')
    if row.revision!=value:
        raise DomainError(ErrorCode.CONFLICT,'expectedRevision')


def digest_payload(package_code, package_revision, cards, terms_version):
    """Hash canonical immutable user intent, including card order and package revision."""
    value=json.dumps([package_code,package_revision,cards,terms_version],sort_keys=True,separators=(',',':'),ensure_ascii=True)
    return hashlib.sha256(value.encode()).hexdigest()


def result_is_demo(row):
    """Read stored provenance; statuses alone do not identify simulated results."""
    if hasattr(row,'has_demo_result'):return row.has_demo_result
    return row.grading_results.filter(mode='DEMO').exists()


def project(row, administrative=False):
    """Detail snapshots stay owner/reviewer-only, including after package withdrawal or expiry."""
    result=dict(id=row.pk,cards=row.cards,package_snapshot=row.package_snapshot,policy_snapshot=row.policy_snapshot,
        fee_total=dict(amount=row.fee_total,currency=row.currency),status=row.status,revision=row.revision,
        result_is_demo=result_is_demo(row),can_cancel=row.status in ('SUBMITTED','IN_REVIEW'),created_at=row.created_at,updated_at=row.updated_at)
    if administrative:
        result['owner_id']=row.owner_id
    return result


def summary(row, administrative=False):
    """Keep card descriptions and terms out of list summaries."""
    result=dict(id=row.pk,package_code=row.package_snapshot['code'],card_count=len(row.cards),status=row.status,
                result_is_demo=result_is_demo(row),revision=row.revision,created_at=row.created_at,updated_at=row.updated_at)
    if administrative:
        result['owner_id']=row.owner_id
    return result


def page(rows, first=None, before_id=None, projection=summary):
    """Return descending keyset pages with validated size and cursor bounds."""
    size=config()['page_size'] if first is None else first
    guide.integer(size,'first',config()['page_size'])
    if before_id is not None:
        rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-pk')[:size+1])
    return dict(items=[projection(row) for row in batch[:size]],has_next_page=len(batch)>size,
                end_id=batch[min(size,len(batch))-1].pk if batch else None)


def owned(request,id,review=False,lock=False):
    """Resolve a private row in owner/reviewer scope, optionally under a write lock."""
    user=actor(request,lock=lock,review=review)
    rows=Submission.objects.select_for_update() if lock else Submission.objects
    if not review:
        rows=rows.filter(owner=access.owner(user))
    row=rows.filter(pk=identifier(id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND,'id')
    access.require_target(row)
    return user,row


def detail(request,id,review=False):
    """Read original snapshots without refreshing prices or creating tracking events."""
    _,row=owned(request,id,review=review)
    return project(row,review)


def listing(request,review=False,status=None,**values):
    """List only the caller scope; reviewer access never follows from a role string alone."""
    user=actor(request,review=review)
    rows=Submission.objects.all() if review else Submission.objects.filter(owner=access.owner(user))
    if status is not None:
        if status not in STATUSES:
            guide.invalid('status')
        rows=rows.filter(status=status)
    from django.db.models import Exists, OuterRef
    from .models import GradingResult
    rows=rows.annotate(has_demo_result=Exists(GradingResult.objects.filter(submission_id=OuterRef('pk'),mode='DEMO')))
    return page(rows,projection=lambda row:summary(row,review),**values)


def history(request,id,review=False,**values):
    """Read owner-visible event messages without exposing staff identity."""
    _,row=owned(request,id,review=review)
    return page(row.events.select_related('result'),projection=lambda e:dict(id=e.pk,status=e.status,reason=e.reason,message=e.message,
                revision=e.revision,result_is_demo=e.result_id is not None and e.result.mode=='DEMO',result_id=e.result_id,receipt_id=e.receipt_id,batch_id=e.batch_id,created_at=e.created_at),**values)


def consume_budget(user):
    """Spend a creation budget inside the actor lock and enclosing request transaction."""
    now=timezone.now(); p=config()
    key=hashlib.sha256(f'grading-submissions:{user.pk}'.encode()).hexdigest()
    row,_=RateBucket.objects.get_or_create(key=key,defaults={'resets_at':now+timedelta(seconds=p['window_seconds'])})
    if row.resets_at<=now:
        row.count=0; row.resets_at=now+timedelta(seconds=p['window_seconds'])
    if row.count>=p['submissions_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    row.count+=1; row.save(update_fields=['count','resets_at'])


@transaction.atomic
def submit(request,client_reference,package_code,expected_package_revision,cards,terms_version,accepted_terms):
    """Commit an intake request and immutable explicit-consent snapshots, not a booking.

    Replay resolves the original request before checking current package/policy
    availability so a lost response never duplicates a previously stored request.
    """
    user=actor(request,lock=True)
    try:
        reference=uuid.UUID(str(client_reference))
    except (ValueError,TypeError,AttributeError):
        guide.invalid('client_reference')
    package_code=guide.code(package_code)
    guide.integer(expected_package_revision,'expected_package_revision',2147483647)
    terms_version=text(terms_version,'terms_version',64)
    if accepted_terms is not True:
        raise DomainError(ErrorCode.GRADING_TERMS_REQUIRED,'acceptedTerms')
    normalized=normalize_cards(cards)
    existing=Submission.objects.filter(owner=access.owner(user),client_reference=reference).first()
    # Use original currency for retries, even if an operator subsequently changes the package.
    package=None if existing else ServicePackage.objects.select_for_update().filter(code=package_code).first()
    if not existing:
        guide.gate()
        now=timezone.now()
        if package is None or not guide.effective(now).filter(pk=package.pk).exists():
            raise DomainError(ErrorCode.NOT_FOUND,'packageCode')
    unit=existing.currency if existing else package.currency
    for card in normalized:
        number=guide.amount(card['declared_value'],'declared_value',unit)
        # Canonical numeric string for stable retries (12, 12.0 and 12.00 are equivalent).
        card['declared_value']=format(number.quantize(Decimal(10)**-CURRENCY_SCALES[unit]),'f')
    digest=digest_payload(package_code,expected_package_revision,normalized,terms_version)
    if existing:
        if existing.request_digest!=digest:
            raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(existing),False
    if package.revision!=expected_package_revision:
        raise DomainError(ErrorCode.GRADING_PACKAGE_CHANGED,'expectedPackageRevision')
    p=config()
    if terms_version!=p['terms_version']:
        raise DomainError(ErrorCode.GRADING_TERMS_REQUIRED,'termsVersion')
    if len(normalized)<package.minimum_cards:
        raise DomainError(ErrorCode.GRADING_PACKAGE_INELIGIBLE,'cards',params={'reason':'MINIMUM_CARDS'})
    if package.maximum_declared_value is not None and any(Decimal(c['declared_value'])>package.maximum_declared_value for c in normalized):
        raise DomainError(ErrorCode.GRADING_PACKAGE_INELIGIBLE,'cards',params={'reason':'DECLARED_VALUE_EXCEEDED'})
    if Submission.objects.filter(owner=access.owner(user),status__in=['SUBMITTED','IN_REVIEW','READY_TO_SEND','RECEIPT_REVIEW','RECEIPT_DISPUTED','RECEIPT_CONFIRMED','BATCHED','SENT_TO_GRADER','AT_GRADER']).count()>=p['max_open_submissions']:
        raise DomainError(ErrorCode.GRADING_SUBMISSION_LIMIT)
    consume_budget(user)
    snapshot={key:(value.isoformat() if hasattr(value,'isoformat') else str(value) if isinstance(value,Decimal) else value)
              for key,value in guide.project(package).items()}
    row=Submission.objects.create(owner=access.owner(user),client_reference=reference,package=package,request_digest=digest,cards=normalized,
        package_snapshot=snapshot,policy_snapshot=dict(terms_version=p['terms_version'],accepted_at=timezone.now().isoformat(),intake_instructions=p['intake_instructions'],
        responsibility_notice=p['responsibility_notice'],cancellation_cutoff='READY_TO_SEND',
        **({'acceptance_capacity':access.acceptance_capacity()} if access.acceptance_capacity() else {})),currency=unit,
        fee_total=package.fee_per_card*len(normalized)+package.handling_fee)
    SubmissionEvent.objects.create(submission=row,actor=user,status=row.status,reason='USER_SUBMITTED',revision=row.revision)
    return project(row),True


@transaction.atomic
def cancel(request,id,expected_revision):
    """Cancel only before authorization to ship; never claim a return/refund happened."""
    user,row=owned(request,id,lock=True)
    revision(row,expected_revision)
    if row.status=='CANCELLED':
        return project(row),False
    if row.status not in ('SUBMITTED','IN_REVIEW'):
        raise DomainError(ErrorCode.GRADING_SUBMISSION_STATE,'id')
    row.status='CANCELLED';row.revision+=1
    row.save(update_fields=['status','revision','updated_at'])
    SubmissionEvent.objects.create(submission=row,actor=user,status=row.status,reason='USER_CANCELLED',revision=row.revision)
    return project(row),True


@transaction.atomic
def review(request,id,expected_revision,status,reason,message=''):
    """Record an operator decision and owner-visible explanation, never physical receipt."""
    user,row=owned(request,id,review=True,lock=True)
    if access.self_forbidden(user,row.owner_id):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    revision(row,expected_revision)
    if status not in REASONS or reason not in REASONS[status]:
        guide.invalid('reason' if status in REASONS else 'status')
    message=text(message,'message',config()['message_max_length'],empty=status=='IN_REVIEW')
    if status not in TRANSITIONS.get(row.status,()):
        raise DomainError(ErrorCode.GRADING_SUBMISSION_STATE,'status')
    if status == 'READY_TO_SEND':
        # Authorization must not silently accept new fees, terms or receiving instructions.
        current = ServicePackage.objects.select_for_update().get(pk=row.package_id)
        if current.revision != row.package_snapshot['revision'] or not guide.effective().filter(pk=current.pk).exists():
            raise DomainError(ErrorCode.GRADING_PACKAGE_CHANGED,'id')
        if any(row.policy_snapshot[key] != config()[key] for key in ('terms_version','intake_instructions','responsibility_notice')):
            raise DomainError(ErrorCode.GRADING_INTAKE_POLICY_CHANGED,'id')
    row.status=status;row.revision+=1
    row.save(update_fields=['status','revision','updated_at'])
    SubmissionEvent.objects.create(submission=row,actor=user,status=status,reason=reason,message=message,revision=row.revision)
    return project(row,True),True

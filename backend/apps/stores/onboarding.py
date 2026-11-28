# SPDX-License-Identifier: AGPL-3.0-only
"""Versioned seller declarations and permission-bound human review with minimal, expiring audit."""
import hashlib
import json
import unicodedata
import uuid
from datetime import timedelta
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.text import slugify
from apps.accounts.models import User, RateBucket
from apps.accounts.services import require_user, throttle
from apps.accounts.administration import identifier
from apps.catalog.schema import page_size
from apps.core.errors import DomainError, ErrorCode
from .models import SellerApplication as Application, SellerApplicationEvent as Event, Store


def cutoff():
    return timezone.now()-timedelta(days=settings.POLICY['stores']['onboarding_retention_days'])


def current(request, reviewer=False):
    original = require_user(request)
    user = User.objects.get(pk=original.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if reviewer and not user.has_perm('stores.review_sellerapplication'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def text(value, field, maximum, required=False):
    """Bound and normalize plain text; never fetch evidence references or copy declarations to audit."""
    if not isinstance(value, str) or len(value)>maximum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    value = unicodedata.normalize('NFC', value.replace('\r\n','\n').replace('\r','\n')).strip()
    if len(value)>maximum or any(unicodedata.category(c) in ('Cc','Cs') and c not in '\n\t' for c in value):
        raise DomainError(ErrorCode.VALIDATION_INVALID, field)
    if required and not value:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED, field)
    return value


def values_for_submit(values):
    limits = dict(store_name=150, legal_name=150, business_registration=100, country=2,
                  description=settings.PROFILE_TEXT_MAX_LENGTH, evidence_reference=255)
    if not isinstance(values, dict) or set(values)-set(limits):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'input')
    normalized = {key:text(value,key,limits[key],key in ('store_name','legal_name')) for key,value in values.items()}
    for field in ('store_name','legal_name'):
        if field not in normalized:
            raise DomainError(ErrorCode.VALIDATION_REQUIRED, field)
    return normalized


def canonical(expected_revision, client_reference, minimum):
    """Legacy calls omit both; versioned operations must provide both with an admissible revision."""
    if expected_revision is None and client_reference is None:
        return None
    if type(expected_revision) is not int or expected_revision<minimum:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    try:
        return uuid.UUID(str(client_reference))
    except (ValueError, TypeError, AttributeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'clientReference') from None


def fingerprint(payload):
    return salted_hmac('cxtra.seller-onboarding.v1', json.dumps(payload,sort_keys=True,separators=(',',':')), algorithm='sha256').hexdigest()


def replay(user, application, nonce, digest):
    if nonce is None:
        return False
    old = Event.objects.filter(actor=user,client_reference=nonce).first()
    if old is None:
        return False
    if application is None or old.application_id!=application.pk or old.digest!=digest or old.created_at<cutoff():
        raise DomainError(ErrorCode.CONFLICT, 'clientReference')
    return True


def state(application):
    return dict(id=application.pk,status=application.status,revision=application.revision,
                submission_version=application.submission_version,updated_at=application.updated_at)


@transaction.atomic
def submit(request, values, expected_revision=None, client_reference=None):
    user = current(request)
    user = User.objects.select_for_update().get(pk=user.pk)
    if not user.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    values = values_for_submit(values)
    nonce = canonical(expected_revision,client_reference,0)
    digest = fingerprint(['SUBMIT',expected_revision,values]) if nonce else ''
    application = Application.objects.select_for_update().filter(user=user).first()
    if replay(user,application,nonce,digest):
        return application, False
    if user.role!='CUSTOMER':
        raise DomainError(ErrorCode.CONFLICT, 'role')
    if nonce and expected_revision!=(application.revision if application else 0):
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if application and application.status not in ('NEEDS_INFO','REJECTED'):
        raise DomainError(ErrorCode.CONFLICT, 'status')
    throttle('seller-submit:'+str(user.pk))
    previous = application.status if application else ''
    if application:
        application.revision += 1
        application.submission_version += 1
    else:
        application = Application(user=user)
    for field,value in values.items():
        setattr(application,field,value)
    application.status,application.decision_reason = 'PENDING',''
    application.reviewed_by,application.reviewed_at = None,None
    try:
        application.full_clean()
    except ValidationError as error:
        raise DomainError(ErrorCode.VALIDATION_INVALID,next(iter(error.message_dict))) from None
    application.save()
    Event.objects.create(application=application,actor=user,client_reference=nonce,digest=digest,
        action='RESUBMITTED' if previous else 'SUBMITTED',previous_status=previous,status='PENDING',
        revision=application.revision,submission_version=application.submission_version)
    return application, True


def review_budget(user):
    p = settings.POLICY['stores']; now = timezone.now()
    key = hashlib.sha256(f'seller-onboarding-reviews:{user.pk}'.encode()).hexdigest()
    row,_ = RateBucket.objects.get_or_create(key=key,defaults={'resets_at':now+timedelta(seconds=p['onboarding_window_seconds'])})
    if row.resets_at<=now:
        row.count,row.resets_at = 0,now+timedelta(seconds=p['onboarding_window_seconds'])
    if row.count>=p['onboarding_reviews_per_window']:
        raise DomainError(ErrorCode.RATE_LIMITED)
    row.count += 1
    row.save(update_fields=['count','resets_at'])


@transaction.atomic
def review(request, application_id, decision, reason='', expected_revision=None, client_reference=None):
    reviewer = current(request,True)
    if decision not in ('APPROVED','REJECTED','NEEDS_INFO'):
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'decision')
    reason = text(reason,'reason',settings.PROFILE_TEXT_MAX_LENGTH,decision!='APPROVED')
    nonce = canonical(expected_revision,client_reference,1)
    application_id = identifier(application_id)
    preview = Application.objects.filter(pk=application_id).values('user_id').first()
    if preview is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    # Both actors can have review permission; deterministic ordering prevents cross-review user-lock inversion.
    users = {user.pk:user for user in User.objects.select_for_update().filter(pk__in=sorted({reviewer.pk,preview['user_id']})).order_by('pk')}
    reviewer,applicant = users[reviewer.pk],users[preview['user_id']]
    if not reviewer.is_active:
        raise DomainError(ErrorCode.AUTH_REQUIRED)
    if not reviewer.has_perm('stores.review_sellerapplication') or reviewer.pk==applicant.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    application = Application.objects.select_for_update().filter(pk=application_id,user=applicant).first()
    if application is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    digest = fingerprint(['REVIEW',application_id,expected_revision,decision,reason]) if nonce else ''
    if replay(reviewer,application,nonce,digest):
        return application, False
    if nonce and application.revision!=expected_revision:
        raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
    if application.status!='PENDING' or applicant.role!='CUSTOMER' or not applicant.is_active:
        raise DomainError(ErrorCode.CONFLICT, 'status')
    review_budget(reviewer)
    application.status,application.decision_reason = decision,reason
    application.reviewed_at,application.reviewed_by = timezone.now(),reviewer
    application.revision += 1
    application.save(update_fields=['status','decision_reason','reviewed_at','reviewed_by','revision','updated_at'])
    if decision=='APPROVED':
        applicant.role = 'SELLER'; applicant.save(update_fields=['role','updated_at'])
        Store.objects.get_or_create(owner=applicant,defaults={'name':application.store_name,'slug':slugify(application.store_name)+'-'+str(applicant.pk)})
    Event.objects.create(application=application,actor=reviewer,client_reference=nonce,digest=digest,action=decision,
        previous_status='PENDING',status=decision,message=reason,revision=application.revision,submission_version=application.submission_version)
    return application, True


def detail(request, application_id):
    user = current(request,True)
    row = Application.objects.filter(pk=identifier(application_id)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'id')
    if row.user_id==user.pk:
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return row


def page(rows, first=None, before_id=None):
    size = page_size(first)
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch = list(rows.order_by('-id')[:size+1]); values = batch[:size]
    return values,len(batch)>size


def queue(request, status='PENDING', first=None, before_id=None):
    user = current(request,True)
    if status not in Application.Status.values:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'status')
    rows,more = page(Application.objects.filter(status=status).exclude(user=user),first,before_id)
    return dict(items=[state(row) for row in rows],has_next_page=more,end_id=rows[-1].pk if rows else None)


def history(request, application_id=None, first=None, before_id=None):
    staff = application_id is not None
    application = detail(request,application_id) if staff else Application.objects.filter(user=current(request)).first()
    if application is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'applicationId')
    rows,more = page(Event.objects.filter(application=application,created_at__gte=cutoff()),first,before_id)
    fields = ('id','action','previous_status','status','message','revision','submission_version','created_at')
    values = [{**{field:getattr(event,field) for field in fields},**({'actor_id':event.actor_id} if staff else {})} for event in rows]
    return dict(application=state(application),events=values,has_next_page=more,end_id=rows[-1].pk if rows else None)


def prune():
    count = 0
    while True:
        ids = list(Event.objects.filter(created_at__lt=cutoff()).order_by('id').values_list('pk',flat=True)[:500])
        if not ids:
            return count
        deleted,_ = Event.objects.filter(pk__in=ids,created_at__lt=cutoff()).delete(); count += deleted

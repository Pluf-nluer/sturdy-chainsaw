# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit local-only SMS simulation with bounded attempts; never sets User.phone_verified."""
import hashlib
import hmac
import json
import re
import uuid
from datetime import timedelta
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.core.errors import DomainError, ErrorCode
from .models import User, RateBucket, DemoPhoneChallenge as Challenge, DemoPhoneProof as Proof
from .services import require_user


def config():return settings.POLICY['phone_demo']


def actor(request,lock=False):
    current=require_user(request)
    user=(User.objects.select_for_update() if lock else User.objects).get(pk=current.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if not config()['enabled'] or settings.FUZZY_PANCAKE_ENVIRONMENT!='local' or not settings.DEBUG:
        raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def mac(value):
    return hmac.new(settings.SECRET_KEY.encode(),json.dumps(value,separators=(',',':')).encode(),hashlib.sha256).hexdigest()


def stamp(user):return mac(['cxtra.phone-demo.security.v1',user.pk,user.phone_number,user.password,user.session_version])


def key_tag():return mac(['cxtra.phone-demo.key-tag.v1'])


def code_for(row):
    value=mac(['cxtra.phone-demo.code.v1',str(row.reference),row.user_id,row.phone_snapshot,row.security_stamp,row.digits])
    return str(int(value,16)%(10**row.digits)).zfill(row.digits)


def code_digest(row,code):return mac(['cxtra.phone-demo.proof.v1',str(row.reference),row.user_id,row.phone_snapshot,code])


def reference(value,field='challengeId'):
    try:return uuid.UUID(str(value))
    except (ValueError,TypeError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,field) from None


def effective(row,user):
    if row.phone_snapshot!=user.phone_number:return 'INVALIDATED'
    if row.status=='PENDING':
        if row.security_stamp!=stamp(user) or row.key_tag!=key_tag():return 'INVALIDATED'
        if row.expires_at<=timezone.now():return 'EXPIRED'
    return row.status


def project(row,user):
    status=effective(row,user)
    return dict(id=row.reference,client_reference=row.client_reference,status=status,phone_masked='***'+row.phone_snapshot[-4:],
        expires_at=row.expires_at,created_at=row.created_at,verified_at=row.verified_at,
        attempts_remaining=max(0,row.max_attempts-row.attempts) if status=='PENDING' else 0,
        digits=row.digits,source='DEMO_SMS_INBOX',is_demo=True,real_sms_sent=False)


def owned(user,id):
    row=Challenge.objects.filter(reference=reference(id),user=user).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'challengeId')
    return row


def status(request):
    user=actor(request)
    proof=Proof.objects.filter(user=user,phone_snapshot=user.phone_number,expires_at__gt=timezone.now()).first()
    latest=Challenge.objects.filter(user=user).order_by('-created_at','-reference').first()
    return dict(phone_present=bool(user.phone_number),real_phone_verified=user.phone_verified,demo_phone_verified=proof is not None,
        demo_verified_at=proof.verified_at if proof else None,demo_expires_at=proof.expires_at if proof else None,
        source='DEMO_SMS_INBOX',is_demo=True,challenge=project(latest,user) if latest else None)


def inbox(request,challenge_id):
    """Only this owner may read a live simulated message; staff privileges do not bypass ownership."""
    user=actor(request);row=owned(user,challenge_id)
    if effective(row,user)!='PENDING':return None
    return dict(challenge_id=row.reference,phone_masked='***'+row.phone_snapshot[-4:],code=code_for(row),
        message='Demo verification code: '+code_for(row)+'. No real SMS was sent.',expires_at=row.expires_at,
        source='DEMO_SMS_INBOX',is_demo=True,real_sms_sent=False)


def budget(user,now):
    key=mac(['cxtra.phone-demo.rate.v1',user.pk])
    bucket,_=RateBucket.objects.get_or_create(key=key,defaults={'resets_at':now+timedelta(seconds=config()['window_seconds'])})
    bucket=RateBucket.objects.select_for_update().get(pk=key)
    if bucket.resets_at<=now:bucket.count=0;bucket.resets_at=now+timedelta(seconds=config()['window_seconds'])
    if bucket.count>=config()['requests_per_window']:raise DomainError(ErrorCode.RATE_LIMITED)
    bucket.count+=1;bucket.save(update_fields=['count','resets_at'])


def request_code(request,client_reference,demo_accepted):
    """Commit a single simulated challenge and rate budget. Non-test outer transactions are rejected by durable=True."""
    with transaction.atomic(durable=True):
        user=actor(request,lock=True)
        if demo_accepted is not True:raise DomainError(ErrorCode.PHONE_DEMO_ACK_REQUIRED,'demoAccepted')
        ref=reference(client_reference,'clientReference')
        old=Challenge.objects.filter(user=user,client_reference=ref).first()
        if old:return project(old,user),False
        if not user.phone_number or not re.fullmatch(r'\+[1-9][0-9]{7,14}',user.phone_number):raise DomainError(ErrorCode.PHONE_CONTACT_REQUIRED,'phoneNumber')
        now=timezone.now();latest=Challenge.objects.filter(user=user).order_by('-created_at').first()
        if latest and latest.created_at+timedelta(seconds=config()['cooldown_seconds'])>now:raise DomainError(ErrorCode.PHONE_DEMO_COOLDOWN)
        if Challenge.objects.filter(user=user).count()>=config()['max_challenges_per_user']:raise DomainError(ErrorCode.PHONE_DEMO_LIMIT)
        budget(user,now)
        for pending in Challenge.objects.filter(user=user,status='PENDING'):
            state=effective(pending,user);pending.status=state if state!='PENDING' else 'SUPERSEDED';pending.save(update_fields=['status'])
        row=Challenge(user=user,client_reference=ref,phone_snapshot=user.phone_number,security_stamp=stamp(user),key_tag=key_tag(),
            digits=config()['digits'],max_attempts=config()['max_attempts'],expires_at=now+timedelta(seconds=config()['code_seconds']))
        row.code_digest=code_digest(row,code_for(row));row.save()
        return project(row,user),True


def confirm(request,challenge_id,code,demo_accepted):
    """Persist wrong-attempt counters before raising a domain error; success is an isolated demo proof only."""
    actor(request)
    if demo_accepted is not True:raise DomainError(ErrorCode.PHONE_DEMO_ACK_REQUIRED,'demoAccepted')
    id=reference(challenge_id)
    failure=None;result=None;changed=False
    with transaction.atomic(durable=True):
        user=actor(request,lock=True)
        row=Challenge.objects.select_for_update().filter(reference=id,user=user).first()
        if row is None:raise DomainError(ErrorCode.NOT_FOUND,'challengeId')
        if not isinstance(code,str) or len(code)!=row.digits or not code.isascii() or not code.isdigit():
            raise DomainError(ErrorCode.VALIDATION_INVALID,'code')
        state=effective(row,user)
        if state not in ('PENDING','VERIFIED') or row.key_tag!=key_tag():
            if row.status=='PENDING':row.status=state if state!='PENDING' else 'INVALIDATED';row.save(update_fields=['status'])
            failure=DomainError(ErrorCode.TOKEN_INVALID,'code')
        elif not hmac.compare_digest(row.code_digest,code_digest(row,code)):
            if row.status=='PENDING':
                row.attempts+=1
                if row.attempts>=row.max_attempts:row.status='LOCKED'
                row.save(update_fields=['attempts','status'])
            failure=DomainError(ErrorCode.TOKEN_INVALID,'code')
        elif row.status=='VERIFIED':result=project(row,user)
        else:
            now=timezone.now();row.status='VERIFIED';row.verified_at=now;row.save(update_fields=['status','verified_at'])
            Proof.objects.update_or_create(user=user,defaults=dict(challenge=row,phone_snapshot=row.phone_snapshot,
                verified_at=now,expires_at=now+timedelta(seconds=config()['proof_seconds'])))
            result=project(row,user);changed=True
    if failure:raise failure
    return result,changed


def prune():
    """Bounded per-owner transactions follow the same user-first lock order as request/confirm."""
    now=timezone.now();cutoff=now-timedelta(days=config()['retention_days']);count=0
    candidates=list(Challenge.objects.filter(created_at__lt=cutoff).exclude(proof__expires_at__gt=now).order_by('created_at').values_list('reference','user_id')[:config()['cleanup_batch_size']])
    for id,user_id in candidates:
        with transaction.atomic():
            User.objects.select_for_update().get(pk=user_id)
            Proof.objects.filter(user_id=user_id,expires_at__lte=now).delete()
            # Only lock the challenge: proof__isnull adds a nullable outer join.
            # Request/confirm share the user-first lock above; live proof stays protected.
            row=Challenge.objects.select_for_update(of=('self',)).filter(reference=id,created_at__lt=cutoff,proof__isnull=True).first()
            if row:row.delete();count+=1
    return count

# SPDX-License-Identifier: AGPL-3.0-only
"""VNPAY 2.1.0 sandbox demonstration, isolated from all real order/payment state."""
import hashlib
import hmac
import ipaddress
import re
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import quote_plus, urlsplit
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db import transaction
from django.utils import timezone
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from . import orders
from .demo_shipping import reference, digest
from .models import OrderPlacement, SandboxPayment

GATEWAY='https://sandbox.vnpayment.vn/paymentv2/vpcpay.html'
VN=ZoneInfo('Asia/Ho_Chi_Minh')


def config():return settings.POLICY['vnpay_sandbox']


def gate():
    """Never permit a production gateway, even when the feature is explicitly enabled."""
    p=config()
    if not p['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if (p['gateway_url']!=GATEWAY or not re.fullmatch(r'[A-Za-z0-9]{8}',settings.VNPAY_SANDBOX_TMN_CODE)
        or len(settings.VNPAY_SANDBOX_HASH_SECRET)<16):raise DomainError(ErrorCode.INTEGRATION_NOT_CONFIGURED)
    return p


def canonical(params):
    """RFC1738-style form encoding in ASCII key order, matching the official PHP PAY example."""
    def encode(value):return quote_plus(value,safe='').replace('~','%7E')
    return '&'.join(encode(key)+'='+encode(value) for key,value in sorted(params.items()))


def signature(params):
    return hmac.new(settings.VNPAY_SANDBOX_HASH_SECRET.encode(),canonical(params).encode(),hashlib.sha512).hexdigest()


def order_info(row):return f'DEMO order {row.placement_id} payment {row.reference}'


def project(row):
    """Expose only the caller's sandbox observation, with an explicit simulation label."""
    return dict(id=row.pk,order_id=row.placement_id,reference=row.reference,provider='VNPAY_SANDBOX',is_demo=True,status=row.status,
        amount=dict(amount=str(row.amount),currency='VND'),created_at=row.created_at,expires_at=row.expires_at,
        expired=timezone.now()>row.expires_at,callback_at=row.callback_at,paid_at=row.paid_at,
        response_code=row.response_code or None,transaction_status=row.transaction_status or None,bank_code=row.bank_code or None,
        payment_url=row.payment_url if row.status=='PENDING' and timezone.now()<row.expires_at else None)


@transaction.atomic
def start(request,order_id,client_reference,expected_order_updated_at,demo_accepted):
    """Bind an exact cached VND quote to a durable owner attempt before returning its signed sandbox URL."""
    user=orders.actor(request,lock=True);orders.history_gate();p=gate()
    if demo_accepted is not True:raise DomainError(ErrorCode.SANDBOX_ACK_REQUIRED,'demoAccepted')
    if not isinstance(expected_order_updated_at,datetime) or timezone.is_naive(expected_order_updated_at):
        raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedOrderUpdatedAt')
    id=identifier(order_id,'orderId');ref=reference(client_reference)
    hashed=digest([id,expected_order_updated_at.isoformat(),True])
    existing=SandboxPayment.objects.filter(user=user,client_reference=ref).first()
    if existing:
        if existing.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return project(existing),False
    row=OrderPlacement.objects.select_for_update().filter(pk=id,user=user,state__in=orders.CREATED).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'orderId')
    quote=row.snapshot
    from django.utils.dateparse import parse_datetime
    if parse_datetime(quote['updated_at'])!=expected_order_updated_at:raise DomainError(ErrorCode.CONFLICT,'expectedOrderUpdatedAt')
    amount=Decimal(quote['total']['gross']['amount'])
    if (quote['total']['gross']['currency']!='VND' or not amount.is_finite() or amount!=amount.to_integral_value()
        or not 1<=amount<=p['max_amount'] or quote['is_paid'] or quote['status'] not in ('UNCONFIRMED','UNFULFILLED')):
        raise DomainError(ErrorCode.SANDBOX_PAYMENT_UNSUPPORTED)
    attempts=SandboxPayment.objects.filter(placement=row)
    if attempts.filter(status__in=('SUCCEEDED','REVIEW_REQUIRED')).exists() or attempts.filter(status='PENDING',expires_at__gt=timezone.now()).exists():
        raise DomainError(ErrorCode.CONFLICT,'orderId')
    if attempts.count()>=p['max_attempts']:raise DomainError(ErrorCode.SANDBOX_PAYMENT_LIMIT)
    try:ip=str(ipaddress.ip_address(request.META.get('REMOTE_ADDR','')))
    except (ValueError,AttributeError):raise DomainError(ErrorCode.VALIDATION_INVALID,'requestIp') from None
    now=timezone.now().replace(microsecond=0);expires=now+timedelta(minutes=p['expiry_minutes'])
    attempt=SandboxPayment(placement=row,user=user,client_reference=ref,digest=hashed,reference=uuid.uuid4().hex,
        merchant_code=settings.VNPAY_SANDBOX_TMN_CODE,amount=amount,expires_at=expires)
    params=dict(vnp_Version='2.1.0',vnp_Command='pay',vnp_TmnCode=attempt.merchant_code,vnp_Amount=str(int(amount)*100),vnp_CurrCode='VND',
        vnp_TxnRef=attempt.reference,vnp_OrderInfo=order_info(attempt),vnp_OrderType='other',vnp_Locale='vn',vnp_ReturnUrl=p['return_url'],vnp_IpAddr=ip,
        vnp_CreateDate=now.astimezone(VN).strftime('%Y%m%d%H%M%S'),vnp_ExpireDate=expires.astimezone(VN).strftime('%Y%m%d%H%M%S'))
    attempt.payment_url=GATEWAY+'?'+canonical(params)+'&vnp_SecureHash='+signature(params)
    attempt.save()
    return project(attempt),True


def listing(request,order_id):
    user=orders.actor(request);orders.history_gate();gate()
    row=OrderPlacement.objects.filter(pk=identifier(order_id,'orderId'),user=user,state__in=orders.CREATED).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'orderId')
    return [project(attempt) for attempt in SandboxPayment.objects.filter(placement=row,user=user).order_by('-id')[:config()['max_attempts']]]


def verified(request):
    """Reject duplicates, oversized/malformed query data and invalid MAC before any database lookup."""
    gate();raw=request.META.get('QUERY_STRING','')
    if len(raw.encode())>config()['max_callback_bytes']:raise ValueError('Invalid callback')
    pairs=list(request.GET.lists())
    if not 1<=len(pairs)<=30:raise ValueError('Invalid callback')
    params={}
    for key,values in pairs:
        if not re.fullmatch(r'vnp_[A-Za-z]{1,40}',key) or len(values)!=1 or len(values[0])>512 or any(ord(c)<32 or ord(c)==127 for c in values[0]):
            raise ValueError('Invalid callback')
        params[key]=values[0]
    mac=params.pop('vnp_SecureHash','');kind=params.pop('vnp_SecureHashType',None)
    if kind is not None and kind.upper()!='HMACSHA512':raise ValueError('Invalid algorithm')
    if not re.fullmatch(r'[0-9A-Fa-f]{128}',mac) or not hmac.compare_digest(signature(params),mac.lower()):raise ValueError('Invalid signature')
    if params.get('vnp_TmnCode')!=settings.VNPAY_SANDBOX_TMN_CODE:raise ValueError('Wrong merchant')
    return params


def response(code):
    messages={'00':'Confirm Success','01':'Order not found','02':'Order already confirmed','04':'Invalid amount or order binding','97':'Invalid signature','99':'Unable to process callback'}
    return dict(RspCode=code,Message=messages[code])


@transaction.atomic
def process_ipn(params):
    """Apply a verified sandbox callback once. No native query/mutation or payment/receipt side effects."""
    ref=params.get('vnp_TxnRef','')
    if not re.fullmatch(r'[a-f0-9]{32}',ref):return response('01')
    row=SandboxPayment.objects.select_for_update().filter(reference=ref).first()
    if row is None:return response('01')
    amount=params.get('vnp_Amount','')
    if (not re.fullmatch(r'[0-9]{1,12}',amount) or int(amount)!=int(row.amount)*100
        or params.get('vnp_CurrCode','VND')!='VND' or params.get('vnp_TmnCode')!=row.merchant_code or params.get('vnp_OrderInfo')!=order_info(row)):
        return response('04')
    code=params.get('vnp_ResponseCode','');status=params.get('vnp_TransactionStatus','');number=params.get('vnp_TransactionNo','');bank=params.get('vnp_BankCode','')
    if not re.fullmatch(r'[0-9]{2}',code) or not re.fullmatch(r'[0-9]{2}',status) or not re.fullmatch(r'[0-9]{1,15}',number) or not re.fullmatch(r'[A-Za-z0-9]{3,20}',bank):
        return response('99')
    paid_at=None;pay_date=params.get('vnp_PayDate','')
    if pay_date:
        try:
            if not re.fullmatch(r'[0-9]{14}',pay_date):raise ValueError('Invalid date')
            paid_at=datetime.strptime(pay_date,'%Y%m%d%H%M%S').replace(tzinfo=VN)
        except ValueError:return response('99')
    if status=='01':return response('99')
    if code=='00' and status=='00' and (paid_at is None or not row.created_at.replace(microsecond=0)<=paid_at<=row.expires_at):return response('99')
    # Ignore optional transport fields in the replay digest; compare the normalized observation.
    hashed=digest([ref,amount,code,status,number,bank,pay_date])
    if row.status!='PENDING':return response('02' if row.callback_digest==hashed else '99')
    if status=='00' and code=='00':state='SUCCEEDED'
    elif status in ('02',) and code not in ('00','07'):state='FAILED'
    else:state='REVIEW_REQUIRED'
    row.status=state;row.response_code=code;row.transaction_status=status;row.transaction_number=number;row.bank_code=bank
    row.paid_at=paid_at;row.callback_digest=hashed;row.callback_at=timezone.now()
    row.save(update_fields=['status','response_code','transaction_status','transaction_number','bank_code','paid_at','callback_digest','callback_at'])
    return response('00')

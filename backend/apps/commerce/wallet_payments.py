# SPDX-License-Identifier: AGPL-3.0-only
"""Single-shop order purchases with fuzcake test credits and conserved balances.

Reservations commit with the native-create intent. Uncertain native outcomes
retain credit; only proven rejection/cancellation or eligible settlement removes
that reservation. No native payment, bank transfer or cash posting is issued.
"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.accounts.backends import LocalAwareBackend
from apps.accounts.models import User
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from apps.fuzcake.models import Wallet, WalletEntry, Persona
from apps.fuzcake.wallet import CAPACITY
from . import orders, order_client, cancellations, order_governance as governance
from .demo_shipping import reference, digest
from .models import (OrderPlacement, OrderReceiptConfirmation, OrderCancellationRequest,
    OrderCancellationExecution, SellerOrderWork, DemoShipment, WalletOrderPayment as Payment,
    WalletPaymentEvent as Event, WalletSettlementCursor, WalletPaymentTermsVersion)

METHOD='FUZCAKE_WALLET'
TERMINAL=('VOIDED','REFUNDED','RELEASED')


def config():return settings.POLICY['wallet_payments']


def terms_digest():
    p=config()
    return digest([METHOD,'VND',p['terms_version'],p['instructions'],p['release_days']])


def frozen_terms():
    return {**{key:config()[key] for key in ('terms_version','instructions','release_days')},'terms_digest':terms_digest()}


def actor(request,side='buyer',write=False):
    user=orders.actor(request)
    if not settings.FUZCAKE_ENABLED:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if side=='seller' and user.role not in ('SELLER','ADMIN'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if side=='admin':
        permitted=user.has_perm('commerce.manage_wallet_payments') or not write and user.has_perm('commerce.view_wallet_payments')
        if user.role!='ADMIN' or not permitted:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    return user


def new_gate(request,total,currency,expected_terms):
    user=actor(request)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    if expected_terms!=terms_digest():raise DomainError(ErrorCode.CONFLICT,'walletTermsDigest','Wallet payment terms changed. Reload checkout and review them before paying.')
    if currency!='VND' or total<=0 or total!=total.to_integral_value() or total>config()['max_amount_vnd']:
        raise DomainError(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,'expectedTotal','Choose a supported whole-VND order amount for this wallet.')
    if not Persona.objects.filter(user=user).exists():raise DomainError(ErrorCode.AUTH_FORBIDDEN)


def scoped(user,side):
    rows=Payment.objects.select_related('placement','buyer_wallet__user','seller_wallet__user','store')
    if side=='buyer':return rows.filter(buyer_wallet__user=user)
    if side=='seller':return rows.filter(seller_wallet__user=user,store__owner=user)
    return rows


def owned(user,id,side):
    row=scoped(user,side).filter(pk=identifier(id)).first()
    if row is None:raise DomainError(ErrorCode.NOT_FOUND,'id')
    return row


def delivery_fact(row):
    work=SellerOrderWork.objects.select_related('shipment').filter(entitlement__placement=row.placement,
        entitlement__seller_id=row.seller_wallet.user_id,entitlement__store=row.store,status='HANDED_OVER').first()
    shipment=work.shipment if (work and work.shipment_id and work.shipment.status=='DELIVERED') else None
    if shipment is None:
        shipment=DemoShipment.objects.filter(placement=row.placement,status='DELIVERED').order_by('-id').first()
    if shipment is None or shipment.status!='DELIVERED':return None
    latest=shipment.events.order_by('-revision').first()
    if latest is None or latest.status!='DELIVERED' or latest.revision!=shipment.revision:return None
    previous=shipment.events.exclude(status='DELIVERED').order_by('-revision').first()
    first=shipment.events.filter(status='DELIVERED',revision__gt=previous.revision if previous else 0).order_by('revision').first()
    if first is None:return None
    # Occurrence dates can be corrected/backdated; the grace period uses the
    # first recorded delivery of the current uninterrupted delivered state.
    return dict(shipment_id=shipment.pk,revision=shipment.revision,recorded_at=first.recorded_at,
        release_at=first.recorded_at+timedelta(days=row.release_days))


def blocked(order):
    from apps.auctions.models import MarketplaceOrderBinding
    auction_dispute=MarketplaceOrderBinding.objects.filter(placement=order,active=True,offer__payment_disputed_at__isnull=False).exists()
    return auction_dispute or governance.active_cases(order) or OrderCancellationRequest.objects.filter(placement=order,status__in=cancellations.ACTIVE).exists()


def project(row):
    fact=delivery_fact(row)
    from apps.auctions.settlement import quoted_fee
    fee=quoted_fee(row)
    from apps.auctions.models import AuctionPlatformFee
    return dict(platform_fee_collected=AuctionPlatformFee.objects.filter(payment=row).exists(),platform_fee=dict(amount=str(fee),currency=row.currency),seller_amount=dict(amount=str(row.amount-fee),currency=row.currency),id=row.pk,order_id=row.placement_id,store_name=row.store.name,
        amount=dict(amount=format(row.amount,'f'),currency=row.currency),status=row.status,revision=row.revision,
        release_days=row.release_days,release_at=fact['release_at'] if fact else None,
        has_open_case=bool(blocked(row.placement)),release_review_required=row.release_review_required,terms=row.terms,source=METHOD,test_credit=True,
        native_payment_created=False,created_at=row.created_at,updated_at=row.updated_at,completed_at=row.completed_at,
        events=[dict(revision=e.revision,status=e.status,kind=e.kind,display_name=e.actor.display_name if e.actor_id else 'Platform settlement',created_at=e.created_at)
            for e in row.events.select_related('actor').order_by('revision')])


def detail(request,id,side='buyer'):return project(owned(actor(request,side),id,side))


def listing(request,side='buyer',first=None,before_id=None,status=None,release_review_required=None):
    rows=scoped(actor(request,side),side)
    if status is not None:
        if status not in ('RESERVED','HELD',*TERMINAL):raise DomainError(ErrorCode.VALIDATION_INVALID,'status')
        rows=rows.filter(status=status)
    if release_review_required is not None:
        if type(release_review_required) is not bool:raise DomainError(ErrorCode.VALIDATION_INVALID,'releaseReviewRequired')
        rows=rows.filter(release_review_required=release_review_required)
    size=config()['page_size'] if first is None else first
    if type(size) is not int or not 1<=size<=config()['page_size']:raise DomainError(ErrorCode.VALIDATION_INVALID,'first')
    count=rows.count()
    if before_id is not None:rows=rows.filter(pk__lt=identifier(before_id,'beforeId'))
    batch=list(rows.order_by('-id')[:size+1]);visible=batch[:size]
    return dict(items=[project(row) for row in visible],total_count=count,has_next_page=len(batch)>size,end_id=visible[-1].pk if visible else None)


def append(row,user,ref,hashed,kind,buyer,seller=None):
    Event.objects.create(payment=row,actor=user,client_reference=ref,digest=hashed,revision=row.revision,status=row.status,
        kind=kind,buyer_balance=buyer.balance,buyer_held=buyer.held_balance,seller_balance=seller.balance if seller else None)


def reserve(request,placement,wallet_scope,wallet_terms_digest):
    """Caller holds buyer and placement in the durable native-create intent."""
    user=actor(request);new_gate(request,placement.expected_total,placement.currency,wallet_terms_digest)
    bindings={(line['store_id'],line['seller_id']) for line in placement.seller_snapshot}
    if len(bindings)!=1:raise DomainError(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,'paymentMethod')
    store_id,seller_id=next(iter(bindings))
    from apps.stores.models import Store
    store=Store.objects.filter(pk=store_id,owner_id=seller_id,is_suspended=False).first()
    seller=User.objects.filter(pk=seller_id,role__in=['SELLER','ADMIN']).first()
    if store is None or seller is None or seller_id==user.pk or not LocalAwareBackend().user_can_authenticate(seller):
        raise DomainError(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,'paymentMethod')
    buyer=Wallet.objects.select_for_update().filter(user=user).first()
    receiver=Wallet.objects.filter(user=seller).first()
    if buyer is not None:
        from apps.fuzcake.wallet import check_scope
        check_scope(buyer,wallet_scope)
    if buyer is None or receiver is None or not Persona.objects.filter(user=seller).exists():raise DomainError(ErrorCode.ORDER_PAYMENT_UNSUPPORTED,'paymentMethod')
    if buyer.balance-buyer.held_balance<placement.expected_total:
        available=buyer.balance-buyer.held_balance
        raise DomainError(ErrorCode.WALLET_INSUFFICIENT_FUNDS,params=dict(currency='VND',
            required=str(placement.expected_total),availableForPayment=str(available),shortfall=str(placement.expected_total-available)))
    if Event.objects.filter(actor=user,client_reference=placement.client_reference).exists():raise DomainError(ErrorCode.CONFLICT,'clientReference')
    terms=placement.terms_snapshot['wallet']
    version,_=WalletPaymentTermsVersion.objects.get_or_create(version=terms['terms_version'],defaults={'digest':wallet_terms_digest,'terms':terms})
    if version.digest!=wallet_terms_digest or version.terms!=terms:
        raise DomainError(ErrorCode.CONFLICT,'termsVersion','Wallet checkout is temporarily unavailable while the platform updates its terms. Choose another payment method or contact support.')
    buyer.held_balance+=placement.expected_total;buyer.save(update_fields=['held_balance'])
    row=Payment.objects.create(placement=placement,buyer_wallet=buyer,seller_wallet=receiver,store=store,
        amount=placement.expected_total,release_days=config()['release_days'],terms=placement.terms_snapshot['wallet'])
    append(row,user,placement.client_reference,placement.digest,'RESERVED',buyer)


def native_created(order):
    """No new debit: reconcile only the already-reserved, matching order."""
    row=Payment.objects.select_for_update().filter(placement=order).first()
    if row is None or row.status!='RESERVED' or order.state!='CREATED' or order.attention_reasons:return
    entitlements=list(order.seller_entitlements.all())
    if len(entitlements)!=1:return
    ent=entitlements[0]
    if (ent.store_id,ent.seller_id)!=(row.store_id,row.seller_wallet.user_id):return
    if (ent.line_snapshot is None or ent.line_snapshot_updated_at!=parse_datetime(order.snapshot['updated_at'])
            or order.snapshot['is_paid'] or Decimal(order.snapshot['total_charged']['amount'])!=0
            or Decimal(order.snapshot['total']['gross']['amount'])!=row.amount):return
    row.status='HELD';row.revision+=1;row.save(update_fields=['status','revision','updated_at'])
    buyer=Wallet.objects.get(pk=row.buyer_wallet_id)
    append(row,None,uuid.uuid4(),digest(['NATIVE_CREATED',row.pk]),'CREATED',buyer)


def native_rejected(order):
    """Caller holds buyer/order; only explicit classified rejection releases credit."""
    row=Payment.objects.select_for_update().filter(placement=order,status='RESERVED').first()
    if row is None:return
    buyer=Wallet.objects.select_for_update().get(pk=row.buyer_wallet_id)
    if buyer.held_balance<row.amount:raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    buyer.held_balance-=row.amount;buyer.save(update_fields=['held_balance'])
    row.status='VOIDED';row.revision+=1;row.completed_at=timezone.now();row.save(update_fields=['status','revision','completed_at','updated_at'])
    append(row,None,uuid.uuid4(),digest(['NATIVE_REJECTED',row.pk]),'VOIDED',buyer)


def read_native(row):
    from .cancellation_execution import PREFLIGHT
    data=order_client.query(PREFLIGHT,{'id':row.placement.native_order_id})
    if not isinstance(data,dict) or data.get('order') is None:raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE)
    return data['order']


def native_facts(order,row,native,allow_canceled_refund=False):
    id,snapshot=orders.native_order(native,order)
    from apps.auctions.checkout import refundable_reservation
    recovery=allow_canceled_refund and snapshot['status']=='CANCELED' and refundable_reservation(order,row)
    if (id!=order.native_order_id or order.payment_method!=METHOD or not recovery and (order.state!='CREATED' or order.attention_reasons)
            or order.user_id!=row.buyer_wallet.user_id or order.expected_total!=row.amount or order.currency!='VND'):
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    if order.snapshot and parse_datetime(snapshot['updated_at'])<parse_datetime(order.snapshot['updated_at']):raise DomainError(ErrorCode.CONFLICT,'order')
    if (snapshot['is_paid'] or snapshot['charge_status']!='NONE' or Decimal(snapshot['total_charged']['amount'])!=0
            or not recovery and Decimal(snapshot['total']['gross']['amount'])!=row.amount or native.get('authorizeStatus')!='NONE'
            or Decimal(orders.money(native.get('totalAuthorized'),'VND')['amount'])!=0
            or any(native.get(key)!=[] for key in ('transactions','payments','giftCards'))):
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    metadata=native.get('metadata')
    if not isinstance(metadata,list) or [item.get('value') for item in metadata if isinstance(item,dict) and item.get('key')=='cxtra.payment_method']!=[METHOD]:
        raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
    return snapshot


def replay(user,ref,hashed,side):
    event=Event.objects.filter(actor=user,client_reference=ref).first()
    if event:
        if event.digest!=hashed:raise DomainError(ErrorCode.CONFLICT,'clientReference')
        return owned(user,event.payment_id,side)


def execute(request,id,expected_revision,client_reference,action,acknowledged,side='buyer'):
    if action not in ('COMPLETE','RELEASE','REFUND'):raise DomainError(ErrorCode.VALIDATION_INVALID,'action')
    if acknowledged is not True:raise DomainError(ErrorCode.OPERATION_ACK_REQUIRED)
    if type(expected_revision) is not int or not 1<=expected_revision<=2147483646:raise DomainError(ErrorCode.VALIDATION_INVALID,'expectedRevision')
    user=actor(request,side,write=side=='admin');preview=owned(user,id,side)
    ref=reference(client_reference);hashed=digest([preview.pk,expected_revision,action])
    old=replay(user,ref,hashed,side)
    if old:return project(old),False
    if side=='buyer' and action=='RELEASE':raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    native=read_native(preview)
    return commit(preview,native,request,side,action,expected_revision,ref,hashed)


def commit(preview,native,request,side,action,expected_revision,ref,hashed):
    with transaction.atomic():
        ids=[preview.buyer_wallet.user_id,preview.seller_wallet.user_id]
        if request is not None:ids.append(request.user.pk)
        users={user.pk:user for user in User.objects.select_for_update().filter(pk__in=ids).order_by('pk')}
        user=actor(request,side,write=side=='admin') if request else None
        if request is None and (not settings.FUZCAKE_ENABLED or not config()['auto_release_enabled']):raise DomainError(ErrorCode.FEATURE_DISABLED)
        order=OrderPlacement.objects.select_for_update().get(pk=preview.placement_id)
        row=Payment.objects.select_for_update().select_related('buyer_wallet','seller_wallet','store').get(pk=preview.pk)
        if user is not None:
            if not scoped(user,side).filter(pk=row.pk).exists():raise DomainError(ErrorCode.NOT_FOUND,'id')
            old=replay(user,ref,hashed,side)
            if old:return project(old),False
        if row.revision!=expected_revision:raise DomainError(ErrorCode.CONFLICT,'expectedRevision')
        late_receipt=action=='COMPLETE' and row.status=='RELEASED'
        if request is None and row.release_review_required:raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
        from apps.auctions.checkout import refundable_reservation
        reserved_refund=action=='REFUND' and refundable_reservation(order,row)
        if row.status!='HELD' and not late_receipt and not reserved_refund:raise DomainError(ErrorCode.WALLET_ORDER_STATE)
        snapshot=native_facts(order,row,native,allow_canceled_refund=reserved_refund)
        wallets={w.pk:w for w in Wallet.objects.select_for_update().filter(pk__in=[row.buyer_wallet_id,row.seller_wallet_id]).order_by('pk')}
        buyer=wallets[row.buyer_wallet_id];seller=wallets[row.seller_wallet_id]
        if not late_receipt and buyer.held_balance<row.amount:raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
        if action=='REFUND':
            execution=OrderCancellationExecution.objects.filter(placement=order,state='CONFIRMED').select_related('request').first()
            # The permanent execution latch was authorized under whole-order
            # party-consent locks. Inquiry retention must not erase refund proof.
            if snapshot['status']!='CANCELED' or governance.active_cases(order) or execution is None:
                raise DomainError(ErrorCode.ORDER_CONSENT_REQUIRED)
            # Refund returns exactly the original buyer's held credit, never a
            # client-supplied amount, bank account or alternate wallet.
            buyer.held_balance-=row.amount;buyer.save(update_fields=['held_balance'])
            row.status='REFUNDED';kind='REFUNDED'
        else:
            governance.verify_full_binding(order,native)
            if not order.seller_entitlements.filter(store=row.store,seller_id=row.seller_wallet.user_id).exists():
                raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
            if snapshot['status']=='CANCELED' or not late_receipt and blocked(order):raise DomainError(ErrorCode.SELLER_ORDER_HOLD)
            if not late_receipt and (not all(LocalAwareBackend().user_can_authenticate(users[id]) for id in ids[:2])
                    or users[seller.user_id].role not in ('SELLER','ADMIN') or row.store.owner_id!=seller.user_id or row.store.is_suspended):
                raise DomainError(ErrorCode.WALLET_PAYMENT_REVIEW_REQUIRED)
            fact=delivery_fact(row)
            if fact is None:raise DomainError(ErrorCode.ORDER_RECEIPT_NOT_READY)
            receipt=OrderReceiptConfirmation.objects.filter(placement=order,confirmed_by_id=buyer.user_id).first()
            if action=='COMPLETE':
                if user.pk!=buyer.user_id:raise DomainError(ErrorCode.AUTH_FORBIDDEN)
                if late_receipt and receipt is not None:raise DomainError(ErrorCode.CONFLICT,'received','Receipt has already been confirmed for this order.')
                if receipt is None:
                    if OrderReceiptConfirmation.objects.filter(confirmed_by=user,client_reference=ref).exists():raise DomainError(ErrorCode.CONFLICT,'clientReference')
                    receipt=OrderReceiptConfirmation.objects.create(placement=order,confirmed_by=user,client_reference=ref,
                        delivery_revision=fact['revision'],delivery_digest=digest(['WALLET_RECEIPT',fact['shipment_id'],fact['revision']]),
                        snapshot=dict(source='FUZCAKE_WALLET_BUYER_RECEIPT',order_status=snapshot['status'],order_updated_at=snapshot['updated_at'],shipment_id=fact['shipment_id']))
            elif receipt is None and timezone.now()<fact['release_at']:raise DomainError(ErrorCode.ORDER_RECEIPT_NOT_READY)
            if late_receipt:
                row.revision+=1;row.save(update_fields=['revision','updated_at'])
                append(row,user,ref,hashed,'BUYER_RECEIPT',buyer,seller)
                return project(row),True
            from apps.auctions.settlement import fee_for, collect_fee
            platform_fee=fee_for(row)
            seller_amount=row.amount-platform_fee
            if seller.balance+seller_amount>CAPACITY:raise DomainError(ErrorCode.WALLET_RECIPIENT_LIMIT)
            buyer.balance-=row.amount;buyer.held_balance-=row.amount;seller.balance+=seller_amount
            buyer.save(update_fields=['balance','held_balance']);seller.save(update_fields=['balance'])
            row.debit_entry=WalletEntry.objects.create(wallet=buyer,reference=f'wallet-order:{row.pk}:debit',amount=-row.amount)
            row.credit_entry=WalletEntry.objects.create(wallet=seller,reference=f'wallet-order:{row.pk}:credit',amount=seller_amount)
            collect_fee(row,platform_fee)
            row.status='RELEASED';kind='BUYER_RELEASE' if action=='COMPLETE' else 'ADMIN_RELEASE' if request else 'AUTO_RELEASE'
        cancellations.cache_native(order,native)
        row.revision+=1;row.completed_at=timezone.now();row.release_review_required=False
        row.save(update_fields=['status','revision','completed_at','debit_entry','credit_entry','release_review_required','updated_at'])
        if reserved_refund:
            from apps.auctions.checkout import refunded
            refunded(order)
            buyer.refresh_from_db()
        append(row,user,ref,hashed,kind,buyer,seller if row.status=='RELEASED' else None)
        return project(row),True


def settle_due():
    """Bounded rotating scan; no consent or buyer receipt is fabricated by time."""
    result=dict(scanned=0,released=0,blocked=0)
    if not settings.FUZCAKE_ENABLED or not config()['auto_release_enabled']:return result
    with transaction.atomic():
        cursor,_=WalletSettlementCursor.objects.select_for_update().get_or_create(pk=1)
        if cursor.last_id>=cursor.end_id:
            cursor.last_id=0
            cursor.end_id=Payment.objects.filter(status='HELD').aggregate(last=Max('pk'))['last'] or 0
        rows=list(Payment.objects.filter(status='HELD',pk__gt=cursor.last_id,pk__lte=cursor.end_id).order_by('id')[:config()['batch_size']])
        cursor.last_id=rows[-1].pk if rows else cursor.end_id
        cursor.save(update_fields=['last_id','end_id'])
    for item in rows:
        result['scanned']+=1
        try:
            preview=Payment.objects.select_related('placement','buyer_wallet','seller_wallet').get(pk=item.pk)
            fact=delivery_fact(preview)
            if fact is None or blocked(preview.placement) or preview.release_review_required:continue
            receipt=OrderReceiptConfirmation.objects.filter(placement=preview.placement,confirmed_by_id=preview.buyer_wallet.user_id).exists()
            if not receipt and timezone.now()<fact['release_at']:continue
            ref=uuid.uuid4()
            _,changed=commit(preview,read_native(preview),None,'admin','RELEASE',preview.revision,ref,digest(['AUTO_RELEASE',preview.pk,preview.revision]))
            result['released']+=int(changed)
        except DomainError:result['blocked']+=1
    return result


def pause_for_complaint(order,user,complaint,case_kind="ORDER_COMPLAINT"):
    """Caller holds the order; closure alone must never restart automatic payout."""
    row=Payment.objects.select_for_update().filter(placement=order,status__in=['RESERVED','HELD']).first()
    if row is None:return
    buyer=Wallet.objects.select_for_update().get(pk=row.buyer_wallet_id)
    row.release_review_required=True;row.revision+=1
    row.save(update_fields=['release_review_required','revision','updated_at'])
    proof=['DISPUTE_OPENED',row.pk,complaint.pk]
    if case_kind!='ORDER_COMPLAINT':proof=['DISPUTE_OPENED',row.pk,case_kind,str(complaint.pk)]
    append(row,user,uuid.uuid4(),digest(proof),'DISPUTE_OPENED',buyer)

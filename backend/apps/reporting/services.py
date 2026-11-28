# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded cached order-cohort analytics; no bank settlement, arbitrary FX or demo-money recognition."""
from datetime import date, datetime, time, timedelta, timezone as dt_timezone
from decimal import Decimal, Inexact, InvalidOperation, localcontext
from zoneinfo import ZoneInfo
from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store
from apps.commerce import orders
from apps.commerce.models import OrderPlacement, OrderSellerEntitlement, SellerOrderWork, OrderCancellationRequest, SandboxPayment

PAYABLE=('UNCONFIRMED','UNFULFILLED','PARTIALLY_FULFILLED','FULFILLED')
CHARGES=('NONE','PARTIAL','FULL','OVERCHARGED')


def config():return settings.POLICY['reporting']


def actor(request,platform):
    current=require_user(request);user=User.objects.get(pk=current.pk)
    if not user.is_active:raise DomainError(ErrorCode.AUTH_REQUIRED)
    if platform:
        if user.role!='ADMIN' or not user.has_perm('commerce.view_order_reports'):raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    elif user.role!='SELLER':
        from apps.fuzcake.models import Persona
        if user.role!='ADMIN' or not settings.FUZCAKE_ENABLED or not Persona.objects.filter(user=user).exists():
            raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    if not config()['enabled']:raise DomainError(ErrorCode.FEATURE_DISABLED)
    return user


def period(date_from,date_to):
    """Date range is half-open in the configured report zone; the cohort uses local intent creation, not cash receipt time."""
    if type(date_from) is not date or type(date_to) is not date or not 0<(date_to-date_from).days<=config()['max_days']:
        raise DomainError(ErrorCode.VALIDATION_INVALID,'dateTo')
    zone=ZoneInfo(config()['time_zone'])
    return datetime.combine(date_from,time.min,zone).astimezone(dt_timezone.utc),datetime.combine(date_to,time.min,zone).astimezone(dt_timezone.utc),zone


def invalid():raise DomainError(ErrorCode.REPORT_DATA_UNAVAILABLE)


def amount(value,currency):
    try:
        if not isinstance(value,dict) or value['currency']!=currency or not isinstance(value['amount'],str) or len(value['amount'])>100:raise ValueError('Invalid cached money')
        number=Decimal(value['amount'])
        if not number.is_finite() or number<0:raise ValueError('Invalid cached money')
        return number
    except (KeyError,ValueError,TypeError,InvalidOperation):invalid()


def line_values(lines,currency):
    if not isinstance(lines,list) or not lines or len(lines)>settings.POLICY['orders']['max_order_lines']:invalid()
    total=Decimal('0');quantity=0
    for line in lines:
        if not isinstance(line,dict) or type(line.get('quantity')) is not int or line['quantity']<1:invalid()
        try:total+=amount(line['total_price']['gross'],currency)
        except (KeyError,TypeError):invalid()
        quantity+=line['quantity']
    return total,quantity


def fresh_lines(entitlement,work,order):
    """Use only a native-proven store slice observed at the same native version as the order snapshot."""
    date=parse_datetime(order.snapshot['updated_at'])
    if entitlement.line_snapshot is not None and entitlement.line_snapshot_updated_at==date:return entitlement.line_snapshot
    if work and work.snapshot.get('native_updated_at')==order.snapshot['updated_at']:return work.snapshot.get('lines')
    return None


def group(currency,platform):
    return dict(currency=currency,order_count=0,fully_paid_order_count=0,partially_charged_order_count=0,returned_order_count=0,
        payment_review_order_count=0,missing_line_snapshot_count=0,missing_paid_line_snapshot_count=0,stale_order_count=0,
        observed_gross_value=Decimal('0'),fully_paid_order_gross_value=Decimal('0'),
        observed_native_charged_amount=Decimal('0') if platform else None,line_quantity=0,status_counts={})


def update(group,order,lines,platform,now):
    snapshot=order.snapshot
    try:
        state=snapshot['status'];charge=snapshot['charge_status'];paid=snapshot['is_paid']
        if state not in orders.STATUSES or type(paid) is not bool or order.observed_at is None:invalid()
        parse_date=parse_datetime(snapshot['updated_at'])
        if parse_date is None or timezone.is_naive(parse_date):invalid()
        gross=amount(snapshot['total']['gross'],order.currency)
        charged=amount(snapshot['total_charged'],order.currency)
        group['order_count']+=1;group['status_counts'][state]=group['status_counts'].get(state,0)+1
        returned=state in ('RETURNED','PARTIALLY_RETURNED')
        review=charge not in CHARGES or (paid and charge not in ('FULL','OVERCHARGED')) or (not paid and charge in ('FULL','OVERCHARGED')) or returned
        fully_paid=paid and charge in ('FULL','OVERCHARGED') and state in PAYABLE
        group['fully_paid_order_count']+=int(fully_paid);group['partially_charged_order_count']+=int(charge=='PARTIAL')
        group['returned_order_count']+=int(returned);group['payment_review_order_count']+=int(review)
        group['stale_order_count']+=int(order.observed_at<now-timedelta(hours=config()['max_snapshot_age_hours']))
        if platform:
            group['observed_gross_value']+=gross;group['observed_native_charged_amount']+=charged
            if fully_paid:group['fully_paid_order_gross_value']+=gross
            group['line_quantity']+=line_values(snapshot['lines'],order.currency)[1]
        elif lines is None:
            group['missing_line_snapshot_count']+=1
            group['missing_paid_line_snapshot_count']+=int(fully_paid)
        else:
            value,quantity=line_values(lines,order.currency)
            group['observed_gross_value']+=value;group['line_quantity']+=quantity
            if fully_paid:group['fully_paid_order_gross_value']+=value
    except (KeyError,TypeError,ValueError):invalid()


def finish(group):
    result={**group,'status_counts':[dict(status=status,count=group['status_counts'][status]) for status in orders.STATUSES if status in group['status_counts']]}
    if group['missing_line_snapshot_count']:result['observed_gross_value']=None;result['line_quantity']=None
    if group['missing_paid_line_snapshot_count']:result['fully_paid_order_gross_value']=None
    return result


def overview(request,date_from,date_to,platform=False):
    """Aggregate a bounded authorized cohort in one currency at a time; never return raw identities, native IDs or contacts."""
    user=actor(request,platform);start,end,zone=period(date_from,date_to);now=timezone.now();limit=config()['max_orders']
    store=None;entitlements={};works={}
    if platform:
        rows=list(OrderPlacement.objects.filter(created_at__gte=start,created_at__lt=end).order_by('id')[:limit+1])
    else:
        store=Store.objects.filter(owner=user).first()
        if store is None:raise DomainError(ErrorCode.NOT_FOUND,'store')
        selected=list(OrderSellerEntitlement.objects.select_related('placement').filter(seller=user,store=store,store__owner=user,
            placement__state__in=orders.CREATED,placement__created_at__gte=start,placement__created_at__lt=end).order_by('id')[:limit+1])
        entitlements={item.placement_id:item for item in selected};rows=[item.placement for item in selected]
        works={work.entitlement_id:work for work in SellerOrderWork.objects.filter(entitlement_id__in=[item.pk for item in selected])}
    if len(rows)>limit:raise DomainError(ErrorCode.REPORT_SCAN_LIMIT)
    ids=[row.pk for row in rows]
    demo_work=SellerOrderWork.objects.filter(entitlement__placement_id__in=ids,status='HANDED_OVER')
    if not platform:demo_work=demo_work.filter(entitlement__seller=user,entitlement__store=store)
    handovers=demo_work.count()
    active=OrderCancellationRequest.objects.filter(placement_id__in=ids,status__in=['OPEN','IN_REVIEW','AWAITING_NATIVE_CANCELLATION'])
    if not platform:active=active.filter(Q(requester_kind='CUSTOMER')|Q(entitlement_id__in=[item.pk for item in entitlements.values()]))
    holds=active.values('placement_id').distinct().count()
    sandbox=SandboxPayment.objects.filter(placement_id__in=ids,status='SUCCEEDED').count() if platform else None
    totals={};daily={};observed=[];unresolved=0;rejected=0;order_count=0
    try:
        with localcontext() as context:
            context.prec=80;context.traps[Inexact]=True
            for row in rows:
                if row.state in orders.PENDING:unresolved+=1;continue
                if row.state=='REJECTED':rejected+=1;continue
                if row.state not in orders.CREATED or not row.native_order_id or row.snapshot is None:invalid()
                day=row.created_at.astimezone(zone).date();currency=row.currency
                if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isalpha() or not currency.isupper():invalid()
                lines=None if platform else fresh_lines(entitlements[row.pk],works.get(entitlements[row.pk].pk),row)
                totals.setdefault(currency,group(currency,platform));daily.setdefault(day,{})
                daily[day].setdefault(currency,group(currency,platform))
                update(totals[currency],row,lines,platform,now);update(daily[day][currency],row,lines,platform,now)
                observed.append(row.observed_at);order_count+=1
    except (InvalidOperation,Inexact,KeyError,TypeError,ValueError,OverflowError):invalid()
    groups=[finish(totals[key]) for key in sorted(totals)];warnings=['ONLY_CXTRA_ORDER_COHORT']
    if not platform:warnings.append('ONLY_PROVEN_STORE_ORDERS')
    if unresolved:warnings.append('UNRESOLVED_ORDER_INTENTS')
    if any(g['stale_order_count'] for g in groups):warnings.append('STALE_NATIVE_OBSERVATIONS')
    if any(g['missing_line_snapshot_count'] for g in groups):warnings.append('MISSING_CURRENT_STORE_LINES')
    if any(g['payment_review_order_count'] for g in groups):warnings.append('PAYMENT_OR_RETURN_REQUIRES_REVIEW')
    days=[]
    for offset in range((date_to-date_from).days):
        day=date_from+timedelta(days=offset);values=daily.get(day,{})
        days.append(dict(date=day,currency_groups=[finish(values[key]) for key in sorted(values)]))
    return dict(scope='PLATFORM' if platform else 'MY_STORE',store_id=store.pk if store else None,date_from=date_from,date_to=date_to,
        time_zone=config()['time_zone'],time_basis='LOCAL_ORDER_INTENT_CREATED_AT',source='CACHED_SALEOR_ORDER_OBSERVATIONS',
        gross_value_basis='ORDER_TOTAL_GROSS_INCLUDING_SHIPPING' if platform else 'OWN_LINE_TOTAL_GROSS_EXCLUDING_SHIPPING',
        generated_at=now,observed_from=min(observed) if observed else None,observed_to=max(observed) if observed else None,
        order_count=order_count,intent_count=len(rows) if platform else None,unresolved_intent_count=unresolved if platform else None,
        rejected_intent_count=rejected if platform else None,demo_handover_count=handovers,sandbox_succeeded_attempt_count=sandbox,
        orders_on_cancellation_hold=holds,coverage_complete=not unresolved and not any(g['missing_line_snapshot_count'] for g in groups),
        warnings=warnings,currency_groups=groups,daily=days,settlement_verified=False)

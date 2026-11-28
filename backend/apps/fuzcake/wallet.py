# SPDX-License-Identifier: AGPL-3.0-only
"""Transactional simulated credit top-ups. No external payment or native writes."""
import json
import re
import uuid
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.core.errors import DomainError, ErrorCode
from .brands import BrandCatalogError, catalog_path, load_catalog
from .models import Persona, Wallet, WalletEntry, WalletTopup

CAPACITY = Decimal('999999999999999999')


def invalid(message, field=None):
    raise DomainError(ErrorCode.VALIDATION_INVALID, field, message)


def topup_enabled():
    return settings.FUZCAKE_ENABLED and settings.EXPERIENCE['FUZCAKE_WALLET_TOPUP_ENABLED']


def wallet_scope(wallet):
    """Opaque UI account boundary, never a capability or a wallet selector."""
    return salted_hmac('fuzzy-pancake.fuzcake-wallet.scope.v1', f'{wallet.pk}:{wallet.user_id}', algorithm='sha256').hexdigest()


def check_scope(wallet, expected):
    if not isinstance(expected, str) or not constant_time_compare(wallet_scope(wallet), expected):
        raise DomainError(ErrorCode.CONFLICT, 'walletScope',
                          'Your account changed. Refresh your wallet before continuing.', {'walletChanged': True})


def owned_wallet(request):
    """Within an atomic block, lock identity then wallet, including recovery reads.

    The same lock order is used by account setup. The session's cached role or
    user-supplied source holder never authorizes another wallet.
    """
    if not settings.FUZCAKE_ENABLED:
        raise DomainError(ErrorCode.NOT_FOUND, message='Fuzcake wallet is unavailable.')
    from apps.commerce.orders import actor
    user=actor(request,lock=True)
    wallet = Wallet.objects.select_for_update().filter(user=user).first()
    if not wallet or not Persona.objects.filter(user=user).exists():
        raise DomainError(ErrorCode.NOT_FOUND, message='No fuzcake wallet is assigned to this account.')
    return user, wallet


def sources(user):
    """Project seven fictional choices onto the signed-in holder, never raw data.

    Shared catalog identifiers are display choices, not payment capabilities.
    No catalog holder name, PAN, provider token or external connection is exposed.
    """
    try:
        brands = {brand['id']: brand for brand in load_catalog()['brands']}
        document = json.loads(catalog_path().with_name('payment-methods.json').read_text(encoding='utf-8'))
        if not isinstance(document, dict) or document.get('schema_version') != 1 or not isinstance(document.get('methods'), list) or not document['methods']:
            raise ValueError()
        result, seen = [], set()
        for record in document['methods']:
            identifier = record['id']
            brand = brands[record['brand_id']]
            kind = record['kind']
            if (not isinstance(identifier, str) or not re.fullmatch(r'[a-z][a-z0-9-]{0,63}', identifier)
                or identifier in seen or kind not in ('bank-card', 'wallet')
                or brand['kind'] != ('bank' if kind == 'bank-card' else 'external-wallet')
                or record.get('fictional') is not True or record.get('external_provider_connection') is not False
                or record.get('requires_external_verification') is not False
                or not isinstance(record['display_ending'], str) or not re.fullmatch(r'[0-9]{4}', record['display_ending'])):
                raise ValueError()
            seen.add(identifier)
            result.append({'id': identifier, 'kind': kind, 'brandId': brand['id'], 'name': brand['name'],
                           'holder': user.display_name, 'ending': record['display_ending'], 'brand': brand, 'simulated': True})
        return result
    except (OSError, UnicodeError, TypeError, KeyError, ValueError, BrandCatalogError):
        raise DomainError(ErrorCode.PROVIDER_UNAVAILABLE, message='Top-up sources are temporarily unavailable. Your balance has not changed.') from None


def topup_view(row):
    return {'reference': str(row.client_reference), 'state': row.state, 'amount': str(row.amount),
            'currency': 'VND', 'source': row.source, 'balanceAfter': str(row.balance_after) if row.balance_after is not None else None,
            'createdAt': row.created_at.isoformat(), 'completedAt': row.completed_at.isoformat() if row.completed_at else None,
            'simulated': True}


def snapshot(wallet, before=None):
    entries = wallet.entries.select_related('topup','order_debit','order_credit','auction_compensation_debit','auction_compensation_credit').order_by('-id')
    if before is not None:
        entries = entries.filter(pk__lt=before)
    batch = list(entries[:51])
    draft = wallet.topups.filter(state='DRAFT').first()
    return {'ownerScope': wallet_scope(wallet), 'holder': wallet.user.display_name, 'balance': str(wallet.balance), 'availableBalance': str(wallet.balance-wallet.held_balance),
            'heldBalance': str(wallet.held_balance), 'currency': 'VND', 'testCredit': True,
            'topupEnabled': topup_enabled(), 'maxTopupAmount': str(settings.EXPERIENCE['FUZCAKE_WALLET_TOPUP_MAX_AMOUNT']),
            'pendingTopup': topup_view(draft) if draft else None,
            'transactions': [{'reference': e.reference, 'amount': str(e.amount), 'currency': 'VND', 'createdAt': e.created_at.isoformat(),
                              'kind': 'TOPUP' if getattr(e, 'topup', None) else 'ORDER_DEBIT' if getattr(e,'order_debit',None) else 'ORDER_CREDIT' if getattr(e,'order_credit',None) else 'AUCTION_COMPENSATION_DEBIT' if getattr(e,'auction_compensation_debit',None) else 'AUCTION_COMPENSATION_CREDIT' if getattr(e,'auction_compensation_credit',None) else 'OPENING_CREDIT',
                              'topup': topup_view(e.topup) if getattr(e, 'topup', None) else None} for e in batch[:50]],
            'nextBefore': batch[49].pk if len(batch) > 50 else None}


def request_reference(value):
    try:
        if not isinstance(value, str):
            raise ValueError()
        return uuid.UUID(value)
    except (ValueError, AttributeError):
        invalid('Please start this top-up again from your wallet.', 'clientReference')


def amount_value(value):
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{0,17}', value):
        invalid('Enter a whole VND amount greater than zero.', 'amount')
    return Decimal(value)


@transaction.atomic
def prepare(request, values):
    """Persist a draft for review. Replays are payload-bound and do not add credit."""
    user, wallet = owned_wallet(request)
    check_scope(wallet, values.get('walletScope'))
    reference = request_reference(values.get('clientReference'))
    amount = amount_value(values.get('amount'))
    source_id = values.get('sourceId')
    if not isinstance(source_id, str) or len(source_id) > 64:
        invalid('Choose a top-up source.', 'sourceId')
    previous = wallet.topups.filter(client_reference=reference).first()
    if previous:
        if previous.amount != amount or previous.source.get('id') != source_id:
            raise DomainError(ErrorCode.CONFLICT, message='This request belongs to a different top-up. Check its result before continuing.')
        return topup_view(previous), snapshot(wallet)
    if not topup_enabled():
        raise DomainError(ErrorCode.FEATURE_DISABLED, message='Top-ups are currently unavailable. You can still view your wallet.')
    if wallet.topups.filter(state='DRAFT').exists():
        raise DomainError(ErrorCode.CONFLICT, message='Review or cancel your unfinished top-up before starting another.')
    if amount > settings.EXPERIENCE['FUZCAKE_WALLET_TOPUP_MAX_AMOUNT']:
        invalid('This amount is above the top-up limit shown in your wallet.', 'amount')
    if wallet.balance + amount > CAPACITY:
        invalid('Your wallet cannot accept this amount. Choose a smaller top-up.', 'amount')
    if wallet.topups.filter(created_at__gte=timezone.now()-timedelta(hours=1)).count() >= settings.EXPERIENCE['FUZCAKE_WALLET_TOPUPS_PER_HOUR']:
        raise DomainError(ErrorCode.RATE_LIMITED, message='You have started several top-ups recently. Please try again later.')
    source = next((s for s in sources(user) if s['id'] == source_id), None)
    if source is None:
        invalid('Choose an available top-up source.', 'sourceId')
    # Only the immutable receipt identity is saved, not artwork or raw catalog data.
    source = {key: source[key] for key in ('id', 'kind', 'brandId', 'name', 'holder', 'ending', 'simulated')}
    row = WalletTopup.objects.create(wallet=wallet, client_reference=reference, amount=amount, source=source)
    return topup_view(row), snapshot(wallet)


@transaction.atomic
def act(request, reference, action=None, expected_scope=None):
    """Read, confirm or cancel the owner's existing draft under the same locks.

    Terminal states never reopen. Confirmation updates credit, immutable entry
    and result together; cancellation wins over a later confirmation if first.
    """
    user, wallet = owned_wallet(request)
    if action is not None:
        check_scope(wallet, expected_scope)
    row = wallet.topups.filter(client_reference=reference).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, message='This top-up could not be found in your wallet.')
    if action is None:
        return topup_view(row), snapshot(wallet)
    if action == 'cancel':
        if row.state == 'COMPLETED':
            raise DomainError(ErrorCode.CONFLICT, message='This top-up has already completed. View its receipt in your wallet.')
        if row.state == 'DRAFT':
            row.state = 'CANCELLED'; row.save(update_fields=['state'])
    elif action == 'confirm':
        if row.state == 'CANCELLED':
            raise DomainError(ErrorCode.CONFLICT, message='This top-up was cancelled. No credit was added for it.')
        if row.state == 'DRAFT':
            if not topup_enabled():
                raise DomainError(ErrorCode.FEATURE_DISABLED, message='Top-ups are currently unavailable. You can cancel this request or check again later.')
            if row.amount > settings.EXPERIENCE['FUZCAKE_WALLET_TOPUP_MAX_AMOUNT']:
                invalid('The top-up limit has changed. Cancel this request and choose a smaller amount.', 'amount')
            if wallet.balance + row.amount > CAPACITY:
                invalid('Your wallet cannot accept this amount. Cancel this request and choose a smaller amount.', 'amount')
            wallet.balance += row.amount
            wallet.save(update_fields=['balance'])
            row.entry = WalletEntry.objects.create(wallet=wallet, reference='topup:'+str(row.client_reference), amount=row.amount)
            row.state = 'COMPLETED'; row.balance_after = wallet.balance; row.completed_at = timezone.now()
            row.save(update_fields=['entry', 'state', 'balance_after', 'completed_at'])
    else:
        invalid('Choose confirm or cancel.', 'action')
    return topup_view(row), snapshot(wallet)

# SPDX-License-Identifier: AGPL-3.0-only
"""Owner-only wallet and prepared simulated top-ups, protected by session and CSRF."""
import json
from django.db import transaction
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from apps.core.errors import DomainError, ErrorCode
from . import wallet as service
from . import wallet_statement as statement


def failure(error):
    statuses = {ErrorCode.AUTH_REQUIRED: 401, ErrorCode.AUTH_FORBIDDEN: 403,
                ErrorCode.NOT_FOUND: 404, ErrorCode.CONFLICT: 409,
                ErrorCode.FEATURE_DISABLED: 403, ErrorCode.RATE_LIMITED: 429,
                ErrorCode.PROVIDER_UNAVAILABLE: 503}
    return JsonResponse({'message': error.message, 'error': error.as_dict()}, status=statuses.get(error.code, 400))


def payload(request, fields):
    try:
        if len(request.body) > 4096:
            raise ValueError()
        value = json.loads(request.body)
        if not isinstance(value, dict) or set(value) != fields:
            raise ValueError()
        return value
    except (ValueError, UnicodeError):
        raise DomainError(ErrorCode.VALIDATION_INVALID, message='Check the information you entered and try again.') from None


@never_cache
@require_GET
def wallet(request):
    """Read a consistent owner balance, one unfinished request and 50 ledger rows."""
    try:
        with transaction.atomic():
            user, row = service.owned_wallet(request)
            before = request.GET.get('before')
            if before is not None:
                try:
                    before = int(before)
                    if not 0 < before < 2**63:
                        raise ValueError()
                except ValueError:
                    raise DomainError(ErrorCode.VALIDATION_INVALID, message='Choose a valid transaction page.') from None
            return JsonResponse(service.snapshot(row, before))
    except DomainError as error:
        return failure(error)


@never_cache
@require_GET
def wallet_sources(request):
    try:
        with transaction.atomic():
            user, row = service.owned_wallet(request)
            if not service.topup_enabled():
                raise DomainError(ErrorCode.FEATURE_DISABLED, message='Top-ups are currently unavailable.')
            return JsonResponse({'ownerScope': service.wallet_scope(row), 'items': service.sources(user)})
    except DomainError as error:
        return failure(error)


@never_cache
@require_http_methods(['GET', 'POST'])
def wallet_topups(request, reference=None):
    try:
        if reference is None:
            if request.method != 'POST':
                raise DomainError(ErrorCode.VALIDATION_INVALID, message='Start a top-up from your wallet.')
            topup, row = service.prepare(request, payload(request, {'clientReference', 'amount', 'sourceId', 'walletScope'}))
        else:
            values = payload(request, {'action', 'walletScope'}) if request.method == 'POST' else {}
            if request.method == 'POST' and values['action'] not in ('confirm', 'cancel'):
                raise DomainError(ErrorCode.VALIDATION_INVALID, 'action', 'Choose confirm or cancel.')
            topup, row = service.act(request, reference, values.get('action'), values.get('walletScope'))
        return JsonResponse({'topup': topup, 'wallet': row})
    except DomainError as error:
        return failure(error)


@never_cache
@require_GET
def wallet_statement(request, section, identifier=None, kind=None):
    """Read the current wallet only; filters and signed cursors never select owners."""
    try:
        with transaction.atomic():
            user, row = service.owned_wallet(request)
            allowed = {'first', 'cursor', 'kind'} if section == 'transactions' else {'first', 'cursor', 'kind', 'side', 'status'}
            if identifier is not None:
                allowed = set() if section == 'transactions' else {'first', 'cursor', 'side'}
            if section == 'reconciliation':
                allowed = set()
            if set(request.GET)-allowed or any(len(request.GET.getlist(key)) != 1 for key in request.GET):
                statement.invalid('filters')
            values = request.GET.dict()
            if 'first' in values:
                value = values['first']
                if not value.isascii() or not value.isdecimal() or len(value) > 3:
                    statement.invalid('first')
                values['first'] = int(value)
            if 'cursor' in values and not 1 <= len(values['cursor']) <= 2048:
                statement.invalid('cursor')
            if section == 'reconciliation':
                result = statement.reconciliation(row)
            elif section == 'transactions':
                result = statement.transaction_detail(row, identifier) if identifier is not None else statement.transactions(row, **values)
            elif identifier is not None:
                result = statement.obligation_detail(row, kind, identifier, **values)
            else:
                result = statement.obligations(row, **values)
            return JsonResponse({'ownerScope': service.wallet_scope(row), **result})
    except DomainError as error:
        return failure(error)

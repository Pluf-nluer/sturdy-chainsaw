# SPDX-License-Identifier: AGPL-3.0-only
"""Same-currency comparisons from published, effective, operator-entered information."""
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from apps.accounts.services import require_user
from apps.accounts.models import User
from apps.accounts.administration import identifier
from apps.core.errors import DomainError, ErrorCode
from .models import ServicePackage, PackageRevision

from .contract import CURRENCY_SCALES
TEXT_LIMITS = {'organization': 80, 'name': 120}
FIELDS = ('organization', 'name', 'description', 'currency', 'fee_per_card', 'handling_fee',
          'minimum_cards', 'maximum_declared_value', 'business_days_min', 'business_days_max',
          'timeline_note', 'delay_notice', 'included_fees', 'excluded_fees', 'source_note', 'valid_from', 'valid_until', 'published')


def gate():
    if not settings.POLICY['grading_guide']['enabled']:
        raise DomainError(ErrorCode.FEATURE_DISABLED)


def administrator(request, lock=False):
    """Role, active state and permission are re-read, never trusted from a client role."""
    user = require_user(request)
    rows = User.objects.select_for_update() if lock else User.objects
    user = rows.get(pk=user.pk)
    if not user.is_active or user.role != 'ADMIN' or not user.has_perm('grading.manage_service_packages'):
        raise DomainError(ErrorCode.AUTH_FORBIDDEN)
    gate()
    return user


def field_name(key):
    parts = key.split('_')
    return parts[0] + ''.join(p.title() for p in parts[1:])


def invalid(key):
    raise DomainError(ErrorCode.VALIDATION_INVALID, field_name(key))


def code(value):
    if not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,63}', value):
        invalid('code')
    return value


def currency(value):
    if value not in settings.POLICY['grading_guide']['currencies'].split(','):
        invalid('currency')
    return value


def amount(value, key, unit, optional=False):
    """Reject floating-point inputs, exponents and fractional minor units without rounding."""
    if value is None and optional:
        return None
    if not isinstance(value, (str, Decimal)) or not re.fullmatch(r'[0-9]{1,12}(\.[0-9]{1,2})?', str(value)):
        invalid(key)
    try:
        number = Decimal(value)
        quantum = Decimal(10) ** -CURRENCY_SCALES[unit]
        if not number.is_finite() or number < 0 or number != number.quantize(quantum):
            invalid(key)
    except InvalidOperation:
        invalid(key)
    return number


def normalized(value, key, empty=False):
    maximum = TEXT_LIMITS.get(key, settings.POLICY['grading_guide']['text_max_length'])
    if not isinstance(value, str) or len(value) > maximum:
        invalid(key)
    value = unicodedata.normalize('NFC', value.replace('\r\n', '\n').replace('\r', '\n')).strip()
    if (not value and not empty) or len(value) > maximum or any(unicodedata.category(c) in ('Cc','Cs') and c not in '\n\t' for c in value):
        invalid(key)
    if key in TEXT_LIMITS and any(c in value for c in '\n\t'):
        invalid(key)
    return value


def integer(value, key, maximum):
    if type(value) is not int or not 1 <= value <= maximum:
        invalid(key)
    return value


def validate(values):
    """Full replacement input: optional values are explicit defaults, never a partial patch."""
    v = dict(values)
    if set(v) != set(FIELDS):
        raise DomainError(ErrorCode.PARAMETER_UNKNOWN)
    currency(v['currency'])
    for key in ('organization','name','description','timeline_note','delay_notice','included_fees','excluded_fees','source_note'):
        v[key] = normalized(v[key], key, empty=key in ('description','delay_notice'))
    for key in ('fee_per_card','handling_fee','maximum_declared_value'):
        v[key] = amount(v[key], key, v['currency'], optional=key=='maximum_declared_value')
    integer(v['minimum_cards'], 'minimum_cards', settings.POLICY['grading_guide']['max_cards'])
    integer(v['business_days_min'], 'business_days_min', 730)
    integer(v['business_days_max'], 'business_days_max', 730)
    if v['business_days_max'] < v['business_days_min']:
        invalid('business_days_max')
    from datetime import datetime
    for key in ('valid_from','valid_until'):
        if not isinstance(v[key], datetime) or timezone.is_naive(v[key]):
            invalid(key)
    if not timedelta(0) < v['valid_until'] - v['valid_from'] <= timedelta(days=settings.POLICY['grading_guide']['max_validity_days']):
        invalid('valid_until')
    if type(v['published']) is not bool:
        invalid('published')
    return v


def project(row):
    """Bounded service facts; no administrative actor, auth data or hidden relations."""
    return {**{key: getattr(row, key) for key in FIELDS}, 'code': row.code, 'revision': row.revision,
            'created_at': row.created_at, 'updated_at': row.updated_at}


def effective(now=None):
    now = now or timezone.now()
    units = settings.POLICY['grading_guide']['currencies'].split(',')
    return ServicePackage.objects.filter(published=True, valid_from__lte=now, valid_until__gt=now, currency__in=units)


def page(rows, first=None, before_id=None, projection=project):
    size = settings.POLICY['grading_guide']['page_size'] if first is None else first
    integer(size, 'first', settings.POLICY['grading_guide']['page_size'])
    if before_id is not None:
        rows = rows.filter(pk__lt=identifier(before_id, 'beforeId'))
    batch = list(rows.order_by('-pk')[:size+1])
    return dict(items=[projection(row) for row in batch[:size]], has_next_page=len(batch)>size,
                end_id=str(batch[min(size,len(batch))-1].pk) if batch else None)


def packages(organization=None, unit=None, **values):
    gate()
    rows = effective()
    if organization is not None:
        rows = rows.filter(organization__iexact=normalized(organization, 'organization'))
    if unit is not None:
        rows = rows.filter(currency=currency(unit))
    return page(rows, **values)


def detail(package_code):
    gate()
    row = effective().filter(code=code(package_code)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'code')
    return project(row)


def admin_packages(request, **values):
    administrator(request)
    return page(ServicePackage.objects.all(), **values)


def history(request, package_code, **values):
    administrator(request)
    row = ServicePackage.objects.filter(code=code(package_code)).first()
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, 'code')
    return page(row.history.all(), projection=lambda event: dict(id=event.pk, revision=event.revision,
                actor_id=event.actor_id, snapshot=event.snapshot, created_at=event.created_at), **values)


@transaction.atomic
def save(request, package_code, expected_revision, values):
    """Create at revision zero or replace exact current revision; persist audit atomically.

    Lost response is reconciled by reading admin packages. Duplicate code races
    become CONFLICT through a database unique constraint; no silent overwrite.
    """
    user = administrator(request, lock=True)
    package_code = code(package_code)
    if type(expected_revision) is not int or expected_revision < 0:
        invalid('expected_revision')
    v = validate(values)
    row = ServicePackage.objects.select_for_update().filter(code=package_code).first()
    if row is None:
        if expected_revision != 0:
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        try:
            with transaction.atomic():
                row = ServicePackage.objects.create(code=package_code, **v)
        except IntegrityError:
            raise DomainError(ErrorCode.CONFLICT, 'code') from None
    else:
        if row.revision != expected_revision:
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        if all(getattr(row,key) == value for key,value in v.items()):
            return project(row), False
        for key,value in v.items():
            setattr(row,key,value)
        row.revision += 1
        row.save(update_fields=[*FIELDS,'revision','updated_at'])
    snapshot = {key: (str(value) if isinstance(value, Decimal) else value.isoformat() if hasattr(value,'isoformat') else value)
                for key,value in project(row).items()}
    PackageRevision.objects.create(package=row, actor=user, revision=row.revision, snapshot=snapshot)
    return project(row), True


def compare(package_codes, cards, declared_value_per_card=None):
    """Compare the same quantity/currency; never convert FX, book grading or infer live progress."""
    gate()
    config = settings.POLICY['grading_guide']
    if not isinstance(package_codes, (list,tuple)) or not 2 <= len(package_codes) <= config['max_compare']:
        invalid('codes')
    codes = [code(c) for c in package_codes]
    if len(set(codes)) != len(codes):
        invalid('codes')
    integer(cards, 'cards', config['max_cards'])
    # One SQL snapshot and one captured timestamp prevent mixing package revisions.
    now = timezone.now()
    found = {row.code: row for row in effective(now).filter(code__in=codes)}
    if len(found) != len(codes):
        raise DomainError(ErrorCode.NOT_FOUND, 'codes')
    rows = [found[c] for c in codes]
    if len({row.currency for row in rows}) != 1:
        raise DomainError(ErrorCode.GRADING_CURRENCY_MISMATCH, 'codes')
    unit = rows[0].currency
    declared = amount(declared_value_per_card, 'declared_value_per_card', unit, optional=True)
    results = []
    for row in rows:
        issues = []
        if cards < row.minimum_cards:
            issues.append('MINIMUM_CARDS')
        if row.maximum_declared_value is not None:
            if declared is None:
                issues.append('DECLARED_VALUE_REQUIRED')
            elif declared > row.maximum_declared_value:
                issues.append('DECLARED_VALUE_EXCEEDED')
        results.append(dict(package=project(row), eligible=not issues, eligibility_issues=issues,
            listed_fee_total=None if issues else dict(amount=row.fee_per_card*cards+row.handling_fee, currency=unit)))
    return dict(cards=cards, currency=unit, compared_at=now, items=results)

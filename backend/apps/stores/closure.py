# SPDX-License-Identifier: AGPL-3.0-only
"""Permanent closure with durable intent and resumable native product removal."""
from django.db import transaction
from django.db.models import F
from django.utils import timezone
from apps.accounts.models import User
from apps.accounts.services import require_user
from apps.catalog.product_assets import identifier, fingerprint
from apps.core.errors import DomainError, ErrorCode
from .models import Store, StoreClosure


def project(row):
    return dict(storeId=row.store_id, state='CLOSED' if row.completed_at else 'CLOSING',
                createdAt=row.created_at, completedAt=row.completed_at, failureCode=row.failure_code or None)


def request_closure(request, store_id, expected_revision, client_reference, reason, confirmed):
    user = require_user(request)
    if confirmed is not True or type(reason) is not str or not 10 <= len(reason.strip()) <= 1000:
        raise DomainError(ErrorCode.VALIDATION_REQUIRED, 'confirmed')
    if type(expected_revision) is not int or expected_revision < 0:
        raise DomainError(ErrorCode.VALIDATION_INVALID, 'expectedRevision')
    reference = identifier(client_reference)
    with transaction.atomic(durable=True):
        user = User.objects.select_for_update(no_key=True).get(pk=user.pk)
        store = Store.objects.select_for_update().filter(pk=store_id).first()
        if store is None:
            raise DomainError(ErrorCode.NOT_FOUND)
        if not user.is_active:
            raise DomainError(ErrorCode.AUTH_REQUIRED)
        if user.pk != store.owner_id and not (
            user.role == 'ADMIN' and user.has_perm('stores.close_store')
        ):
            raise DomainError(ErrorCode.NOT_FOUND)
        digest = fingerprint([store.pk, expected_revision, reason.strip(), confirmed])
        prior = StoreClosure.objects.filter(actor=user, client_reference=reference).first()
        if prior:
            if prior.digest != digest:
                raise DomainError(ErrorCode.CONFLICT, 'clientReference')
            return project(prior)
        if store.status_revision != expected_revision or StoreClosure.objects.filter(store=store).exists():
            raise DomainError(ErrorCode.CONFLICT, 'expectedRevision')
        row = StoreClosure.objects.create(store=store, actor=user, reason=reason.strip(),
                                          client_reference=reference, digest=digest)
        store.is_active = False
        store.status_revision += 1
        store.save(update_fields=['is_active', 'status_revision', 'updated_at'])
    return project(row)


def process():
    """Do at most 50 product deletions per run; uncertain native failures stay pending."""
    from apps.catalog.management import delete_upstream, ensure_auction_product_removable
    from apps.catalog.models import ManagedProduct
    from apps.catalog.product_assets import detach
    result = {'products': 0, 'closed': 0, 'failed': 0}
    budget = 50
    for closure_id in StoreClosure.objects.filter(completed_at__isnull=True).order_by(F('last_attempt_at').asc(nulls_first=True), 'pk').values_list('pk', flat=True)[:50]:
        processed = 0
        try:
            with transaction.atomic():
                preview = StoreClosure.objects.get(pk=closure_id)
                Store.objects.select_for_update().get(pk=preview.store_id)
                row = StoreClosure.objects.select_for_update().get(pk=closure_id)
                row.last_attempt_at = timezone.now()
                row.failure_code = ''
                row.save(update_fields=['last_attempt_at', 'failure_code'])
                products = ManagedProduct.objects.select_for_update().filter(store_id=row.store_id).exclude(sync_status='DELETED')
                for product in products.order_by('pk')[:budget]:
                    ensure_auction_product_removable(product)
                    if product.sync_status == 'IMPORTING':
                        raise DomainError(ErrorCode.CONFLICT)
                    if product.saleor_id:
                        delete_upstream(product.saleor_id)
                    else:
                        # A draft can have an interrupted create with a native ID
                        # still unknown locally. Resolve its stable reference first.
                        from apps.catalog.management import admin_query, PRODUCT_LOOKUP
                        native = admin_query(PRODUCT_LOOKUP, {'ref': 'cxtra-listing-' + str(product.pk)}).get('product')
                        if native:
                            delete_upstream(native['id'])
                    product.sync_status = 'DELETED'
                    product.desired_published = False
                    product.revision += 1
                    product.save(update_fields=['sync_status', 'desired_published', 'revision', 'updated_at'])
                    detach(product)
                    processed += 1
                    budget -= 1
                if not products.exists():
                    # Logo is a private blob bound to this shop alone.
                    from .models import StoreLogo
                    StoreLogo.objects.filter(store_id=row.store_id).delete()
                    row.completed_at = timezone.now()
                    row.save(update_fields=['completed_at'])
                    result['closed'] += 1
            result['products'] += processed
        except DomainError as error:
            StoreClosure.objects.filter(pk=closure_id).update(last_attempt_at=timezone.now(), failure_code=error.code.value)
            result['failed'] += 1
        if budget <= 0:
            break
    return result

# SPDX-License-Identifier: AGPL-3.0-only
"""Operator-only catalog import with durable write checkpoints and read reconciliation."""
import hashlib
import json
import uuid
from decimal import Decimal
from html import escape
from django.conf import settings
from django.core.management.base import CommandError
from django.db import transaction
from django.db.models import Q
from apps.catalog.demo import SaleorSeeder
from apps.catalog.models import ManagedProduct
from apps.core.builtin_dataset import dataset_lock
from .models import CatalogImport, Persona
from .source_images import cached_image

NAMESPACE = uuid.UUID('230c8288-9c17-4937-aebe-aa071509989e')
STEPS = ('PRODUCT', 'VARIANT', 'MEDIA', 'CHANNEL', 'PRICE', 'PUBLISH')
NATIVE_FIELDS = '''id slug externalReference metadata{key value}
    variants{id sku externalReference trackInventory stocks{warehouse{id} quantity} channelListings{channel{id} price{amount currency}}}
    media{id alt} channelListings{channel{id} isPublished visibleInListings isAvailableForPurchase}'''
LOOKUP = 'query($ref:String!){product(externalReference:$ref){'+NATIVE_FIELDS+'}}'


def identity(record):
    return uuid.uuid5(NAMESPACE, str(record['source_id']))


def digest(record):
    return hashlib.sha256(json.dumps(record['source_record'], sort_keys=True, ensure_ascii=True).encode()).hexdigest()


def owner_for(record):
    return 161 + (record['source_id'] - 1) % 40


def opening_inventory(source_id, warehouse):
    """Freeze fictional opening stock only for new imports with a prepared warehouse."""
    if not warehouse:
        return {}
    sample = int.from_bytes(hashlib.sha256(('fuzcake-stock:' + str(source_id)).encode()).digest()[:4], 'big')
    bucket = sample % 12
    return {'warehouse': warehouse, 'quantity': 0 if bucket == 0 else 4 if bucket < 4 else 24 + sample % 39}


def inventory_matches(variant, plan):
    if not plan:
        return True
    return bool(variant and variant.get('trackInventory') is True and any(
        stock.get('warehouse', {}).get('id') == plan['warehouse'] and
        type(stock.get('quantity')) is int and stock['quantity'] == plan['quantity']
        for stock in variant.get('stocks', [])))


class FuzcakeImporter(SaleorSeeder):
    """Fixed native operations; local ownership never comes from native metadata."""

    def prepare(self, records):
        channels = self.channels()
        channel = next((row for row in channels if row['slug'] == settings.SALEOR_CHANNEL), None)
        if channel is None:
            channel = self.mutate('channelCreate', 'ChannelCreateInput', {
                'name': settings.SALEOR_CHANNEL, 'slug': settings.SALEOR_CHANNEL,
                'currencyCode': 'VND', 'defaultCountry': 'VN', 'isActive': True,
                'orderSettings': {'automaticallyConfirmAllNewOrders': False,
                                  'automaticallyFulfillNonShippableGiftCard': False,
                                  'markAsPaidStrategy': 'TRANSACTION_FLOW'}}, 'channel{id slug currencyCode isActive}')['channel']
        if channel['currencyCode'] != 'VND' or not channel['isActive']:
            raise CommandError('Fuzcake prices require an active VND channel. Existing currency or activation was not changed.')
        types = self.request('{productTypes(first:100,filter:{search:"fuzcake-products"}){edges{node{id slug}}}}', {})['productTypes']['edges']
        product_type = next((edge['node'] for edge in types if edge['node']['slug'] == 'fuzcake-products'), None)
        if product_type is None:
            product_type = self.mutate('productTypeCreate', 'ProductTypeInput', {
                'name': 'Fuzcake products', 'slug': 'fuzcake-products', 'isShippingRequired': True,
                'hasVariants': True}, 'productType{id}')['productType']
        categories = {}
        for name in dict.fromkeys(record['category'] for record in records if record['category']):
            slug = 'fuzcake-category-' + hashlib.sha256(name.encode()).hexdigest()[:16]
            node = self.request('query($slug:String!){category(slug:$slug){id}}', {'slug': slug})['category']
            if node is None:
                node = self.mutate('categoryCreate', 'CategoryInput', {'name': name, 'slug': slug}, 'category{id}')['category']
            categories[name] = node['id']
        return channel['id'], product_type['id'], categories

    def native(self, entry):
        node = self.request(LOOKUP, {'ref': 'cxtra-listing-' + str(entry.product_id)}).get('product')
        if node is not None:
            expected = {'key': 'fuzcake.source-id', 'value': str(entry.source_id)}
            if expected not in node.get('metadata', []) or node.get('externalReference') != 'cxtra-listing-' + str(entry.product_id):
                raise CommandError('The native listing does not match this fuzcake binding. No product was adopted or changed.')
        return node

    def reconcile(self, entry):
        """Clear an uncertain step only when a fresh native read proves its result."""
        step = entry.pending_step
        if not step:
            return
        node = self.native(entry)
        values = entry.pending_values
        found = False
        variant = None if node is None else next((v for v in node['variants'] if v.get('externalReference') == values.get('variantRef')), None)
        if step == 'PRODUCT':
            found = bool(node and node['slug'] == values['slug'])
        elif node and step == 'VARIANT':
            found = bool(variant and variant.get('sku') == values['sku'] and inventory_matches(variant, values.get('inventory', {})))
        elif node and step == 'MEDIA':
            found = any(media['alt'] == values['alt'] for media in node['media'])
        elif node and step in ('CHANNEL', 'PRICE', 'PUBLISH'):
            listing = next((item for item in node['channelListings'] if item['channel']['id'] == values['channel']), None)
            variant = next((v for v in node['variants'] if v['id'] == entry.product.variant_id), None)
            offer = next((item for item in (variant or {}).get('channelListings', []) if item['channel']['id'] == values['channel']), None)
            if step == 'CHANNEL':
                found = bool(listing and offer)
            elif step == 'PRICE':
                found = bool(offer and offer.get('price') and offer['price']['currency'] == 'VND'
                             and Decimal(str(offer['price']['amount'])) == Decimal(values['price']))
            else:
                found = bool(listing and listing['isPublished'] and listing['visibleInListings'] and listing['isAvailableForPurchase'])
        if not found:
            raise CommandError(f'Fuzcake source {entry.source_id}: the previous {step.lower()} update is not confirmed. Review its result in Saleor and repair the reserved listing before rerunning. No mutation was repeated.')
        if step == 'PRODUCT':
            ManagedProduct.objects.filter(pk=entry.product_id).update(saleor_id=node['id'])
        if step == 'VARIANT':
            ManagedProduct.objects.filter(pk=entry.product_id).update(variant_id=variant['id'])
        self.finish(entry, step)
        entry.product.refresh_from_db()
        self.report(f'Read reconciliation confirmed source {entry.source_id}: {step.lower()}.')

    def finish(self, entry, step):
        if step not in entry.completed:
            entry.completed = [*entry.completed, step]
        entry.pending_step = ''
        entry.pending_values = {}
        entry.save(update_fields=['completed', 'pending_step', 'pending_values', 'updated_at'])

    def perform(self, entry, step, values, operation):
        """Persist the pending step before sending a mutation; never retry it here."""
        if step in entry.completed:
            return None
        current = ManagedProduct.objects.select_related('store__owner').get(pk=entry.product_id)
        if current.revision != 1 or current.sync_status != 'IMPORTING' or not current.store.is_active or current.store.is_suspended or not current.store.owner.is_active:
            raise CommandError('The listing or destination store changed. No further native update was sent.')
        entry.pending_step = step
        entry.pending_values = values
        entry.save(update_fields=['pending_step', 'pending_values', 'updated_at'])
        result = operation()
        if step in ('PRODUCT', 'VARIANT'):
            key = 'product' if step == 'PRODUCT' else 'productVariant'
            node = result.get(key) if isinstance(result,dict) else None
            if not isinstance(node,dict) or not isinstance(node.get('id'),str) or not node['id']:
                raise CommandError('The native create result could not be confirmed. Its pending checkpoint was retained.')
            expected_ref = values['reference'] if step == 'PRODUCT' else values['variantRef']
            if node.get('externalReference') != expected_ref or (step == 'VARIANT' and node.get('sku') != values['sku']):
                raise CommandError('The native create reference did not match this listing. Its pending checkpoint was retained.')
            if step == 'VARIANT' and not inventory_matches(node, values.get('inventory', {})):
                raise CommandError('The native opening stock was not confirmed. Its pending checkpoint was retained.')
            if step == 'PRODUCT' and {'key':'fuzcake.source-id','value':str(entry.source_id)} not in node.get('metadata',[]):
                raise CommandError('The native source marker was not confirmed. Its pending checkpoint was retained.')
        # Bind IDs before clearing the journal, so a process crash is recoverable.
        if step == 'PRODUCT':
            ManagedProduct.objects.filter(pk=entry.product_id).update(saleor_id=result['product']['id'])
        elif step == 'VARIANT':
            ManagedProduct.objects.filter(pk=entry.product_id).update(variant_id=result['productVariant']['id'])
        self.finish(entry, step)
        entry.product.refresh_from_db()
        return result

    def import_one(self, entry, record, channel, product_type, categories):
        if entry.completed != list(STEPS[:len(entry.completed)]) or (entry.pending_step and (len(entry.completed)>=len(STEPS) or entry.pending_step!=STEPS[len(entry.completed)])):
            raise CommandError('The import checkpoints are inconsistent. Review them before continuing.')
        self.reconcile(entry)
        product = entry.product
        if product.revision != 1 or product.sync_status != 'IMPORTING':
            raise CommandError('An unfinished fuzcake product was edited. Review its local and native state; no edit was overwritten.')
        if not product.store.is_active or product.store.is_suspended or not product.store.owner.is_active:
            raise CommandError('The destination store is not available. No store or account was reactivated.')
        image = cached_image(record['image_url']) if 'MEDIA' not in entry.completed else None
        ref = 'cxtra-listing-' + str(product.pk)
        variant_ref = 'cxtra-listing-variant-' + str(product.pk)
        if 'PRODUCT' not in entry.completed:
            collision = self.request('query($slug:String!){product(slug:$slug){id externalReference}}', {'slug': product.slug}).get('product')
            if collision:
                raise CommandError('The fuzcake product slug already exists upstream without a confirmed local checkpoint. No native product was adopted.')
        metadata = [{'key': 'fuzcake.source-id', 'value': str(record['source_id'])},
                    {'key': 'fuzcake.image-source', 'value': record['image_url']},
                    {'key': 'fuzcake.artist', 'value': record['attribution']},
                    {'key': 'fuzcake.attributes', 'value': json.dumps(record['attributes'], ensure_ascii=True)},
                    {'key': 'cxtra.store_id', 'value': str(product.store_id)},
                    {'key': 'cxtra.kind', 'value': product.kind},
                    {'key': 'cxtra.condition', 'value': product.condition},
                    {'key': 'cxtra.language', 'value': product.language},
                    {'key': 'cxtra.tags', 'value': json.dumps(product.tags)}]
        self.perform(entry, 'PRODUCT', {'slug': product.slug, 'reference':ref}, lambda: self.mutate('productCreate', 'ProductCreateInput', {
            'name': product.name, 'slug': product.slug, 'productType': product_type,
            'category': product.category_id or None, 'externalReference': ref, 'metadata': metadata,
            'description': json.dumps({'blocks': [{'type': 'paragraph', 'data': {'text': escape(product.description)}}]})},
            'product{id externalReference metadata{key value}}'))
        self.perform(entry, 'VARIANT', {'variantRef': variant_ref, 'sku': product.sku, 'inventory': entry.inventory_plan}, lambda: self.mutate('productVariantCreate', 'ProductVariantCreateInput', {
            'product': product.saleor_id, 'sku': product.sku, 'name': product.name,
            'externalReference': variant_ref, 'attributes': [], 'trackInventory': bool(entry.inventory_plan),
            'stocks': [entry.inventory_plan] if entry.inventory_plan else []},
            'productVariant{id sku externalReference trackInventory stocks{warehouse{id} quantity}}'))
        alt = record['sku'] + ' | source ' + hashlib.sha256(record['image_url'].encode()).hexdigest()[:16]
        self.perform(entry, 'MEDIA', {'alt': alt}, lambda: self.mutate('productMediaCreate', 'ProductMediaCreateInput',
            {'product': product.saleor_id, 'image': None, 'alt': alt}, 'media{id}', image=image))
        self.perform(entry, 'CHANNEL', {'channel': channel}, lambda: self.mutate('productChannelListingUpdate', 'ProductChannelListingUpdateInput',
            {'updateChannels': [{'channelId': channel, 'addVariants': [product.variant_id]}]}, 'product{id}', identity=product.saleor_id))
        self.perform(entry, 'PRICE', {'channel': channel, 'price': str(product.price)}, lambda: self.mutate('productVariantChannelListingUpdate', '[ProductVariantChannelListingAddInput!]',
            [{'channelId': channel, 'price': str(product.price)}], 'variant{id}', identity=product.variant_id))
        self.perform(entry, 'PUBLISH', {'channel': channel}, lambda: self.mutate('productChannelListingUpdate', 'ProductChannelListingUpdateInput',
            {'updateChannels': [{'channelId': channel, 'isPublished': True, 'visibleInListings': True, 'isAvailableForPurchase': True}]}, 'product{id}', identity=product.saleor_id))
        with transaction.atomic():
            row = ManagedProduct.objects.select_for_update().get(pk=product.pk)
            if row.revision != 1 or row.sync_status != 'IMPORTING':
                raise CommandError('The fuzcake product changed during import; native effects need review.')
            row.sync_status = 'READY'
            row.desired_published = True
            row.save(update_fields=['sync_status', 'desired_published', 'updated_at'])
            entry.ready = True
            entry.save(update_fields=['ready', 'updated_at'])


def preflight(records):
    """Check the complete local namespace before creating native resources."""
    owners = {p.index: p.user for p in Persona.objects.select_related('user', 'user__store').filter(index__gte=161)}
    if set(owners) != set(range(161, 201)):
        raise CommandError('Prepare all 40 fuzcake seller/admin stores before importing products.')
    for user in owners.values():
        if not user.is_active or user.role not in ('SELLER', 'ADMIN') or not hasattr(user, 'store') or not user.store.is_active or user.store.is_suspended:
            raise CommandError('A fuzcake seller or store is unavailable; no role or status was changed.')
    from apps.catalog.management import validate_values
    from apps.core.errors import DomainError
    for record in records:
        try:
            validate_values({'name':record['name'],'description':record['description'],'sku':record['sku'],
                             'slug':record['slug'],'price':str(record['price']),'product_type_id':'pending-type'},creating=True)
        except DomainError:
            raise CommandError('A source listing does not meet the configured product requirements. Review the product limits before importing.') from None
        entry = CatalogImport.objects.filter(source_id=record['source_id']).first()
        if entry:
            if not entry.ready and entry.source_digest != digest(record):
                raise CommandError('An unfinished source record changed. Restore its original JSON before resuming.')
            continue
        if ManagedProduct.objects.filter(Q(pk=identity(record)) | Q(sku=record['sku']) | Q(slug=record['slug'])).exists():
            raise CommandError('A source product identity conflicts with an existing listing. No ownership was changed.')
    return owners


def import_catalog(records, report):
    if not settings.FUZCAKE_ENABLED:
        raise CommandError('Fuzcake catalog import is disabled in this deployment.')
    if not records:
        return 0
    with dataset_lock():
        owners = preflight(records)
        importer = FuzcakeImporter(report)
        importer.check()
        channel, product_type, categories = importer.prepare(records)
        # Prepare the native zero-checkout-charge shipping pathway used by seller options.
        warehouse = None
        if settings.POLICY['seller_delivery']['enabled']:
            from apps.catalog.builtin_shipping import ShippingSeeder
            warehouse = ShippingSeeder(report).ensure(channel)
        for position, record in enumerate(records, 1):
            entry = CatalogImport.objects.select_related('product__store__owner').filter(source_id=record['source_id']).first()
            if entry is None:
                owner = owners[owner_for(record)]
                with transaction.atomic():
                    product = ManagedProduct.objects.create(id=identity(record), store=owner.store,
                        name=record['name'], slug=record['slug'], sku=record['sku'], price=record['price'],
                        description=record['description'], expected_currency='VND', product_type_id=product_type,
                        category_id=categories.get(record['category'], ''), sync_status='IMPORTING',
                        created_by=owner, updated_by=owner)
                    entry = CatalogImport.objects.create(source_id=record['source_id'], product=product,
                        source_digest=digest(record), attributes=record['attributes'],
                        inventory_plan=opening_inventory(record['source_id'], warehouse))
            if not entry.ready:
                importer.import_one(entry, record, channel, product_type, categories)
            report(f'Fuzcake listings prepared or preserved: {position}/{len(records)}.')
    return len(records)

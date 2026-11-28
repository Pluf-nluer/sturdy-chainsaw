# SPDX-License-Identifier: AGPL-3.0-only
"""Deterministic sample catalog and bounded, resumable Saleor importer.

Only operator management commands call the privileged transport. Public catalog
requests never use its token. Image sources are a reviewed fixed allowlist.
"""
import hashlib
import json
import socket
import uuid
from decimal import Decimal
from urllib.error import URLError, HTTPError
from urllib.parse import quote
from urllib.request import Request, build_opener
from http.client import IncompleteRead
from graphql import parse
from .admin_client import NoRedirect

urlopen = build_opener(NoRedirect()).open
from apps.catalog.demo_images import fetch_image
from django.conf import settings
from django.core.management.base import CommandError

SEED_KEY = 'cxtra.demo.version'
SEED_VERSION = '1'
REQUIRED_APP_PERMISSIONS = frozenset({
    'MANAGE_PRODUCTS', 'MANAGE_CHANNELS', 'MANAGE_PRODUCT_TYPES_AND_ATTRIBUTES',
})
ASSETS = (
    ('A_pile_of_playing_cards.jpg', 'Siddharth Patil', 'Playing card collection'),
    ('The_Cloisters_Playing_Cards_MET_DP354609.jpg', 'The Metropolitan Museum of Art', 'Cloisters card study'),
    ('The_Cloisters_Playing_Cards_MET_DP354611.jpg', 'The Metropolitan Museum of Art', 'Cloisters deck study'),
    ('The_Cloisters_Playing_Cards_MET_DP354608.jpg', 'The Metropolitan Museum of Art', 'Cloisters historical card'),
    ('10_of_Collars,_from_The_Cloisters_Playing_Cards_MET_DP354532.jpg', 'The Metropolitan Museum of Art', 'Ten of Collars study'),
)


def build_dataset():
    """Return configured sample records, with stable identities and CC0 provenance.

    Returns:
        list[dict]: Required slug/name/SKU/price/category/image fields. Prices use
        the configured channel currency. Images are illustrative, reused across
        editions; these are fictional demo listings, not authentic TCG offers.
    """
    config = settings.POLICY['demo']
    records = []
    for index in range(1, config['count'] + 1):
        filename, author, subject = ASSETS[(index - 1) % len(ASSETS)]
        digest = hashlib.md5(filename.encode(), usedforsecurity=False).hexdigest()
        records.append({
            'slug': f'cxtra-demo-{index:04d}', 'sku': f'CXTRA-DEMO-{index:04d}',
            'name': f'Demo {subject} - Edition {index:04d}',
            'category_slug': f'cxtra-demo-series-{(index - 1) % len(ASSETS) + 1}',
            'price': str(Decimal(config['price_base']) + Decimal(config['price_step']) * (index - 1)),
            'currency': config['currency'], 'edition': index,
            'image_url': f'https://upload.wikimedia.org/wikipedia/commons/{digest[0]}/{digest[:2]}/{quote(filename)}',
            'image_source': f'https://commons.wikimedia.org/wiki/File:{quote(filename)}',
            'image_author': author, 'image_license': 'CC0-1.0',
            'image_license_url': 'https://creativecommons.org/publicdomain/zero/1.0/',
        })
    return records


class SaleorSeeder:
    """Import only namespaced samples; reruns repair interrupted product steps.

    Requires an operator-authorized target Saleor and all REQUIRED_APP_PERMISSIONS.
    Existing non-sample product slug collisions fail closed.
    A run is sequential; run only one importer at a time. Remote mutations cannot
    be wrapped in a local Django transaction; successful steps survive failure.
    """

    def __init__(self, report=None):
        """Initialize per-run image reuse and an optional operator progress callback."""
        self.images = {}
        self.report = report or (lambda message: None)

    def request(self, query, variables, image=None):
        """Execute one JSON or multipart operation; redact all upstream error text.

        Args:
            query: Fixed operator GraphQL document.
            variables: Required JSON-serializable variable mapping.
            image: Optional bounded JPEG bytes for variable input.image.
        Raises:
            CommandError: Transport, schema, permission or business rejection.
        """
        headers = {'Authorization': f'Bearer {getattr(self, "app_token", settings.SALEOR_APP_TOKEN)}'}
        operation = json.dumps({'query': query, 'variables': variables}).encode()
        if image is None:
            payload = operation
            headers['Content-Type'] = 'application/json'
        else:
            boundary = uuid.uuid4().hex
            parts = []
            for name, value in [('operations', operation), ('map', b'{"0":["variables.input.image"]}')]:
                parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + value + b'\r\n')
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="0"; filename="sample.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + image + b'\r\n')
            payload = b''.join(parts) + f'--{boundary}--\r\n'.encode()
            headers['Content-Type'] = f'multipart/form-data; boundary={boundary}'
        # Documents are internal constants; never include raw variables or provider messages.
        label = parse(query).definitions[0].selection_set.selections[0].name.value
        self.report(f'Saleor operation: {label}')
        status = None
        try:
            try:
                with urlopen(Request(settings.SALEOR_API_URL, data=payload, headers=headers),
                             timeout=settings.SALEOR_TIMEOUT_SECONDS) as response:
                    raw = response.read(settings.SALEOR_RESPONSE_MAX_BYTES + 1)
            except HTTPError as error:
                status = error.code
                try:
                    raw = error.read(settings.SALEOR_RESPONSE_MAX_BYTES + 1)
                finally:
                    error.close()
            if len(raw) > settings.SALEOR_RESPONSE_MAX_BYTES:
                raise CommandError(f'SALEOR_RESPONSE_TOO_LARGE: operation={label}. Review SALEOR_RESPONSE_MAX_BYTES; no automatic mutation retry was attempted.')
            if status is not None and status != 400:
                raise CommandError(f'SALEOR_HTTP_{status}: operation={label}. Check the final API endpoint, proxy and authentication; redirects are not followed. Credentials and response bodies were omitted.')
            try:
                result = json.loads(raw)
            except (ValueError, UnicodeError):
                raise CommandError(f'SALEOR_INVALID_RESPONSE: operation={label}. Expected GraphQL JSON from the final Saleor endpoint, not an HTML/proxy page.') from None
            if not isinstance(result, dict):
                raise CommandError(f'SALEOR_INVALID_RESPONSE: operation={label}. Expected a GraphQL object.')
            if result.get('errors'):
                issues = result['errors']
                messages = [str(issue.get('message', '')).lower() for issue in issues if isinstance(issue, dict)] if isinstance(issues, list) else []
                if any('permission' in message or 'not authorized' in message or 'not authenticated' in message for message in messages):
                    code = 'SALEOR_GRAPHQL_PERMISSION'
                    hint = 'Check the active app token and required permissions (' + ', '.join(sorted(REQUIRED_APP_PERMISSIONS)) + '). Run devctl saleor-check; managed setup can be rerun with devctl builtin-setup.'
                elif any(term in message for message in messages for term in ('invalid token', 'token expired', 'token has expired', 'signature verification', 'invalidtokenerror', 'not enough segments')):
                    code = 'SALEOR_APP_AUTH'
                    hint = 'The app credential was rejected. Use the raw app token, not a staff JWT; run devctl saleor-check.'
                elif any(term in message for message in messages for term in ('cannot query field', 'unknown argument', 'unknown type', 'is not defined', 'was not provided', 'used in position')):
                    code = 'SALEOR_GRAPHQL_SCHEMA'
                    hint = 'The internal document or runtime schema differs from the pinned Saleor contract. Check the image version; do not rotate credentials to fix schema errors.'
                else:
                    code = 'SALEOR_GRAPHQL_ERROR'
                    hint = 'Check Saleor service logs for the server-side cause. No raw GraphQL error text was printed.'
                raise CommandError(f'{code}: operation={label}. {hint} Rerun builtin-setup only after resolving the cause.')
            if status is not None or not isinstance(result.get('data'), dict):
                raise CommandError(f'SALEOR_INVALID_RESPONSE: operation={label}. Missing successful GraphQL data.')
            return result['data']
        except CommandError:
            raise
        except (URLError, OSError, IncompleteRead) as error:
            reason = error.reason if isinstance(error, URLError) else error
            code = 'SALEOR_TIMEOUT' if isinstance(reason, (socket.timeout, TimeoutError)) else 'SALEOR_NETWORK'
            raise CommandError(f'{code}: operation={label}. Check Saleor health, container DNS/outbound access and SALEOR_TIMEOUT_SECONDS. No automatic mutation retry was attempted.') from None

    def check(self):
        """Read-only app identity/permissions/version preflight, without channel writes."""
        if not settings.SALEOR_APP_TOKEN:
            raise CommandError('SALEOR_APP_AUTH: SALEOR_APP_TOKEN is empty. Run builtin-setup for managed provisioning or configure a valid raw app token.')
        if len(settings.SALEOR_APP_TOKEN) != 30:
            raise CommandError('SALEOR_TOKEN_FORMAT: Saleor 3.23.44 requires an app token of exactly 30 characters. An older setup may have generated an incompatible token. Restore a matching valid 30-character native app credential through authorized Saleor administration. Builtin setup does not rotate existing tokens; do not truncate the token or delete data.')
        data = self.request('{app{id isActive permissions{code}}}', {})
        app = data.get('app')
        if not isinstance(app, dict) or not app.get('isActive'):
            raise CommandError('SALEOR_APP_AUTH: No active authenticated app. Verify the raw app token, app activation and matching .env; do not use a staff JWT.')
        permissions = app.get('permissions')
        if not isinstance(permissions, list):
            raise CommandError('SALEOR_INVALID_RESPONSE: operation=app. Expected app permissions.')
        granted = {row.get('code') for row in permissions if isinstance(row, dict)}
        missing = sorted(REQUIRED_APP_PERMISSIONS - granted)
        if missing:
            raise CommandError('SALEOR_APP_PERMISSION: Missing required app permissions: ' + ', '.join(missing) + '. No permissions were changed. For the project local app run devctl builtin-setup; for other apps grant the listed permissions through an authorized Saleor administrator.')
        version = self.request('{shop{version}}', {}).get('shop')
        import re
        value = version.get('version') if isinstance(version, dict) else None
        if not isinstance(value, str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+[a-zA-Z0-9.+-]{0,24}', value):
            raise CommandError('SALEOR_INVALID_RESPONSE: operation=shop. Expected the server version.')
        self.report('Saleor app authentication and required permissions accepted. Server version: ' + value)
        return value

    def mutate(self, field, input_type, values, selection, identity=None, image=None):
        """Run a fixed mutation; identity adds its optional required id argument."""
        declaration = '$input:' + input_type + '!'
        arguments = 'input:$input'
        variables = {'input': values}
        if identity is not None:
            declaration += ',$id:ID!'
            arguments += ',id:$id'
            variables['id'] = identity
        query = 'mutation(' + declaration + '){' + field + '(' + arguments + '){errors{field code} ' + selection + '}}'
        data = self.request(query, variables, image=image)
        payload = data.get(field)
        if not isinstance(payload, dict) or not isinstance(payload.get('errors'), list):
            raise CommandError(f'{field}: invalid provider response.')
        if payload['errors']:
            issue = payload['errors'][0]
            # Codes/fields are schema values; raw messages and credentials are omitted.
            raise CommandError(f"{field}: {issue.get('code', 'UNKNOWN')} at {issue.get('field') or 'input'}. Rerun after resolving the issue.")
        return payload

    def image(self, url):
        """Fetch a curated JPEG using validated persistent cache and bounded retries."""
        if url not in {record['image_url'] for record in build_dataset()}:
            raise CommandError('Image URL is not a reviewed sample source.')
        if url not in self.images:
            self.images[url] = fetch_image(url, self.report)
        return self.images[url]

    def channels(self):
        """Read validated channel configuration through the operator token."""
        rows = self.request('{channels{id slug currencyCode isActive}}', {}).get('channels')
        if not isinstance(rows, list) or any(not isinstance(row, dict) or not all(isinstance(row.get(key), str) and row[key] for key in ('id', 'slug', 'currencyCode')) or type(row.get('isActive')) is not bool for row in rows):
            raise CommandError('SALEOR_INVALID_RESPONSE: operation=channels. Expected channel IDs, slugs, currencies and active states.')
        return rows

    def validate_channel(self, channel):
        """Never change an existing channel's currency or reactivate it implicitly."""
        slug = json.dumps(channel['slug'])
        expected = settings.POLICY['demo']['currency']
        actual = json.dumps(channel['currencyCode'])
        if channel['currencyCode'] != expected:
            raise CommandError(f'SALEOR_CHANNEL_CURRENCY: slug={slug}; actual={actual}; expected={expected}; active={channel["isActive"]}. Use a separate unused SALEOR_CHANNEL (devctl demo-channel prepares the reserved demo slug), or deliberately choose matching demo currency/prices. No currency was changed and no exchange conversion was applied.')
        if not channel['isActive']:
            raise CommandError(f'SALEOR_CHANNEL_INACTIVE: slug={slug}; currency={actual}; active=false. Use devctl demo-channel for a separate active sample channel, or explicitly review/reactivate this channel in the staff Dashboard. No channel was reactivated.')
        return channel

    def ensure_channel(self, slug):
        """Create only a missing requested channel; compatible existing channels are reused."""
        rows = self.channels()
        channel = next((item for item in rows if item['slug'] == slug), None)
        if channel is None:
            config = settings.POLICY['demo']
            channel = self.mutate('channelCreate', 'ChannelCreateInput', {
                'name': slug, 'slug': slug, 'currencyCode': config['currency'],
                'defaultCountry': config['country'], 'isActive': True,
                'orderSettings': {'automaticallyConfirmAllNewOrders': False,
                                  'automaticallyFulfillNonShippableGiftCard': False,
                                  'markAsPaidStrategy': 'TRANSACTION_FLOW'}},
                'channel{id slug currencyCode isActive}')['channel']
        if not isinstance(channel, dict) or any(not isinstance(channel.get(key), str) or not channel[key] for key in ('id', 'slug', 'currencyCode')) or type(channel.get('isActive')) is not bool or channel['slug'] != slug:
            raise CommandError('SALEOR_INVALID_RESPONSE: operation=channelCreate. The requested channel was not confirmed.')
        channel = self.validate_channel(channel)
        self.report("Saleor channel ready: " + json.dumps(channel["slug"]) + "; currency=" + channel["currencyCode"] + "; active=true")
        return channel

    def prepare(self):
        """Check currency and create/reuse a demo channel, product type and categories."""
        channel = self.ensure_channel(settings.SALEOR_CHANNEL)
        types = self.request('{productTypes(first:100,filter:{search:"cxtra-demo"}){edges{node{id slug}}}}', {})['productTypes']['edges']
        product_type = next((edge['node'] for edge in types if edge['node']['slug'] == 'cxtra-demo'), None)
        if product_type is None:
            product_type = self.mutate('productTypeCreate', 'ProductTypeInput', {
                'name': 'Sample catalog', 'slug': 'cxtra-demo', 'isShippingRequired': True,
                'hasVariants': True}, 'productType{id}')['productType']
        categories = {}
        for slug in dict.fromkeys(record['category_slug'] for record in build_dataset()):
            node = self.request('query($slug:String!){category(slug:$slug){id}}', {'slug': slug})['category']
            if node is None:
                node = self.mutate('categoryCreate', 'CategoryInput', {
                    'name': slug.replace('-', ' ').title(), 'slug': slug}, 'category{id}')['category']
            categories[slug] = node['id']
        return channel['id'], product_type['id'], categories

    def import_record(self, record, channel_id, type_id, category_ids):
        """Create or repair one owned sample; publish only after image and price exist."""
        product = self.request('query($slug:String!){product(slug:$slug){id metadata{key value} variants{id sku} media{id alt}}}',
                               {'slug': record['slug']})['product']
        marker = {'key': SEED_KEY, 'value': SEED_VERSION}
        if product and marker not in product['metadata']:
            raise CommandError(f"Refusing to modify a non-sample product: {record['slug']}")
        if product is None:
            provenance = {key: record[key] for key in ('image_source', 'image_url', 'image_author', 'image_license', 'image_license_url')}
            description = json.dumps({'blocks': [{'type': 'paragraph', 'data': {'text':
                'Fictional demonstration listing. Historical card artwork is illustrative; this is not an authentic TCG offer.'}}]})
            product = self.mutate('productCreate', 'ProductCreateInput', {
                'name': record['name'], 'slug': record['slug'], 'productType': type_id,
                'category': category_ids[record['category_slug']], 'description': description,
                'externalReference': record['sku'],
                'metadata': [marker] + [{'key': key, 'value': value} for key, value in provenance.items()]},
                'product{id variants{id sku} media{id alt}}')['product']
        variant = next((item for item in product['variants'] if item['sku'] == record['sku']), None)
        if variant is None:
            variant = self.mutate('productVariantCreate', 'ProductVariantCreateInput', {
                'product': product['id'], 'sku': record['sku'], 'name': 'Demo edition',
                'attributes': [], 'trackInventory': False}, 'productVariant{id}')['productVariant']
        alt = f"{record['sku']} | {record['image_author']} | {record['image_license']}"
        if not any(media['alt'] == alt for media in product['media']):
            self.mutate('productMediaCreate', 'ProductMediaCreateInput',
                        {'product': product['id'], 'image': None, 'alt': alt}, 'media{id}',
                        image=self.image(record['image_url']))
        # Assign channel before variant pricing; defer public visibility until final step.
        self.mutate('productChannelListingUpdate', 'ProductChannelListingUpdateInput',
                    {'updateChannels': [{'channelId': channel_id, 'addVariants': [variant['id']]}]},
                    'product{id}', identity=product['id'])
        self.mutate('productVariantChannelListingUpdate', '[ProductVariantChannelListingAddInput!]',
                    [{'channelId': channel_id, 'price': record['price']}],
                    'variant{id}', identity=variant['id'])
        self.mutate('productChannelListingUpdate', 'ProductChannelListingUpdateInput',
                    {'updateChannels': [{'channelId': channel_id, 'isPublished': True,
                                         'visibleInListings': True, 'isAvailableForPurchase': True}]},
                    'product{id}', identity=product['id'])
        return {'id': product['id'], 'variant_id': variant['id']}

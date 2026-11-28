# SPDX-License-Identifier: AGPL-3.0-only
"""Reserved native shipping setup; real carrier fees remain payable separately."""
from decimal import Decimal
from django.conf import settings
from django.core.management.base import CommandError
from .demo import SaleorSeeder


class ShippingSeeder(SaleorSeeder):
    def __init__(self, report=None):
        super().__init__(report)
        self.app_token = settings.SALEOR_SHIPPING_APP_TOKEN

    def ensure(self, channel_id):
        if not self.app_token:
            raise CommandError('Configure SALEOR_SHIPPING_APP_TOKEN via builtin-setup. No shipping token was printed.')
        slug = 'cxtra-builtin-dispatch'
        legacy_slug = 'cxtra-license-dispatch'
        warehouses = self.request(
            'query($slugs:[String!]){warehouses(first:2,filter:{slugs:$slugs}){edges{node{id slug name}}}}',
            {'slugs': [slug, legacy_slug]},
        )['warehouses']['edges']
        matches = [e['node'] for e in warehouses if e['node']['slug'] in (slug,legacy_slug)]
        if len(matches) > 1:
            raise CommandError('Reserved builtin warehouse is ambiguous. Reconcile it explicitly; nothing was reassigned.')
        warehouse = matches[0] if matches else None
        if not warehouse:
            warehouse = self.mutate('createWarehouse', 'WarehouseCreateInput', {
                'name': 'CXTRA builtin dispatch', 'slug': slug,
                'address': {'firstName': 'CXTRA', 'lastName': 'License',
                            'streetAddress1': '1 Sample Street', 'city': 'Ho Chi Minh City', 'country': 'VN'},
            }, 'warehouse{id}')['warehouse']

        if warehouse.get('slug') == legacy_slug:
            values = {'slug': slug}
            if warehouse.get('name') == 'CXTRA License dispatch': values['name'] = 'CXTRA builtin dispatch'
            self.mutate('updateWarehouse', 'WarehouseUpdateInput', values, 'warehouse{id}', identity=warehouse['id'])

        # Saleor validates zone/warehouse compatibility against persisted channel
        # assignments. Finish each relationship before requesting the next one.
        channel = self.request('query($id:ID!){channel(id:$id){id warehouses{id}}}', {'id': channel_id})['channel']
        if not channel:
            raise CommandError('builtin shipping channel was not found. Reconcile the configured channel; no warehouse was moved.')
        if warehouse['id'] not in {w['id'] for w in channel['warehouses']}:
            self.mutate('channelUpdate', 'ChannelUpdateInput', {'addWarehouses': [warehouse['id']]},
                        'channel{id}', identity=channel_id)

        name = 'CXTRA Builtin external-carrier VN'
        legacy_name = 'CXTRA License external-carrier VN'
        page = self.request(
            'query($search:String!){shippingZones(first:100,filter:{search:$search}){pageInfo{hasNextPage} '
            'edges{node{id name channels{id} warehouses{id} '
            'shippingMethods{id name channelListings{channel{id} price{amount currency}}}}}}}',
            {'search': 'CXTRA'},
        )['shippingZones']
        matches = [e['node'] for e in page['edges'] if e['node']['name'] in (name, legacy_name)]
        if page['pageInfo']['hasNextPage'] or len(matches) > 1:
            raise CommandError('Reserved builtin shipping zone lookup is ambiguous. Reconcile matching zones explicitly; no zone was overwritten.')
        zone = matches[0] if matches else None
        if zone and zone['name'] == legacy_name:
            self.mutate('shippingZoneUpdate', 'ShippingZoneUpdateInput', {'name': name}, 'shippingZone{id}', identity=zone['id'])
        if not zone:
            created = self.mutate('shippingZoneCreate', 'ShippingZoneCreateInput', {
                'name': name, 'countries': ['VN'], 'default': False, 'addChannels': [channel_id],
            }, 'shippingZone{id}')['shippingZone']
            zone = dict(created, channels=[{'id': channel_id}], warehouses=[], shippingMethods=[])
        elif channel_id not in {c['id'] for c in zone['channels']}:
            self.mutate('shippingZoneUpdate', 'ShippingZoneUpdateInput', {'addChannels': [channel_id]},
                        'shippingZone{id}', identity=zone['id'])
        if warehouse['id'] not in {w['id'] for w in zone['warehouses']}:
            self.mutate('shippingZoneUpdate', 'ShippingZoneUpdateInput', {'addWarehouses': [warehouse['id']]},
                        'shippingZone{id}', identity=zone['id'])

        method_name = 'Seller-arranged carrier — fees outside checkout'
        methods = [m for m in zone['shippingMethods'] if m['name'] == method_name]
        if len(methods) > 1:
            raise CommandError('Reserved builtin shipping method is ambiguous. Reconcile it explicitly; no rate was changed.')
        method = methods[0] if methods else None
        if not method:
            method = self.mutate('shippingPriceCreate', 'ShippingPriceInput', {
                'name': method_name, 'type': 'PRICE', 'shippingZone': zone['id'],
            }, 'shippingMethod{id}')['shippingMethod']
            listing = None
        else:
            listing = next((c for c in method.get('channelListings', []) if c['channel']['id'] == channel_id), None)
        if not listing:
            self.mutate('shippingMethodChannelListingUpdate', 'ShippingMethodChannelListingInput', {
                'addChannels': [{'channelId': channel_id, 'price': '0', 'minimumOrderPrice': '0'}],
            }, 'shippingMethod{id}', identity=method['id'])
        elif Decimal(str(listing['price']['amount'])) != 0:
            raise CommandError('Reserved builtin shipping price was edited. Reconcile it explicitly; no price was overwritten.')
        self.report('Native seller-arranged shipping ready; carrier fees are outside the checkout total.')
        return warehouse['id']

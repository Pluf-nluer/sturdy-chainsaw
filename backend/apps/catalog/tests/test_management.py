# SPDX-License-Identifier: AGPL-3.0-only
"""Seller ownership, platform permissions and pinned privileged Saleor contracts."""
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from PIL import Image
from django.conf import settings
from django.test import TestCase, override_settings
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values
from apps.accounts.models import User
from apps.stores.models import Store
from apps.catalog.models import ManagedProduct
from apps.catalog import management as service
from apps.core.errors import DomainError, ErrorCode


class ManagementTests(TestCase):
    """Execute platform API operations, with a stateful contract-checked Saleor stub."""

    @classmethod
    def setUpClass(cls):
        """Load the exact upstream schema used by the pinned image."""
        super().setUpClass()
        cls.contract = build_schema((Path(__file__).parent/'fixtures/saleor-3.23.44.graphql').read_text())

    def setUp(self):
        """Create separate stores and a deliberately unprivileged ADMIN role."""
        self.owner = User.objects.create_user('seller_one','one@example.test','Example-password-1234',display_name='Seller One',role='SELLER')
        self.other = User.objects.create_user('seller_two','two@example.test','Example-password-1234',display_name='Seller Two',role='SELLER')
        self.admin = User.objects.create_user('admin_user','admin@example.test','Example-password-1234',display_name='Admin',role='ADMIN',is_staff=True,is_superuser=True)
        self.fake_admin = User.objects.create_user('role_admin','role@example.test','Example-password-1234',display_name='Role Admin',role='ADMIN',is_staff=True)
        self.store = Store.objects.create(owner=self.owner,name='First Store',slug='first-store')
        self.foreign = Store.objects.create(owner=self.other,name='Second Store',slug='second-store')
        self.client.force_login(self.owner)
        self.remote = None
        self.calls = []
        self.creates = 0
        self.lose_create_response = False

    def api(self, query, variables=None):
        """POST a GraphQL operation through a real Django session."""
        return self.client.post('/graphql/',{'query':query,'variables':variables or {}},content_type='application/json').json()

    def save(self, store=None):
        """Save an owner-bound draft without contacting Saleor."""
        query = 'mutation($store:Int!){saveManagedProduct(storeId:$store,input:{name:"Test Card",productTypeId:"type",sku:"TEST-SKU",price:"100",tags:["rare"]}){ok product{id revision syncStatus desiredPublished desiredPrice} errors{code field}}}'
        return self.api(query,{'store':store or self.store.pk})['data']['saveManagedProduct']

    def draft(self):
        """Return the ORM record saved through the public mutation."""
        result = self.save()
        self.assertTrue(result['ok'],result)
        return ManagedProduct.objects.get(pk=result['product']['id'])

    def provider(self, query, variables):
        """Validate each query/variable and emulate only the tested Saleor contract."""
        doc = parse(query)
        self.assertEqual(validate(self.contract,doc),[])
        self.assertIsInstance(get_variable_values(self.contract,doc.definitions[0].variable_definitions,variables),dict)
        field = doc.definitions[0].selection_set.selections[0].name.value
        self.calls.append((field,deepcopy(variables)))
        if field == 'product':
            return {'product':deepcopy(self.remote)}
        if field == 'channel':
            return {'channel':{'id':'channel','currencyCode':'VND','isActive':True}}
        if field == 'productCreate':
            self.creates += 1
            self.remote = {'id':'upstream-product','variants':[]}
            if self.lose_create_response:
                self.lose_create_response = False
                raise DomainError(ErrorCode.UPSTREAM_NETWORK)
            return {field:{'errors':[],'product':deepcopy(self.remote)}}
        if field == 'productVariantCreate':
            variant = {'id':'variant','sku':variables['input']['sku']}
            self.remote['variants'].append(variant)
            return {field:{'errors':[],'productVariant':deepcopy(variant)}}
        if field == 'productVariantUpdate':
            return {field:{'errors':[],'productVariant':{'id':'variant'}}}
        if field == 'productVariantChannelListingUpdate':
            return {field:{'errors':[],'variant':{'id':'variant'}}}
        if field == 'productVariantStocksUpdate':
            return {field:{'errors':[]}}
        if field == 'productDelete':
            self.remote = None
            return {field:{'errors':[]}}
        return {field:{'errors':[],'product':{'id':'upstream-product'}}}

    def sync(self, product):
        """Execute synchronization through the platform mutation and real service code."""
        query = 'mutation($id:UUID!,$rev:Int!){syncManagedProduct(id:$id,expectedRevision:$rev){ok product{id syncStatus saleorId variantId} errors{code field}}}'
        with patch('apps.catalog.management.admin_query',side_effect=self.provider),patch('apps.catalog.admin_client.admin_query',side_effect=self.provider):
            return self.api(query,{'id':str(product.pk),'rev':product.revision})['data']['syncManagedProduct']

    def test_foreign_store_and_foreign_product_are_hidden_without_side_effects(self):
        """Client-supplied IDs must not widen seller access or change foreign sync state."""
        self.assertEqual(self.save(self.foreign.pk)['errors'][0]['code'],'NOT_FOUND')
        product = self.draft()
        self.client.force_login(self.other)
        with patch('apps.catalog.management.admin_query') as network:
            result = self.api('mutation($id:UUID!){syncManagedProduct(id:$id,expectedRevision:1){ok errors{code}}}',{'id':str(product.pk)})
        self.assertEqual(result['data']['syncManagedProduct']['errors'][0]['code'],'NOT_FOUND')
        network.assert_not_called()
        product.refresh_from_db()
        self.assertEqual(product.sync_status,'PENDING')
        self.assertEqual(self.api('{managedProducts{id}}')['data']['managedProducts'],[])

    def test_draft_sync_and_lost_create_response_resume(self):
        """A committed remote create with a lost response is found by stable reference."""
        product = self.draft()
        self.lose_create_response = True
        first = self.sync(product)
        self.assertFalse(first['ok'])
        product.refresh_from_db()
        self.assertEqual(product.sync_status,'FAILED')
        self.assertIsNone(product.saleor_id)
        second = self.sync(product)
        self.assertTrue(second['ok'],second)
        self.assertEqual(self.creates,1)
        product.refresh_from_db()
        self.assertEqual(product.saleor_id,'upstream-product')
        self.assertEqual(product.sync_status,'READY')

    def test_approval_policy_and_revision_protect_published_edits(self):
        """Seller edits revert desired publication and unpublish before upstream content changes."""
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        product.refresh_from_db()
        product.desired_published = True
        product.save()
        query = 'mutation($id:UUID!,$rev:Int!){saveManagedProduct(id:$id,expectedRevision:$rev,input:{name:"Edited Card"}){ok product{revision desiredPublished} errors{code field}}}'
        result = self.api(query,{'id':str(product.pk),'rev':1})['data']['saveManagedProduct']
        self.assertTrue(result['ok'])
        self.assertFalse(result['product']['desiredPublished'])
        stale = self.api(query,{'id':str(product.pk),'rev':1})['data']['saveManagedProduct']
        self.assertEqual(stale['errors'][0]['code'],'CONFLICT')
        product.refresh_from_db()
        self.calls.clear()
        self.assertTrue(self.sync(product)['ok'])
        unpublish = next(i for i,(field,values) in enumerate(self.calls) if field=='productChannelListingUpdate' and values['input']['updateChannels'][0].get('isPublished') is False)
        update = next(i for i,(field,_) in enumerate(self.calls) if field=='productUpdate')
        self.assertLess(unpublish,update)

    def test_seller_cannot_publish_or_call_platform_admin_operations(self):
        """A product preset or ADMIN role string never replaces authorization."""
        result = self.api('mutation($id:Int!){saveManagedProduct(storeId:$id,input:{name:"Card",productTypeId:"type",sku:"SKU",price:"1",desiredPublished:true}){ok errors{code}}}',{'id':self.store.pk})
        self.assertEqual(result['data']['saveManagedProduct']['errors'][0]['code'],'AUTH_FORBIDDEN')
        for user in (self.owner,self.fake_admin):
            self.client.force_login(user)
            with patch('apps.catalog.management.admin_query') as network:
                result = self.api('mutation{adminEditProduct(productId:"foreign",input:{name:"Changed"}){ok errors{code}}}')
            self.assertEqual(result['data']['adminEditProduct']['errors'][0]['code'],'AUTH_FORBIDDEN')
            network.assert_not_called()

    def test_admin_global_operations_include_unassigned_products_and_safe_dashboard(self):
        """Permitted admins can edit unlinked Saleor products; sellers never get staff links."""
        self.client.force_login(self.admin)
        with patch('apps.catalog.admin_client.admin_query',side_effect=self.provider):
            result = self.api('mutation{adminEditProduct(productId:"upstream-product",input:{name:"Updated"}){ok errors{code}}}')
        self.assertTrue(result['data']['adminEditProduct']['ok'],result)
        with override_settings(SALEOR_DASHBOARD_URL='http://127.0.0.1:49177/dashboard/'):
            self.assertIsNotNone(self.api('{managementAccess{saleorDashboardUrl}}')['data']['managementAccess']['saleorDashboardUrl'])
            self.client.force_login(self.owner)
            self.assertIsNone(self.api('{managementAccess{saleorDashboardUrl}}')['data']['managementAccess']['saleorDashboardUrl'])

    def test_stock_allowlist_and_tombstone_deletion(self):
        """Stock changes require an owned ready variant and allowed warehouse."""
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        product.refresh_from_db()
        query = 'mutation($id:UUID!){setManagedStock(id:$id,warehouseId:"warehouse",quantity:5,expectedRevision:1){ok errors{code} product{revision}}}'
        self.assertEqual(self.api(query,{'id':str(product.pk)})['data']['setManagedStock']['errors'][0]['code'],'AUTH_FORBIDDEN')
        policy = deepcopy(settings.POLICY)
        policy['products']['warehouse_ids'] = 'warehouse'
        with override_settings(POLICY=policy),patch('apps.catalog.management.admin_query',side_effect=self.provider),patch('apps.catalog.admin_client.admin_query',side_effect=self.provider):
            result = self.api(query,{'id':str(product.pk)})['data']['setManagedStock']
        self.assertTrue(result['ok'],result)
        self.assertEqual(result['product']['revision'],2)
        with patch('apps.catalog.management.admin_query',side_effect=self.provider):
            result = self.api('mutation($id:UUID!){deleteManagedProduct(id:$id,expectedRevision:2){ok product{syncStatus} errors{code}}}',{'id':str(product.pk)})
        self.assertTrue(result['data']['deleteManagedProduct']['ok'],result)
        self.assertEqual(result['data']['deleteManagedProduct']['product']['syncStatus'],'DELETED')

    def test_managed_and_admin_delete_preserve_unresolved_credit_auctions(self):
        from datetime import timedelta
        from types import SimpleNamespace
        from django.utils import timezone
        from apps.auctions.models import MarketplaceAuction

        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        product.refresh_from_db()
        now = timezone.now()
        auction = MarketplaceAuction.objects.create(
            product=product, owner=self.owner, title='Credit auction', terms='Test terms',
            currency='VND', starting_price=100, bid_increment=10,
            credit_policy=MarketplaceAuction.CreditPolicy.PARTICIPATION,
            starts_at=now, ends_at=now + timedelta(hours=1), status='SCO_READY',
        )
        with patch('apps.catalog.management.admin_query', side_effect=self.provider) as upstream:
            for operation, request, identity in (
                (service.delete_product, SimpleNamespace(user=self.owner), product.pk),
                (service.admin_delete, SimpleNamespace(user=self.admin), product.saleor_id),
            ):
                with self.subTest(operation=operation.__name__), self.assertRaises(DomainError) as rejected:
                    operation(request, identity, product.revision)
                self.assertEqual(rejected.exception.code, ErrorCode.CONFLICT)
            upstream.assert_not_called()
            product.refresh_from_db()
            self.assertEqual(product.sync_status, 'READY')
            auction.status = 'UNSOLD'
            auction.save(update_fields=['status'])
            service.admin_delete(SimpleNamespace(user=self.admin), product.saleor_id, product.revision)
            upstream.assert_called_once()
        product.refresh_from_db()
        self.assertEqual(product.sync_status, 'DELETED')

    def test_admin_transfer_revokes_previous_seller(self):
        """Store ownership is changed only by the dedicated platform command."""
        product = self.draft()
        self.client.force_login(self.admin)
        result = self.api('mutation($id:UUID!,$store:Int!){reassignManagedProduct(id:$id,storeId:$store,expectedRevision:1){ok product{storeId revision} errors{code}}}',{'id':str(product.pk),'store':self.foreign.pk})
        self.assertTrue(result['data']['reassignManagedProduct']['ok'],result)
        self.client.force_login(self.owner)
        self.assertEqual(self.api('{managedProducts{id}}')['data']['managedProducts'],[])
        self.client.force_login(self.other)
        self.assertEqual(len(self.api('{managedProducts{id}}')['data']['managedProducts']),1)

    def test_public_presets_are_guidance_and_invalid_input_is_rejected(self):
        """Expose descriptive presets without mutation permissions or arbitrary attributes."""
        result = self.api('{publicConfig{productManagement{kinds conditions languages defaultKind}}}')
        self.assertIn('SINGLE',result['data']['publicConfig']['productManagement']['kinds'])
        result = self.api('mutation($store:Int!){saveManagedProduct(storeId:$store,input:{name:"Card",productTypeId:"type",sku:"BAD",price:"-1"}){ok errors{field code}}}',{'store':self.store.pk})
        self.assertEqual(result['data']['saveManagedProduct']['errors'][0]['field'],'price')

    def test_image_operations_are_owned_bounded_and_approval_gated(self):
        """Never accept an image URL or a media ID belonging to another product."""
        import base64
        buffer = BytesIO()
        Image.new('RGB', (8, 8)).save(buffer, format='JPEG')
        image = buffer.getvalue()
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        product.refresh_from_db()
        product.desired_published = True
        product.save()
        calls = []
        def provider(query,variables,**kwargs):
            """Validate multipart operation syntax and capture only safe test bytes."""
            doc = parse(query)
            self.assertEqual(validate(self.contract,doc),[])
            field=doc.definitions[0].selection_set.selections[0].name.value
            calls.append(field)
            if field=='product':
                return {'product':{'media':[]}}
            if field=='channel':
                return {'channel':{'id':'channel'}}
            if field=='productMediaCreate':
                self.assertEqual(kwargs['image'], image)
                return {field:{'errors':[],'media':{'id':'image'}}}
            return {field:{'errors':[],'product':{'id':'upstream-product'}}}
        query = 'mutation($id:UUID!,$image:String!){uploadManagedImage(id:$id,expectedRevision:1,imageBase64:$image,alt:"Test card"){ok product{revision desiredPublished} errors{code}}}'
        with patch('apps.catalog.management.admin_query',side_effect=provider),patch('apps.catalog.admin_client.admin_query',side_effect=provider):
            result=self.api(query,{'id':str(product.pk),'image':base64.b64encode(image).decode()})['data']['uploadManagedImage']
        self.assertTrue(result['ok'],result)
        self.assertFalse(result['product']['desiredPublished'])
        self.assertLess(calls.index('productChannelListingUpdate'),calls.index('productMediaCreate'))
        oversized = BytesIO()
        Image.new('L', (4001, 4000)).save(oversized, format='PNG')
        invalid_images = (
            'http://127.0.0.1/private',
            base64.b64encode(b'\xff\xd8\xfftest').decode(),
            base64.b64encode(oversized.getvalue()).decode(),
        )
        for invalid in invalid_images:
            with self.subTest(image=invalid), patch('apps.catalog.management.admin_query') as upstream:
                result = self.api(query, {'id': str(product.pk), 'image': invalid})['data']['uploadManagedImage']
                self.assertFalse(result['ok'])
                self.assertEqual(result['errors'][0]['code'], 'VALIDATION_INVALID')
                upstream.assert_not_called()

    def test_confirmed_unpublication_survives_a_known_upload_rejection(self):
        import base64

        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        ManagedProduct.objects.filter(pk=product.pk).update(desired_published=True)
        buffer = BytesIO()
        Image.new('RGB', (8, 8)).save(buffer, format='PNG')
        image = base64.b64encode(buffer.getvalue()).decode()
        query = ('mutation($id:UUID!,$image:String!){uploadManagedImage(id:$id,expectedRevision:1,'
                 'imageBase64:$image){ok product{id} errors{code}}}')

        def provider(document, variables, **kwargs):
            field = parse(document).definitions[0].selection_set.selections[0].name.value
            if field == 'product':
                return {'product': {'media': []}}
            if field == 'productMediaCreate':
                return {field: {'errors': [{'code': 'INVALID', 'field': 'image'}], 'media': None}}
            return self.provider(document, variables)

        with patch('apps.catalog.management.admin_query', side_effect=provider), patch(
            'apps.catalog.admin_client.admin_query', side_effect=provider
        ):
            result = self.api(query, {'id': str(product.pk), 'image': image})['data']['uploadManagedImage']
        self.assertFalse(result['ok'])
        self.assertEqual(result['errors'][0]['code'], 'VALIDATION_INVALID')
        product.refresh_from_db()
        self.assertFalse(product.desired_published)
        self.assertEqual(product.revision, 2)
        self.assertEqual(product.sync_status, 'READY')
        self.assertTrue(any(field == 'productChannelListingUpdate' and
                            variables['input']['updateChannels'][0].get('isPublished') is False
                            for field, variables in self.calls))

    def test_lost_media_delete_response_blocks_replay_and_leaves_gallery_readable(self):
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        ManagedProduct.objects.filter(pk=product.pk).update(desired_published=True)
        gallery = [{'id': 'image', 'url': '/media/image.png', 'alt': ''}]
        query = ('mutation($id:UUID!,$revision:Int!){deleteManagedImage(id:$id,'
                 'expectedRevision:$revision,mediaId:"image"){ok errors{code}}}')
        deletes = []

        def provider(document, variables):
            field = parse(document).definitions[0].selection_set.selections[0].name.value
            if field == 'product':
                return {'product': {'media': gallery.copy()}}
            if field == 'productMediaDelete':
                deletes.append(variables['id'])
                gallery.clear()
                raise DomainError(ErrorCode.UPSTREAM_NETWORK)
            return self.provider(document, variables)

        with patch('apps.catalog.management.admin_query', side_effect=provider), patch(
            'apps.catalog.admin_client.admin_query', side_effect=provider
        ):
            result = self.api(query, {'id': str(product.pk), 'revision': 1})['data']['deleteManagedImage']
            self.assertEqual(result['errors'][0]['code'], 'UPSTREAM_NETWORK')
            for revision in (1, 2):
                retry = self.api(query, {'id': str(product.pk), 'revision': revision})['data']['deleteManagedImage']
                self.assertEqual(retry['errors'][0]['code'], 'CONFLICT')
            data = self.api('query($id:UUID!){managedProductMedia(id:$id){id}}', {'id': str(product.pk)})['data']
            self.assertEqual(data['managedProductMedia'], [])
        self.assertEqual(deletes, ['image'])
        product.refresh_from_db()
        self.assertFalse(product.desired_published)
        self.assertEqual(product.revision, 2)
        self.assertEqual(product.sync_status, 'FAILED')

    def test_media_delete_requires_native_confirmation_of_product_and_media(self):
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        product.refresh_from_db()
        query = ('mutation($id:UUID!){deleteManagedImage(id:$id,expectedRevision:1,'
                 'mediaId:"image"){ok errors{code}}}')
        for native_product, native_media, confirmed in (
            (None, 'image', False),
            ('different-product', 'image', False),
            (product.saleor_id, 'different-media', False),
            (product.saleor_id, 'image', True),
        ):
            ManagedProduct.objects.filter(pk=product.pk).update(sync_status='READY', revision=1)

            def provider(document, variables):
                parsed = parse(document)
                self.assertEqual(validate(self.contract, parsed), [])
                field = parsed.definitions[0].selection_set.selections[0].name.value
                if field == 'product':
                    return {field: {'media': [{'id': 'image', 'url': '/media/image.png', 'alt': ''}]}}
                if field == 'productMediaDelete':
                    return {field: {'errors': [], 'media': {'id': native_media},
                                    'product': {'id': native_product} if native_product else None}}
                return self.provider(document, variables)

            with self.subTest(native_product=native_product, native_media=native_media), patch(
                'apps.catalog.management.admin_query', side_effect=provider
            ), patch('apps.catalog.admin_client.admin_query', side_effect=provider):
                result = self.api(query, {'id': str(product.pk)})['data']['deleteManagedImage']
                self.assertEqual(result['ok'], confirmed)
                if not confirmed:
                    self.assertEqual(result['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')
                product.refresh_from_db()
                self.assertEqual(product.sync_status, 'READY' if confirmed else 'FAILED')
                self.assertEqual(product.revision, 2)

    def test_lost_unpublication_response_blocks_gallery_write_until_safe_sync(self):
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        ManagedProduct.objects.filter(pk=product.pk).update(desired_published=True)
        gallery = [{'id': 'image', 'url': '/media/image.png', 'alt': ''}]
        query = ('mutation($id:UUID!,$revision:Int!){deleteManagedImage(id:$id,'
                 'expectedRevision:$revision,mediaId:"image"){ok errors{code}}}')
        hide_attempts = []

        def provider(document, variables):
            field = parse(document).definitions[0].selection_set.selections[0].name.value
            if field == 'product':
                return {'product': {'media': gallery}}
            if field == 'productChannelListingUpdate':
                hide_attempts.append(variables['input']['updateChannels'][0]['isPublished'])
                raise DomainError(ErrorCode.UPSTREAM_NETWORK)
            if field == 'productMediaDelete':
                self.fail('Gallery write must wait for confirmed unpublication.')
            return self.provider(document, variables)

        with patch('apps.catalog.management.admin_query', side_effect=provider), patch(
            'apps.catalog.admin_client.admin_query', side_effect=provider
        ):
            first = self.api(query, {'id': str(product.pk), 'revision': 1})['data']['deleteManagedImage']
            self.assertEqual(first['errors'][0]['code'], 'UPSTREAM_NETWORK')
            for revision in (1, 2):
                reply = self.api(query, {'id': str(product.pk), 'revision': revision})['data']['deleteManagedImage']
                self.assertEqual(reply['errors'][0]['code'], 'CONFLICT')
        self.assertEqual(hide_attempts, [False])
        product.refresh_from_db()
        self.assertEqual((product.desired_published, product.sync_status, product.revision), (False, 'FAILED', 2))

        self.calls.clear()
        self.assertTrue(self.sync(product)['ok'])
        publication = [
            channel['isPublished']
            for field, variables in self.calls if field == 'productChannelListingUpdate'
            for channel in variables['input']['updateChannels'] if 'isPublished' in channel
        ]
        self.assertTrue(publication)
        self.assertFalse(any(publication))
        product.refresh_from_db()
        self.assertEqual((product.desired_published, product.sync_status, product.revision), (False, 'READY', 2))

    def test_approval_read_error_and_confirmed_hide_rejection_preserve_revision(self):
        product = self.draft()
        self.assertTrue(self.sync(product)['ok'])
        ManagedProduct.objects.filter(pk=product.pk).update(desired_published=True)
        query = ('mutation($id:UUID!){deleteManagedImage(id:$id,expectedRevision:1,'
                 'mediaId:"image"){ok errors{code}}}')

        for read_fails in (True, False):
            def provider(document, variables):
                field = parse(document).definitions[0].selection_set.selections[0].name.value
                if field == 'product':
                    return {'product': {'media': [{'id': 'image', 'url': '/media/image.png', 'alt': ''}]}}
                if field == 'channel' and read_fails:
                    raise DomainError(ErrorCode.UPSTREAM_NETWORK)
                if field == 'productChannelListingUpdate':
                    return {field: {'errors': [{'code': 'INVALID', 'field': 'input'}], 'product': None}}
                if field == 'productMediaDelete':
                    self.fail('A failed approval step must stop the gallery write.')
                return self.provider(document, variables)

            with self.subTest(read_fails=read_fails), patch(
                'apps.catalog.management.admin_query', side_effect=provider
            ), patch('apps.catalog.admin_client.admin_query', side_effect=provider):
                result = self.api(query, {'id': str(product.pk)})['data']['deleteManagedImage']
                self.assertEqual(result['errors'][0]['code'], 'UPSTREAM_NETWORK' if read_fails else 'VALIDATION_INVALID')
                product.refresh_from_db()
                self.assertEqual((product.desired_published, product.sync_status, product.revision), (True, 'READY', 1))

    def test_admin_browse_documents_are_pinned_and_not_available_to_sellers(self):
        """Global catalog queries include drafts; no untrusted client document is forwarded."""
        self.client.force_login(self.admin)
        def provider(query,variables):
            """Validate all global read documents against the pinned Saleor schema."""
            document = parse(query)
            self.assertEqual(validate(self.contract,document),[])
            field = document.definitions[0].selection_set.selections[0].name.value
            if field=='products':
                self.assertNotIn('channel',variables)
                return {'products':{'edges':[{'node':{'id':'unassigned','name':'Draft','slug':'draft','description':None}}],
                                    'pageInfo':{'hasNextPage':False,'endCursor':'cursor'}}}
            return {field:{'edges':[{'node':{'id':'option','name':'Option'}}]}}
        with patch('apps.catalog.management_schema.admin_query',side_effect=provider):
            result=self.api('{adminProducts{products{id name} hasNextPage} managementProductTypes{id name} managementWarehouses{id name}}')
        self.assertNotIn('errors',result)
        self.assertEqual(result['data']['adminProducts']['products'][0]['id'],'unassigned')
        self.client.force_login(self.owner)
        with patch('apps.catalog.management_schema.admin_query') as upstream:
            self.assertEqual(self.api('{adminProducts{hasNextPage}}')['errors'][0]['extensions']['code'],'AUTH_FORBIDDEN')
        upstream.assert_not_called()

    def test_privileged_transport_keeps_credentials_server_side_and_uses_multipart(self):
        """Exercise real request encoding with a mocked socket opener."""
        from unittest.mock import MagicMock
        from apps.catalog.admin_client import admin_query
        response=MagicMock()
        response.__enter__.return_value.read.return_value=b'{"data":{"productMediaCreate":{"errors":[],"media":{"id":"image"}}}}'
        opener=MagicMock()
        opener.open.return_value=response
        with override_settings(SALEOR_APP_TOKEN='private-app-token'),patch('apps.catalog.admin_client.build_opener',return_value=opener):
            admin_query('mutation($input:ProductMediaCreateInput!){productMediaCreate(input:$input){media{id} errors{code}}}',
                        {'input':{'product':'product','image':None}},image=b'\x89PNG\r\n\x1a\ntest')
        request=opener.open.call_args.args[0]
        self.assertEqual(request.get_header('Authorization'),'Bearer private-app-token')
        self.assertIn(b'"variables.input.image"',request.data)
        self.assertIn(b'Content-Type: image/png',request.data)
        self.assertNotIn(b'private-app-token',request.data)
        with override_settings(SALEOR_APP_TOKEN=''),patch('apps.catalog.admin_client.build_opener') as network,self.assertRaises(DomainError):
            admin_query('{__typename}',{})
        network.assert_not_called()

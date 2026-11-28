# SPDX-License-Identifier: AGPL-3.0-only
"""Image decoding, ownership, revisioned writes and guarded HTTP delivery."""
import base64
from copy import deepcopy
import io
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from PIL import Image, PngImagePlugin
from apps.accounts.models import User
from apps.stores.models import Store, StoreLogo


class StoreLogoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.seller = User.objects.create_user('logo_seller', 'seller@example.test', None, display_name='Seller', role='SELLER')
        cls.other = User.objects.create_user('logo_other', 'other@example.test', None, display_name='Other', role='SELLER')
        cls.buyer = User.objects.create_user('logo_buyer', 'buyer@example.test', None, display_name='Buyer')
        cls.admin = User.objects.create_user('logo_admin', 'admin@example.test', None, display_name='Admin', role='ADMIN')
        cls.limited = User.objects.create_user('logo_limited', 'limited@example.test', None, display_name='Limited Admin', role='ADMIN')
        cls.admin.user_permissions.add(Permission.objects.get(codename='manage_all_products', content_type__app_label='catalog'))
        cls.store = Store.objects.create(owner=cls.seller, name='Logo Shop', slug='logo-shop')
        cls.foreign = Store.objects.create(owner=cls.other, name='Other Shop', slug='other-shop')

    def setUp(self):
        self.client.force_login(self.seller)

    def image(self, format='PNG', size=(24, 16), color='red', **save):
        output = io.BytesIO()
        Image.new('RGBA' if format == 'PNG' else 'RGB', size, color).save(output, format=format, **save)
        return base64.b64encode(output.getvalue()).decode('ascii')

    def api(self, query, values=None, client=None):
        return (client or self.client).post('/graphql/', {'query': query, 'variables': values or {}}, content_type='application/json').json()

    def upload(self, revision=0, image=None, alt='Shop emblem', client=None):
        return self.api('mutation($r:Int!,$i:String!,$alt:String){uploadMyStoreLogo(expectedRevision:$r,imageBase64:$i,alt:$alt){ok changed store{id logoUrl logoAlt logoRevision} errors{code field}}}',
                        dict(r=revision, i=image if image is not None else self.image(), alt=alt), client)['data']['uploadMyStoreLogo']

    def delete(self, revision):
        return self.api('mutation($r:Int!){deleteMyStoreLogo(expectedRevision:$r){ok changed store{id logoUrl logoAlt logoRevision} errors{code field}}}',
                        dict(r=revision))['data']['deleteMyStoreLogo']

    def test_upload_stores_normalized_bytes_and_public_metadata(self):
        result = self.upload()
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['changed'])
        self.assertEqual(result['store']['logoRevision'], 1)
        self.assertTrue(result['store']['logoUrl'].startswith('/api/stores/'))
        blob = bytes(StoreLogo.objects.get(store=self.store).content)
        with Image.open(io.BytesIO(blob)) as image:
            self.assertEqual((image.format, image.mode, image.size), ('JPEG', 'RGB', (24, 16)))
        public = self.api('{store(slug:"logo-shop"){logoUrl logoRevision logoAlt}}', client=Client())
        self.assertEqual(public['data']['store']['logoAlt'], 'Shop emblem')
        self.assertNotIn('seller@example.test', str(public))

    def test_source_metadata_is_removed_and_alpha_composites_on_white(self):
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text('Author', 'private-source@example.test')
        result = self.upload(image=self.image(color=(255, 0, 0, 0), pnginfo=metadata))
        self.assertTrue(result['ok'])
        blob = bytes(StoreLogo.objects.get().content)
        self.assertNotIn(b'private-source', blob)
        with Image.open(io.BytesIO(blob)) as image:
            self.assertEqual(image.getpixel((0, 0)), (255, 255, 255))
            self.assertNotIn('Author', image.info)
            self.assertEqual(len(image.getexif()), 0)

    def test_jpeg_exif_orientation_is_applied_then_discarded(self):
        exif = Image.Exif()
        exif[274] = 6
        result = self.upload(image=self.image(format='JPEG', size=(30, 10), exif=exif))
        self.assertTrue(result['ok'])
        with Image.open(io.BytesIO(bytes(StoreLogo.objects.get().content))) as image:
            self.assertEqual(image.size, (10, 30))
            self.assertEqual(len(image.getexif()), 0)

    def test_thumbnail_respects_configured_side_and_aspect_ratio(self):
        policy = deepcopy(settings.POLICY)
        policy['stores']['logo_max_side'] = 64
        with self.settings(POLICY=policy):
            self.assertTrue(self.upload(image=self.image(size=(640, 320)))['ok'])
        with Image.open(io.BytesIO(bytes(StoreLogo.objects.get().content))) as image:
            self.assertEqual(image.size, (64, 32))

    def test_identical_upload_is_noop_and_stale_revision_is_rejected_before_decode(self):
        self.assertTrue(self.upload()['changed'])
        self.assertFalse(self.upload(revision=1)['changed'])
        self.assertEqual(StoreLogo.objects.count(), 1)
        with patch('apps.stores.logos.normalize_image') as decode:
            result = self.upload(revision=0)
        decode.assert_not_called()
        self.assertEqual(result['errors'][0]['code'], 'CONFLICT')
        self.store.refresh_from_db()
        self.assertEqual(self.store.logo_revision, 1)

    def test_replacement_invalidates_old_url_and_remains_one_blob(self):
        first = self.upload()['store']['logoUrl']
        second = self.upload(revision=1, image=self.image(color='blue'))['store']['logoUrl']
        self.assertNotEqual(first, second)
        self.assertEqual(Client().get(first).status_code, 404)
        self.assertEqual(Client().get(second).status_code, 200)
        self.assertEqual(StoreLogo.objects.count(), 1)

    def test_delete_clears_bytes_alt_and_digest_but_preserves_revision_history(self):
        first = self.upload()['store']['logoUrl']
        result = self.delete(1)
        self.assertTrue(result['ok'])
        self.assertTrue(result['changed'])
        self.assertIsNone(result['store']['logoUrl'])
        self.assertEqual(result['store']['logoAlt'], '')
        self.assertEqual(result['store']['logoRevision'], 2)
        self.assertEqual(StoreLogo.objects.count(), 0)
        self.assertEqual(Client().get(first).status_code, 404)
        self.assertFalse(self.delete(2)['changed'])
        third = self.upload(revision=2)['store']
        self.assertEqual(third['logoRevision'], 3)

    def test_roles_authentication_and_missing_store_do_not_decode_images(self):
        with patch('apps.stores.logos.normalize_image') as decode:
            self.assertEqual(self.upload(client=Client())['errors'][0]['code'], 'AUTH_REQUIRED')
            for user in (self.buyer, self.limited):
                self.client.force_login(user)
                self.assertEqual(self.upload()['errors'][0]['code'], 'AUTH_FORBIDDEN')
            Store.objects.filter(pk=self.foreign.pk).delete()
            self.client.force_login(self.other)
            self.assertEqual(self.upload()['errors'][0]['code'], 'NOT_FOUND')
        decode.assert_not_called()

    def test_owner_only_mutations_and_admins_do_not_write_foreign_store(self):
        self.upload()
        self.client.force_login(self.other)
        self.assertTrue(self.upload()['ok'])
        self.assertTrue(self.delete(1)['ok'])
        self.assertTrue(StoreLogo.objects.filter(store=self.store).exists())
        self.client.force_login(self.admin)
        self.assertEqual(self.upload()['errors'][0]['code'], 'NOT_FOUND')
        result = self.api('mutation{deleteMyStoreLogo(storeId:1,expectedRevision:1){ok}}')
        self.assertEqual(result['errors'][0]['extensions']['code'], 'PARAMETER_UNKNOWN')

    def test_suspension_blocks_upload_but_allows_owner_deletion(self):
        url = self.upload()['store']['logoUrl']
        self.store.is_suspended = True
        self.store.save(update_fields=['is_active', 'is_suspended'])
        self.assertEqual(self.upload(revision=1)['errors'][0]['code'], 'AUTH_FORBIDDEN')
        self.assertEqual(Client().get(url).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertTrue(self.delete(1)['ok'])

    def test_public_private_access_and_moderation_cache_headers(self):
        url = self.upload()['store']['logoUrl']
        public = Client()
        response = public.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'image/jpeg')
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertEqual(public.get(url, HTTP_IF_NONE_MATCH=response['ETag']).status_code, 200)
        head = public.head(url)
        self.assertEqual(head.status_code, 200)
        self.assertEqual(head.content, b'')
        self.assertEqual(int(head['Content-Length']), len(response.content))
        self.store.is_active = False
        self.store.save(update_fields=['is_active', 'is_suspended'])
        hidden = public.get(url, HTTP_IF_NONE_MATCH=response['ETag'])
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(hidden['Cache-Control'], 'private, no-store')
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.limited)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_inactive_owner_hides_public_image(self):
        url = self.upload()['store']['logoUrl']
        self.seller.is_active = False
        self.seller.save()
        self.assertEqual(Client().get(url).status_code, 404)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_feature_flag_stops_uploads_but_keeps_existing_read_and_delete(self):
        url = self.upload()['store']['logoUrl']
        policy = deepcopy(settings.POLICY)
        policy['stores']['logo_uploads_enabled'] = False
        with self.settings(POLICY=policy):
            self.assertEqual(self.upload(revision=1)['errors'][0]['code'], 'FEATURE_DISABLED')
            self.assertEqual(Client().get(url).status_code, 200)
            self.assertTrue(self.delete(1)['ok'])

    def test_invalid_base64_unsupported_or_corrupt_images_do_not_change_existing_logo(self):
        self.upload()
        before = bytes(StoreLogo.objects.get().content)
        bad = ['not base64!', 'data:image/png;base64,' + self.image(), base64.b64encode(b'<svg></svg>').decode(),
               base64.b64encode(b'\xff\xd8\xffbroken jpeg').decode(), self.image(format='GIF'), '']
        for value in bad:
            with self.subTest(value=value[:24]):
                result = self.upload(revision=1, image=value)
                self.assertEqual(result['errors'][0]['code'], 'VALIDATION_INVALID')
        self.assertEqual(bytes(StoreLogo.objects.get().content), before)

    def test_animated_png_and_pixel_byte_output_budgets_are_enforced(self):
        output = io.BytesIO()
        Image.new('RGB', (10, 10), 'red').save(output, format='PNG', save_all=True,
                                            append_images=[Image.new('RGB', (10, 10), 'blue')])
        self.assertFalse(self.upload(image=base64.b64encode(output.getvalue()).decode())['ok'])
        for key, value in (('logo_max_pixels', 10), ('logo_input_max_bytes', 10), ('logo_max_bytes', 10)):
            policy = deepcopy(settings.POLICY)
            policy['stores'][key] = value
            with self.settings(POLICY=policy):
                self.assertEqual(self.upload()['errors'][0]['field'], 'imageBase64')
        self.assertEqual(StoreLogo.objects.count(), 0)

    def test_alt_normalization_bound_controls_and_null_are_explicit(self):
        result = self.upload(alt='  Cafe\u0301 shop  ')
        self.assertEqual(result['store']['logoAlt'], 'Café shop')
        for value in ('x' * 181, 'line\nbreak', None):
            self.assertEqual(self.upload(revision=1, alt=value)['errors'][0]['field'], 'alt')
        result = self.upload(revision=1, alt='')
        self.assertTrue(result['changed'])
        self.assertEqual(result['store']['logoAlt'], '')

    def test_logo_content_and_metadata_commit_together(self):
        with patch('apps.stores.logos.Store.save', side_effect=RuntimeError('private DB details')):
            result = self.api('mutation($i:String!){uploadMyStoreLogo(expectedRevision:0,imageBase64:$i){ok}}', dict(i=self.image()))
        self.assertEqual(result['errors'][0]['extensions']['code'], 'INTERNAL_ERROR')
        self.assertEqual(StoreLogo.objects.count(), 0)
        self.store.refresh_from_db()
        self.assertEqual((self.store.logo_revision, self.store.logo_digest), (0, ''))

    def test_http_methods_large_ids_and_missing_blobs_are_safe(self):
        url = self.upload()['store']['logoUrl']
        self.assertEqual(self.client.post(url).status_code, 405)
        self.assertEqual(Client().get('/api/stores/999999999999999999999999/logo/1/').status_code, 404)
        self.assertEqual(Client().get(f'/api/stores/{self.store.pk}/logo/9999999999999999999/').status_code, 404)
        StoreLogo.objects.all().delete()
        self.assertEqual(Client().get(url).status_code, 404)

    def test_public_config_and_schema_do_not_expose_raw_blob_or_digest(self):
        query = self.api('{publicConfig{storeLogos{uploadsEnabled inputMaxBytes maxSide maxPixels maxBytes altMaxLength}}}', client=Client())
        self.assertEqual(query['data']['publicConfig']['storeLogos']['maxSide'], 512)
        self.assertIn('errors', self.api('{myStore{logoContent logoDigest}}'))

    def test_revision_is_rechecked_after_expensive_image_validation(self):
        from apps.stores.logos import normalize_image
        data = normalize_image(self.image())

        def concurrent_change(value):
            Store.objects.filter(pk=self.store.pk).update(logo_revision=1)
            return data

        with patch('apps.stores.logos.normalize_image', side_effect=concurrent_change):
            result = self.upload()
        self.assertEqual(result['errors'][0]['code'], 'CONFLICT')
        self.assertEqual(StoreLogo.objects.count(), 0)

    def test_store_metadata_queries_do_not_load_image_blob(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.upload()
        with CaptureQueriesContext(connection) as queries:
            result = self.api('{store(slug:"logo-shop"){id logoUrl logoAlt}}', client=Client())
        self.assertNotIn('errors', result)
        self.assertTrue(queries.captured_queries)
        self.assertFalse(any('stores_storelogo' in query['sql'] for query in queries.captured_queries))

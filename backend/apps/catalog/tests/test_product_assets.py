# SPDX-License-Identifier: AGPL-3.0-only
"""Real files, product sharing, closure recovery, permissions and HTTP media."""
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
import os
import subprocess

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings, Client
from PIL import Image

from apps.accounts.models import User
from apps.core.errors import DomainError, ErrorCode
from apps.stores.models import Store, StoreClosure
from apps.stores import closure
from apps.stores.status import change as status_change
from apps.catalog.models import ManagedProduct, ProductAsset, ProductAssetReference
from apps.catalog import product_assets as service
from apps.catalog.management import delete_product


class ProductAssetTests(TransactionTestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.configuration = override_settings(MEDIA_ROOT=self.temporary.name, FUZCAKE_ENABLED=False)
        self.configuration.enable()
        self.addCleanup(self.configuration.disable)
        self.seller = User.objects.create_user('asset_seller', 'seller@example.test', 'test-secret',
                                               role='SELLER', display_name='Seller')
        self.other = User.objects.create_user('asset_other', 'other@example.test', 'test-secret',
                                              role='SELLER', display_name='Other')
        self.store = Store.objects.create(owner=self.seller, name='Media Store', slug='media-store')
        self.product = self.make_product('first')
        self.second = self.make_product('second')
        self.request = SimpleNamespace(user=self.seller)
        self.foreign = SimpleNamespace(user=self.other)

    def make_product(self, suffix):
        return ManagedProduct.objects.create(
            store=self.store, name=suffix, slug=suffix, sku=suffix, price=100,
            product_type_id='type', saleor_id='native-' + suffix,
            sync_status='READY', created_by=self.seller, updated_by=self.seller,
        )

    def image(self):
        output = BytesIO()
        Image.new('RGB', (8, 8), 'red').save(output, 'PNG')
        return SimpleUploadedFile('unsafe-name.png', output.getvalue(), content_type='image/png')

    def upload(self, product=None, ref=None):
        product = product or self.product
        product.refresh_from_db()
        return service.change(self.request, product.pk, product.revision, ref or uuid4(),
                              'UPLOAD', uploaded=self.image(), alt='Example')

    def test_shared_file_survives_detach_and_product_delete_until_last_reference(self):
        result, _ = self.upload()
        asset = ProductAsset.objects.get(pk=result['id'])
        service.change(self.request, self.second.pk, 1, uuid4(), 'ATTACH', asset_id=asset.pk)
        with patch('apps.catalog.management.delete_upstream'):
            self.product.refresh_from_db()
            delete_product(self.request, self.product.pk, self.product.revision)
        self.assertEqual(service.prune()['purged'], 0)
        self.assertTrue(service.path_for(asset.storage_key).exists())
        self.second.refresh_from_db()
        service.change(self.request, self.second.pk, self.second.revision, uuid4(), 'REMOVE', asset_id=asset.pk)
        self.assertEqual(service.prune()['purged'], 1)
        self.assertFalse(service.path_for(asset.storage_key).exists())
        self.assertEqual(service.prune()['purged'], 0)

    def test_retry_does_not_recreate_removed_reference_and_changed_body_conflicts(self):
        ref = uuid4()
        first, created = self.upload(ref=ref)
        again, created_again = service.change(self.request, self.product.pk, 1, ref,
                                               'UPLOAD', uploaded=self.image(), alt='Example')
        self.assertEqual((again, created_again), (first, False))
        service.change(self.request, self.product.pk, 2, uuid4(), 'REMOVE', asset_id=first['id'])
        service.change(self.request, self.product.pk, 1, ref, 'UPLOAD', uploaded=self.image(), alt='Example')
        self.assertFalse(ProductAssetReference.objects.exists())
        with self.assertRaises(DomainError) as conflict:
            service.change(self.request, self.product.pk, 1, ref, 'UPLOAD', uploaded=self.image(), alt='Changed')
        self.assertEqual(conflict.exception.code, ErrorCode.CONFLICT)

    def test_foreign_scope_and_stale_revision_cannot_publish_files(self):
        with self.assertRaises(DomainError):
            service.change(self.foreign, self.product.pk, 1, uuid4(), 'UPLOAD', uploaded=self.image())
        with self.assertRaises(DomainError):
            service.change(self.request, self.product.pk, 0, uuid4(), 'UPLOAD', uploaded=self.image())
        self.assertFalse(ProductAsset.objects.exists())
        self.assertFalse(list(Path(self.temporary.name).rglob('*.bin')))

    def test_rollback_after_file_publication_removes_uncommitted_file(self):
        with patch('apps.catalog.product_assets.Command.objects.create', side_effect=RuntimeError('fixture')):
            with self.assertRaises(RuntimeError):
                self.upload()
        self.assertFalse(ProductAsset.objects.exists())
        self.assertFalse(list(Path(self.temporary.name).rglob('*.bin')))

    def test_unlink_failure_is_retryable_and_never_claims_purge(self):
        result, _ = self.upload()
        service.change(self.request, self.product.pk, 2, uuid4(), 'REMOVE', asset_id=result['id'])
        with patch('pathlib.Path.unlink', side_effect=OSError('fixture')):
            self.assertEqual(service.prune()['failed'], 1)
        self.assertIsNone(ProductAsset.objects.get().purged_at)
        self.assertEqual(service.prune()['purged'], 1)

    def test_pause_keeps_file_and_permanent_closure_resumes_after_native_timeout(self):
        result, _ = self.upload()
        self.store.is_active = False
        self.store.save(update_fields=['is_active'])
        self.assertEqual(service.prune()['purged'], 0)
        args = dict(store_id=self.store.pk, expected_revision=0, client_reference=uuid4(),
                    reason='Permanently stop this shop.', confirmed=True)
        self.assertEqual(closure.request_closure(self.request, **args)['state'], 'CLOSING')
        self.assertEqual(closure.request_closure(self.request, **args)['state'], 'CLOSING')
        with patch('apps.catalog.management.delete_upstream', side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)):
            self.assertEqual(closure.process()['failed'], 1)
        self.assertIsNone(StoreClosure.objects.get().completed_at)
        self.assertTrue(ProductAssetReference.objects.exists())
        with self.assertRaises(DomainError):
            status_change(self.request, True, 1, uuid4())
        with patch('apps.catalog.management.delete_upstream'):
            self.assertEqual(closure.process()['closed'], 1)
        self.assertEqual(service.prune()['purged'], 1)
        self.assertIsNotNone(StoreClosure.objects.get().completed_at)
        self.assertTrue(User.objects.filter(pk=self.seller.pk).exists())

    def test_closure_rejects_foreign_owner_and_missing_confirmation(self):
        with self.assertRaises(DomainError):
            closure.request_closure(self.foreign, self.store.pk, 0, uuid4(), 'Close permanently.', True)
        with self.assertRaises(DomainError):
            closure.request_closure(self.request, self.store.pk, 0, uuid4(), 'Close permanently.', False)
        self.assertFalse(StoreClosure.objects.exists())

    def test_owner_and_public_http_range_require_visibility_and_native_proof(self):
        result, _ = self.upload()
        url = result['url']
        client = Client()
        self.assertEqual(client.get(url).status_code, 404)
        client.force_login(self.other)
        self.assertEqual(client.get(url).status_code, 404)
        client.force_login(self.seller)
        response = client.get(url, HTTP_RANGE='bytes=0-5')
        self.assertEqual(response.status_code, 206)
        self.assertEqual(len(b''.join(response.streaming_content)), 6)
        client.logout()
        self.product.desired_published = True
        self.product.save(update_fields=['desired_published'])
        with patch('apps.catalog.schema.CatalogQuery.resolve_product', return_value=None):
            self.assertEqual(client.get(url).status_code, 404)
        with patch('apps.catalog.schema.CatalogQuery.resolve_product', return_value={'id': self.product.saleor_id}):
            self.assertEqual(client.head(url).status_code, 200)
        with patch('apps.catalog.schema.CatalogQuery.resolve_product', return_value={'id': self.product.saleor_id}):
            self.assertEqual(client.get(url, HTTP_RANGE='bytes=999999-').status_code, 416)

    def test_multipart_stream_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.seller)
        values = dict(productId=str(self.product.pk), expectedRevision='1', clientReference=str(uuid4()), alt='Photo')
        self.assertEqual(client.post('/api/products/uploads/', {**values, 'file': self.image()}).status_code, 403)
        csrf = client.get('/auth/csrf/').json()['csrfToken']
        response = client.post('/api/products/uploads/', {**values, 'file': self.image()}, HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200, response.content)
        response = client.post('/api/products/uploads/', {**values, 'file': [self.image(), self.image()]},
                               HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 400)

    def test_real_mp4_is_local_and_has_no_message_expiry(self):
        source = Path(self.temporary.name) / 'fixture.mp4'
        subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', '-f', 'lavfi', '-i',
                        'color=c=blue:s=32x32:d=1', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(source)],
                       check=True, timeout=20)
        asset, _ = service.change(self.request, self.product.pk, 1, uuid4(), 'UPLOAD',
                                  uploaded=SimpleUploadedFile('video.mp4', source.read_bytes()))
        self.assertEqual(asset['contentType'], 'video/mp4')
        self.assertEqual(service.prune()['purged'], 0)
        self.assertTrue(ProductAssetReference.objects.filter(asset_id=asset['id']).exists())

    def test_orphan_file_is_removed_only_in_own_namespace(self):
        directory = service.folder('uploads/products')
        orphan = directory / (uuid4().hex + '.bin')
        orphan.write_bytes(b'orphan')
        os.utime(orphan, (0, 0))
        unrelated = directory / 'source.json'
        unrelated.write_bytes(b'{}')
        service.prune()
        self.assertFalse(orphan.exists())
        self.assertTrue(unrelated.exists())

    def test_corrupt_and_oversize_uploads_leave_no_file_or_metadata(self):
        with self.assertRaises(DomainError):
            service.change(self.request, self.product.pk, 1, uuid4(), 'UPLOAD',
                           uploaded=SimpleUploadedFile('fake.mp4', b'not a video'))
        experience = {**settings.EXPERIENCE,
                      'MEDIA_MAX_FILE_SIZE_MB': 1}
        with override_settings(EXPERIENCE=experience), self.assertRaises(DomainError):
            service.change(self.request, self.product.pk, 1, uuid4(), 'UPLOAD',
                           uploaded=SimpleUploadedFile('large.png', b'x' * (1024 * 1024 + 1)))
        self.assertFalse(ProductAsset.objects.exists())
        self.assertFalse(list(Path(self.temporary.name).rglob('*.bin')))

    def test_product_lifetime_has_no_fourteen_day_expiry(self):
        from datetime import timedelta
        from django.utils import timezone
        result, _ = self.upload()
        ProductAsset.objects.update(created_at=timezone.now() - timedelta(days=40))
        self.assertEqual(service.prune()['purged'], 0)
        self.assertTrue(ProductAssetReference.objects.filter(asset_id=result['id']).exists())

    def test_media_and_closure_migrations_guard_reverse_history(self):
        import importlib
        from django.apps import apps
        from django.db import connection
        self.upload()
        guard = importlib.import_module('apps.catalog.migrations.0007_product_media_lifecycle')
        with self.assertRaises(RuntimeError):
            guard.keep_history(apps, SimpleNamespace(connection=connection))
        closure.request_closure(self.request, self.store.pk, 0, uuid4(), 'Permanently close this shop.', True)
        guard = importlib.import_module('apps.stores.migrations.0006_product_media_lifecycle')
        with self.assertRaises(RuntimeError):
            guard.keep_history(apps, SimpleNamespace(connection=connection))

    def test_owner_cannot_attach_another_owners_file_or_edit_published_product_without_approval(self):
        result, _ = self.upload()
        foreign_store = Store.objects.create(owner=self.other, name='Foreign Store', slug='foreign-store')
        foreign_product = ManagedProduct.objects.create(
            store=foreign_store, name='foreign', slug='foreign', sku='foreign', price=100,
            product_type_id='type', sync_status='READY', created_by=self.other, updated_by=self.other,
        )
        with self.assertRaises(DomainError) as forbidden:
            service.change(self.foreign, foreign_product.pk, 1, uuid4(), 'ATTACH', asset_id=result['id'])
        self.assertEqual(forbidden.exception.code, ErrorCode.NOT_FOUND)
        self.product.desired_published = True
        self.product.save(update_fields=['desired_published'])
        from copy import deepcopy
        from django.conf import settings
        policy = deepcopy(settings.POLICY)
        policy['products']['seller_publication'] = 'APPROVAL_REQUIRED'
        with override_settings(POLICY=policy), self.assertRaises(DomainError) as conflict:
            self.upload()
        self.assertEqual(conflict.exception.code, ErrorCode.CONFLICT)

    def test_concurrent_same_nonce_creates_one_file_and_reference(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connection, close_old_connections
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL row locking required.')
        barrier = Barrier(2)
        reference = uuid4()

        def upload():
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                return service.change(self.request, self.product.pk, 1, reference,
                                      'UPLOAD', uploaded=self.image(), alt='Concurrent')
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: upload(), range(2)))
        self.assertEqual(results[0][0]['id'], results[1][0]['id'])
        self.assertEqual(sorted(result[1] for result in results), [False, True])
        self.assertEqual(ProductAsset.objects.count(), 1)
        self.assertEqual(ProductAssetReference.objects.count(), 1)

    def test_attach_races_cleanup_without_creating_a_reference_to_a_missing_file(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier
        from django.db import connection, close_old_connections
        if connection.vendor != 'postgresql':
            self.skipTest('PostgreSQL row locking required.')
        result, _ = self.upload()
        service.change(self.request, self.product.pk, 2, uuid4(), 'REMOVE', asset_id=result['id'])
        barrier = Barrier(2)

        def compete(operation):
            close_old_connections()
            try:
                barrier.wait(timeout=10)
                if operation == 'ATTACH':
                    try:
                        service.change(self.request, self.second.pk, 1, uuid4(), 'ATTACH', asset_id=result['id'])
                    except DomainError as error:
                        self.assertEqual(error.code, ErrorCode.NOT_FOUND)
                else:
                    service.prune()
            finally:
                close_old_connections()
        with ThreadPoolExecutor(max_workers=2) as executor:
            list(executor.map(compete, ['ATTACH', 'PRUNE']))
        asset = ProductAsset.objects.get(pk=result['id'])
        if asset.references.exists():
            self.assertIsNone(asset.purged_at)
            self.assertTrue(service.path_for(asset.storage_key).exists())
        else:
            self.assertIsNotNone(asset.purged_at)

    def test_closing_one_store_preserves_file_shared_with_another_store(self):
        from django.contrib.auth.models import Permission
        result, _ = self.upload()
        admin = User.objects.create_user('asset_admin', 'admin@example.test', 'test-secret',
                                         role='ADMIN', display_name='Admin')
        admin.user_permissions.add(Permission.objects.get(
            content_type__app_label='catalog', codename='manage_all_products'))
        foreign_store = Store.objects.create(owner=self.other, name='Other shop', slug='other-shop')
        foreign_product = ManagedProduct.objects.create(
            store=foreign_store, name='Other product', slug='other-product', sku='other-product',
            product_type_id='type', price=100, sync_status='READY',
            created_by=self.other, updated_by=self.other)
        service.change(SimpleNamespace(user=admin), foreign_product.pk, 1, uuid4(),
                       'ATTACH', asset_id=result['id'])
        closure.request_closure(self.request, self.store.pk, 0, uuid4(), 'Close only this shop permanently.', True)
        with patch('apps.catalog.management.delete_upstream'):
            self.assertEqual(closure.process()['closed'], 1)
        self.assertEqual(service.prune()['purged'], 0)
        self.assertTrue(ProductAssetReference.objects.filter(product=foreign_product).exists())
        self.assertTrue(service.path_for(ProductAsset.objects.get().storage_key).exists())

    def test_admin_closure_requires_dedicated_permission_and_http_confirmation(self):
        from django.contrib.auth.models import Permission
        admin = User.objects.create_user('close_admin', 'closer@example.test', 'test-secret',
                                         role='ADMIN', display_name='Closer')
        request = SimpleNamespace(user=admin)
        with self.assertRaises(DomainError):
            closure.request_closure(request, self.store.pk, 0, uuid4(), 'Close permanently by operator.', True)
        admin.user_permissions.add(Permission.objects.get(
            content_type__app_label='stores', codename='close_store'))
        client = Client(enforce_csrf_checks=True)
        client.force_login(admin)
        values = dict(expectedRevision=0, clientReference=str(uuid4()),
                      reason='Close permanently by operator.', confirmed=True)
        url = f'/api/stores/{self.store.pk}/closure/'
        self.assertEqual(client.post(url, values, content_type='application/json').status_code, 403)
        csrf = client.get('/auth/csrf/').json()['csrfToken']
        response = client.post(url, values, content_type='application/json', HTTP_X_CSRFTOKEN=csrf)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['closure']['state'], 'CLOSING')
        client.force_login(self.other)
        self.assertEqual(client.get(url).status_code, 404)

    def test_management_command_verifies_bytes_and_rejects_same_size_corruption(self):
        from django.core.management import call_command, CommandError
        from io import StringIO
        self.upload()
        asset = ProductAsset.objects.get()
        call_command('verify_product_media', stdout=StringIO())
        path = service.path_for(asset.storage_key)
        original = path.read_bytes()
        path.write_bytes(b'x' * len(original))
        with self.assertRaises(CommandError):
            call_command('verify_product_media', stdout=StringIO())
        path.write_bytes(original)
        call_command('verify_product_media', stdout=StringIO())
        call_command('maintain_product_media', stdout=StringIO())
        self.assertTrue(path.exists())

    def test_failed_cleanup_batch_does_not_starve_newer_unreferenced_files(self):
        assets = []
        for _ in range(51):
            assets.append(ProductAsset.objects.create(
                owner=self.seller, storage_key='uploads/products/' + uuid4().hex + '.bin',
                content_type='image/jpeg', size=1, width=1, height=1, digest='0' * 64))
        blocked = {asset.storage_key.rsplit('/', 1)[1] for asset in assets[:50]}
        original_unlink = Path.unlink

        def unlink(path, **values):
            if path.name in blocked:
                raise OSError('fixture')
            return original_unlink(path, **values)
        with patch.object(Path, 'unlink', unlink):
            self.assertEqual(service.prune()['failed'], 50)
            self.assertEqual(service.prune()['purged'], 1)
        assets[-1].refresh_from_db()
        self.assertIsNotNone(assets[-1].purged_at)

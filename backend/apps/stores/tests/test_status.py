# SPDX-License-Identifier: AGPL-3.0-only
"""Independent availability/moderation, canonical retry, legacy audit and private status histories."""
import copy
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema
from apps.stores import status as s, browsing
from apps.stores.models import Store, StoreStatusEvent as Event


class StoreStatusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('status_owner', 'owner@example.test', None, display_name='Owner', role='SELLER')
        cls.other = User.objects.create_user('status_other', 'other@example.test', None, display_name='Other', role='SELLER')
        cls.admin = User.objects.create_user('status_admin', 'admin@example.test', None, display_name='Admin', role='ADMIN')
        cls.legacy_admin = User.objects.create_user('status_legacy', 'legacy@example.test', None, display_name='Legacy Admin', role='ADMIN')
        cls.basic = User.objects.create_user('status_basic', 'basic@example.test', None, display_name='Basic Admin', role='ADMIN')
        cls.permission = Permission.objects.get(content_type__app_label='stores', codename='manage_store_status')
        cls.catalog_permission = Permission.objects.get(content_type__app_label='catalog', codename='manage_all_products')
        cls.admin.user_permissions.add(cls.permission)
        cls.legacy_admin.user_permissions.add(cls.catalog_permission)
        cls.store = Store.objects.create(owner=cls.owner, name='Cards', slug='status-cards')
        cls.other_store = Store.objects.create(owner=cls.other, name='Other Cards', slug='status-other')

    def setUp(self):
        self.enterContext(self.settings(POLICY=copy.deepcopy(settings.POLICY)))
        settings.POLICY['stores']['status_updates_enabled'] = True

    def req(self, user=None):
        return SimpleNamespace(user=user or self.owner)

    def owner_change(self, **changes):
        values = dict(value=False, expected_revision=0, client_reference=uuid.uuid4()); values.update(changes)
        return s.change(self.req(), **values)

    def admin_change(self, user=None, **changes):
        values = dict(value=True, expected_revision=0, client_reference=uuid.uuid4(), store_id=self.store.pk, reason='POLICY_VIOLATION'); values.update(changes)
        return s.change(self.req(user or self.admin), **values)

    def error(self, code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught: operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def api(self, user, query, variables=None):
        self.client.force_login(user)
        return self.client.post('/graphql/', dict(query=query, variables=variables or {}), content_type='application/json').json()

    def test_owner_pause_is_versioned_and_admin_reinstatement_never_reopens_paused_store(self):
        value, changed = self.owner_change(); self.assertTrue(changed); self.assertFalse(value['active']); self.assertEqual(value['revision'], 1)
        self.admin_change(expected_revision=1)
        value, _ = self.admin_change(value=False, expected_revision=2, reason='APPEAL_ACCEPTED')
        self.assertFalse(value['active']); self.assertFalse(value['suspended']); self.assertFalse(value['locally_available'])
        self.assertEqual(value['revision'], 3); self.assertEqual(Event.objects.count(), 3)

    def test_owner_can_pause_suspended_store_but_cannot_resume_or_remove_suspension(self):
        self.admin_change()
        self.owner_change(expected_revision=1)
        self.error(ErrorCode.AUTH_FORBIDDEN, self.owner_change, value=True, expected_revision=2)
        self.store.refresh_from_db(); self.assertFalse(self.store.is_active); self.assertTrue(self.store.is_suspended)

    def test_shared_status_revision_rejects_stale_owner_or_admin_update(self):
        self.owner_change(); self.error(ErrorCode.CONFLICT, self.admin_change)
        self.admin_change(expected_revision=1)
        self.error(ErrorCode.CONFLICT, self.owner_change, value=True, expected_revision=1)
        self.assertEqual(Event.objects.count(), 2)

    def test_nonce_replay_returns_current_state_without_reapplying_old_pause(self):
        nonce = uuid.uuid4(); self.owner_change(client_reference=nonce)
        self.owner_change(value=True, expected_revision=1)
        current, changed = self.owner_change(client_reference=nonce)
        self.assertFalse(changed); self.assertTrue(current['active']); self.assertEqual(current['revision'], 2)
        self.error(ErrorCode.CONFLICT, self.owner_change, client_reference=nonce, value=True)
        self.assertEqual(RateBucket.objects.get().count, 2)

    def test_replay_after_intake_disabled_is_read_only_but_still_checks_current_permissions(self):
        nonce = uuid.uuid4(); self.owner_change(client_reference=nonce)
        settings.POLICY['stores']['status_updates_enabled'] = False
        self.assertFalse(self.owner_change(client_reference=nonce)[1])
        self.error(ErrorCode.FEATURE_DISABLED, self.owner_change, value=True, expected_revision=1)
        User.objects.filter(pk=self.owner.pk).update(role='CUSTOMER')
        self.error(ErrorCode.AUTH_FORBIDDEN, self.owner_change, client_reference=nonce)

    def test_admin_requires_dedicated_permission_legacy_permission_remains_explicitly_separate(self):
        for user in (self.basic, self.legacy_admin, self.owner):
            self.error(ErrorCode.AUTH_FORBIDDEN, self.admin_change, user=user)
        self.admin_change()
        self.error(ErrorCode.AUTH_FORBIDDEN, s.legacy_suspend, self.req(self.admin), self.store.pk, False)
        self.assertTrue(s.legacy_suspend(self.req(self.legacy_admin), self.store.pk, False))
        self.assertEqual(Event.objects.order_by('-id').first().source, 'LEGACY_ADMIN')

    def test_admin_cannot_moderate_own_store_with_either_permission(self):
        Store.objects.create(owner=self.admin, name='Admin Cards', slug='status-admin-cards')
        self.admin.user_permissions.add(self.catalog_permission)
        store = Store.objects.get(owner=self.admin)
        self.error(ErrorCode.AUTH_FORBIDDEN, self.admin_change, store_id=store.pk)
        self.error(ErrorCode.AUTH_FORBIDDEN, s.legacy_suspend, self.req(self.admin), store.pk, True)

    def test_legacy_profile_pause_is_audited_and_preserves_profile_patch_atomically(self):
        self.assertTrue(browsing.save_store(self.req(), {'is_active': False, 'description': 'Updated profile.'}))
        self.store.refresh_from_db(); self.assertEqual(self.store.description, 'Updated profile.')
        self.assertFalse(self.store.is_active); self.assertEqual(self.store.status_revision, 1)
        event = Event.objects.get(); self.assertEqual(event.source, 'LEGACY_PROFILE'); self.assertIsNone(event.client_reference)
        browsing.save_store(self.req(), {'is_active': False})
        self.assertEqual(Event.objects.count(), 1)

    def test_legacy_admin_lock_cannot_be_overwritten_by_later_owner_profile_save(self):
        s.legacy_suspend(self.req(self.legacy_admin), self.store.pk, True)
        self.error(ErrorCode.AUTH_FORBIDDEN, browsing.save_store, self.req(), {'description': 'Stale change.', 'is_active': True})
        self.store.refresh_from_db(); self.assertTrue(self.store.is_suspended); self.assertEqual(self.store.description, '')

    def test_profile_without_status_patch_preserves_revision_and_works_with_updates_disabled(self):
        self.owner_change(); settings.POLICY['stores']['status_updates_enabled'] = False
        browsing.save_store(self.req(), {'description': 'Profile only.'})
        self.store.refresh_from_db(); self.assertFalse(self.store.is_active); self.assertEqual(self.store.status_revision, 1)
        self.error(ErrorCode.FEATURE_DISABLED, browsing.save_store, self.req(), {'description': 'Must roll back.', 'is_active': True})
        self.store.refresh_from_db(); self.assertEqual(self.store.description, 'Profile only.')

    def test_new_store_initial_pause_records_real_transition_in_same_transaction(self):
        new_owner = User.objects.create_user('status_new', 'new@example.test', None, display_name='New Seller', role='SELLER')
        browsing.save_store(self.req(new_owner), {'name': 'New Cards', 'is_active': False})
        store = Store.objects.get(owner=new_owner)
        self.assertFalse(store.is_active); self.assertEqual(store.status_revision, 1)
        self.assertEqual(Event.objects.get(store=store).source, 'LEGACY_PROFILE')

    def test_owner_and_admin_audit_projections_are_private_and_scoped(self):
        self.owner_change(); self.admin_change(expected_revision=1)
        mine = s.history(self.req()); self.assertNotIn('actor_id', mine['events'][0])
        self.assertEqual(mine['status']['id'], self.store.pk)
        other = s.history(self.req(self.other)); self.assertEqual(other['events'], [])
        staff = s.history(self.req(self.admin), store_id=self.store.pk)
        self.assertEqual(staff['events'][0]['actor_id'], self.admin.pk)
        self.assertNotIn('digest', str(staff)); self.assertNotIn(self.owner.email, str(staff))

    def test_suspended_or_changed_role_owner_can_still_read_own_history(self):
        self.owner_change(); User.objects.filter(pk=self.owner.pk).update(role='CUSTOMER')
        self.assertEqual(s.history(self.req())['status']['revision'], 1)
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED, s.history, self.req())

    def test_validation_rejects_noop_stale_or_malformed_commands_without_spending_budget(self):
        for values in ({'value': None}, {'value': 1}, {'expected_revision': -1}, {'expected_revision': True}, {'client_reference': 'bad'}):
            self.error(ErrorCode.VALIDATION_INVALID, self.owner_change, **values)
        self.error(ErrorCode.CONFLICT, self.owner_change, value=True)
        self.error(ErrorCode.VALIDATION_INVALID, self.admin_change, reason='Free text reason')
        self.error(ErrorCode.VALIDATION_INVALID, self.admin_change, store_id='https://example.test/store')
        self.error(ErrorCode.AUTH_REQUIRED, s.change, self.req(AnonymousUser()), False, 0, uuid.uuid4())
        self.assertFalse(Event.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_current_role_and_activity_are_rechecked_under_actor_lock(self):
        User.objects.filter(pk=self.owner.pk).update(role='CUSTOMER')
        self.error(ErrorCode.AUTH_FORBIDDEN, browsing.save_store, self.req(), {'is_active': False})
        User.objects.filter(pk=self.admin.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED, self.admin_change)
        self.assertFalse(Event.objects.exists())

    def test_audit_failure_rolls_back_canonical_state_and_rate(self):
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError): self.owner_change()
        self.store.refresh_from_db(); self.assertTrue(self.store.is_active); self.assertEqual(self.store.status_revision, 0)
        self.assertFalse(RateBucket.objects.exists())

    def test_legacy_profile_audit_failure_rolls_back_name_and_state(self):
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError): browsing.save_store(self.req(), {'name': 'Must roll back', 'is_active': False})
        self.store.refresh_from_db(); self.assertEqual(self.store.name, 'Cards'); self.assertTrue(self.store.is_active)

    def test_legacy_and_canonical_paths_share_actor_budget(self):
        settings.POLICY['stores']['status_updates_per_window'] = 1
        browsing.save_store(self.req(), {'is_active': False})
        self.error(ErrorCode.RATE_LIMITED, self.owner_change, value=True, expected_revision=1)
        self.assertEqual(RateBucket.objects.get().count, 1); self.assertEqual(Event.objects.count(), 1)

    def test_history_retention_cleanup_leaves_status_and_stale_replay_guards(self):
        nonce = uuid.uuid4(); self.owner_change(client_reference=nonce)
        Event.objects.update(created_at=timezone.now()-timedelta(days=181))
        self.assertEqual(s.history(self.req())['events'], [])
        self.error(ErrorCode.CONFLICT, self.owner_change, client_reference=nonce)
        settings.POLICY['stores']['status_updates_enabled'] = False
        self.assertEqual(s.prune(), 1); self.store.refresh_from_db(); self.assertFalse(self.store.is_active)
        settings.POLICY['stores']['status_updates_enabled'] = True
        self.error(ErrorCode.CONFLICT, self.owner_change, client_reference=nonce)

    def test_history_pagination_and_invalid_page_bounds(self):
        self.owner_change(); self.owner_change(value=True, expected_revision=1)
        head = s.history(self.req(), first=1); self.assertTrue(head['has_next_page']); self.assertEqual(head['events'][0]['revision'], 2)
        tail = s.history(self.req(), first=1, before_id=head['end_id']); self.assertEqual(tail['events'][0]['revision'], 1)
        self.error(ErrorCode.VALIDATION_INVALID, s.history, self.req(), first=0)

    def test_graphql_owner_admin_history_privacy_and_public_policy(self):
        query = 'mutation($n:UUID!){setMyStoreAvailability(active:false,expectedRevision:0,clientReference:$n){ok status{id active suspended revision locallyAvailable} errors{code}}}'
        result = self.api(self.owner, query, {'n': str(uuid.uuid4())})
        self.assertNotIn('errors', result); self.assertTrue(result['data']['setMyStoreAvailability']['ok'])
        query = 'mutation($id:ID!,$n:UUID!){setStoreModerationStatus(storeId:$id,suspended:true,reason:"POLICY_VIOLATION",expectedRevision:1,clientReference:$n){ok status{revision active suspended} errors{code}}}'
        result = self.api(self.admin, query, dict(id=self.store.pk, n=str(uuid.uuid4())))
        self.assertTrue(result['data']['setStoreModerationStatus']['ok'])
        self.assertIn('errors', self.api(self.owner, '{myStoreStatusHistory{events{actorId}}}'))
        result = self.api(self.admin, '{adminStoreStatusHistory(storeId:"%s"){events{actorId source revision}}}' % self.store.pk)
        self.assertEqual(result['data']['adminStoreStatusHistory']['events'][0]['actorId'], str(self.admin.pk))
        config = schema.execute('{publicConfig{storeStatus{updatesEnabled retentionDays updatesPerWindow windowSeconds}}}')
        self.assertIsNone(config.errors); self.assertTrue(config.data['publicConfig']['storeStatus']['updatesEnabled'])
        self.assertIn('errors', self.api(self.owner, 'mutation{setMyStoreAvailability(active:true,expectedRevision:2,clientReference:"%s",storeId:"%s"){ok}}' % (uuid.uuid4(), self.other_store.pk)))
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/', {'query': '{myStore{id}}'}, content_type='application/json').status_code, 403)

    def test_status_does_not_modify_logo_profile_catalog_or_call_external_services(self):
        before = Store.objects.values().get(pk=self.store.pk)
        with patch('apps.catalog.schema.saleor_query', side_effect=AssertionError('Unexpected native call')):
            self.owner_change(); s.history(self.req())
        after = Store.objects.values().get(pk=self.store.pk)
        for field in before.keys() - {'is_active','status_revision','updated_at'}: self.assertEqual(before[field], after[field])

    def test_policy_bounds_are_strict(self):
        import os
        from django.core.exceptions import ImproperlyConfigured
        from apps.core.policy import load_policy
        for key, value in (('UPDATES_ENABLED','sometimes'), ('RETENTION_DAYS','3651'), ('UPDATES_PER_WINDOW','1001'), ('WINDOW_SECONDS','86401'), ('RETENTION_DAYS','0')):
            with patch.dict(os.environ, {'POLICY_STORES_STATUS_'+key: value}):
                with self.assertRaises(ImproperlyConfigured): load_policy()

    def test_database_rejects_duplicate_event_revision_nonce_or_noop(self):
        self.owner_change(); event = Event.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic(): Event.objects.filter(pk=event.pk).update(active=True)
        values = {field: getattr(event, field) for field in ('store','actor','client_reference','digest','source','previous_active','previous_suspended','active','suspended','reason','revision')}
        with self.assertRaises(IntegrityError), transaction.atomic(): Event.objects.create(**values)

# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise permissions, privacy, atomic moderation and actual session restoration."""
from copy import deepcopy
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from apps.accounts.models import User, AccountStatusEvent


class AccountAdministrationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user('operator', 'operator@example.test', 'Example-Password#2026', display_name='Operator', role='ADMIN')
        cls.buyer = User.objects.create_user('customer', 'customer@example.test', 'Example-Password#2026', display_name='Customer')
        cls.seller = User.objects.create_user('seller', 'seller@example.test', 'Example-Password#2026', display_name='Seller', role='SELLER')
        cls.admin.user_permissions.add(*Permission.objects.filter(codename__in=['view_platform_accounts', 'manage_account_status'], content_type__app_label='accounts'))

    def setUp(self):
        self.client.force_login(self.admin)

    def call(self, query, variables=None, client=None):
        return (client or self.client).post('/graphql/', {'query': query, 'variables': variables or {}}, content_type='application/json').json()

    def change(self, active=False, revision=0, target=None, reason='SECURITY_REVIEW'):
        result = self.call('mutation($id:ID!,$a:Boolean!,$r:Int!,$reason:String!){setAccountActive(id:$id,active:$a,expectedRevision:$r,reason:$reason){ok changed account{id isActive revision email} errors{code field}}}',
                           {'id': str(target or self.buyer.pk), 'a': active, 'r': revision, 'reason': reason})
        return result['data']['setAccountActive']

    def test_contact_permission_is_separate_and_list_is_always_masked(self):
        query = '{adminAccount(id:"%s"){email phoneNumber contactsVisible revision}}' % self.buyer.pk
        result = self.call(query)['data']['adminAccount']
        self.assertIsNone(result['email'])
        self.assertFalse(result['contactsVisible'])
        self.admin.user_permissions.add(Permission.objects.get(codename='view_account_contacts', content_type__app_label='accounts'))
        self.assertEqual(self.call(query)['data']['adminAccount']['email'], 'customer@example.test')
        page = self.call('{adminAccounts(first:10){accounts{email contactsVisible}}}')['data']['adminAccounts']
        self.assertTrue(all(a['email'] is None and not a['contactsVisible'] for a in page['accounts']))

    def test_role_staff_flag_and_standard_permissions_do_not_grant_access(self):
        self.admin.user_permissions.clear()
        self.admin.user_permissions.add(Permission.objects.get(codename='view_user', content_type__app_label='accounts'))
        result = self.call('{adminAccounts{hasNextPage}}')
        self.assertEqual(result['errors'][0]['extensions']['code'], 'AUTH_FORBIDDEN')
        self.client.force_login(self.buyer)
        self.buyer.user_permissions.add(Permission.objects.get(codename='view_platform_accounts', content_type__app_label='accounts'))
        self.assertEqual(self.call('{adminAccounts{hasNextPage}}')['errors'][0]['extensions']['code'], 'AUTH_FORBIDDEN')
        self.assertFalse(self.change()['ok'])
        self.assertEqual(AccountStatusEvent.objects.count(), 0)

    def test_anonymous_and_disabled_feature_fail_before_read(self):
        self.client.logout()
        self.assertEqual(self.call('{adminAccounts{hasNextPage}}')['errors'][0]['extensions']['code'], 'AUTH_REQUIRED')
        self.client.force_login(self.admin)
        policy = deepcopy(settings.POLICY)
        policy['account_admin']['enabled'] = False
        with self.settings(POLICY=policy):
            self.assertEqual(self.call('{adminAccounts{hasNextPage}}')['errors'][0]['extensions']['code'], 'FEATURE_DISABLED')
            self.assertEqual(self.change()['errors'][0]['code'], 'FEATURE_DISABLED')

    def test_lookup_search_filters_pagination_and_invalid_ids(self):
        result = self.call('{adminAccounts(first:1,role:"CUSTOMER",search:"Customer",active:true){accounts{id} hasNextPage endId}}')['data']['adminAccounts']
        self.assertEqual(result['accounts'], [{'id': str(self.buyer.pk)}])
        self.assertFalse(result['hasNextPage'])
        first = self.call('{adminAccounts(first:1){accounts{id} hasNextPage endId}}')['data']['adminAccounts']
        second = self.call('{adminAccounts(first:1,afterId:"%s"){accounts{id}}}' % first['endId'])['data']['adminAccounts']
        self.assertNotEqual(first['accounts'], second['accounts'])
        for arguments in ('first:0', 'afterId:"bad"', 'role:"ROOT"'):
            result = self.call('{adminAccounts(%s){hasNextPage}}' % arguments)
            self.assertEqual(result['errors'][0]['extensions']['code'], 'VALIDATION_INVALID')
        self.assertEqual(self.call('{adminAccount(id:"999999"){id}}')['errors'][0]['extensions']['code'], 'NOT_FOUND')

    def test_status_transition_revision_noop_and_audit(self):
        result = self.change()
        self.assertTrue(result['ok'])
        self.assertTrue(result['changed'])
        self.assertEqual(result['account']['revision'], 1)
        self.assertEqual(self.change(revision=0)['errors'][0]['code'], 'CONFLICT')
        noop = self.change(revision=1)
        self.assertTrue(noop['ok'])
        self.assertFalse(noop['changed'])
        self.assertEqual(AccountStatusEvent.objects.count(), 1)
        self.assertTrue(self.change(active=True, revision=1)['ok'])
        page = self.call('{accountStatusHistory(userId:"%s",first:1){events{id actorId targetId previousActive active revision reason} hasNextPage endId}}' % self.buyer.pk)['data']['accountStatusHistory']
        self.assertTrue(page['hasNextPage'])
        self.assertEqual(page['events'][0]['revision'], 2)
        self.assertEqual(page['events'][0]['actorId'], str(self.admin.pk))
        next_page = self.call('{accountStatusHistory(userId:"%s",beforeId:"%s"){events{revision}}}' % (self.buyer.pk, page['endId']))['data']['accountStatusHistory']
        self.assertEqual(next_page['events'], [{'revision': 1}])

    def test_old_sessions_remain_revoked_even_after_unlock_before_next_request(self):
        old_browser = Client()
        old_browser.force_login(self.buyer)
        self.assertIsNotNone(self.call('{me{id}}', client=old_browser)['data']['me'])
        self.assertTrue(self.change()['ok'])
        # Do not send an old-browser request while the account is inactive.
        self.assertTrue(self.change(active=True, revision=1)['ok'])
        self.assertIsNone(self.call('{me{id}}', client=old_browser)['data']['me'])
        self.buyer.refresh_from_db()
        new_browser = Client()
        self.assertTrue(new_browser.login(username='customer', password='Example-Password#2026'))
        self.assertIsNotNone(self.call('{me{id}}', client=new_browser)['data']['me'])

    def test_suspended_user_cannot_login_and_other_sessions_are_unchanged(self):
        other = Client()
        other.force_login(self.seller)
        self.change()
        self.assertFalse(Client().login(username='customer', password='Example-Password#2026'))
        self.assertIsNotNone(self.call('{me{id}}', client=other)['data']['me'])

    def test_admin_staff_and_self_are_protected(self):
        self.assertEqual(self.change(target=self.admin.pk)['errors'][0]['code'], 'ACCOUNT_PROTECTED')
        for field in ('is_staff', 'is_superuser', 'is_local_admin'):
            User.objects.filter(pk=self.buyer.pk).update(**{field: True})
            self.assertEqual(self.change()['errors'][0]['code'], 'ACCOUNT_PROTECTED')
            User.objects.filter(pk=self.buyer.pk).update(**{field: False})
        User.objects.filter(pk=self.buyer.pk).update(role='ADMIN')
        self.assertEqual(self.change()['errors'][0]['code'], 'ACCOUNT_PROTECTED')
        self.assertEqual(AccountStatusEvent.objects.count(), 0)

    def test_bad_reason_and_failed_audit_leave_no_status_side_effect(self):
        self.assertEqual(self.change(reason='anything')['errors'][0]['code'], 'VALIDATION_INVALID')
        with patch('apps.accounts.administration.AccountStatusEvent.objects.create', side_effect=RuntimeError('private')):
            result = self.call('mutation{setAccountActive(id:"%s",active:false,expectedRevision:0,reason:"SECURITY_REVIEW"){ok}}' % self.buyer.pk)
        self.assertEqual(result['errors'][0]['extensions']['code'], 'INTERNAL_ERROR')
        self.buyer.refresh_from_db()
        self.assertTrue(self.buyer.is_active)
        self.assertEqual(self.buyer.session_version, 0)
        self.assertEqual(AccountStatusEvent.objects.count(), 0)

    def test_status_history_retention_hides_and_deletes_expired_events(self):
        from datetime import timedelta
        from django.utils import timezone
        from apps.core.tasks import prune_account_status_history
        self.change()
        AccountStatusEvent.objects.update(created_at=timezone.now() - timedelta(days=366))
        result = self.call('{accountStatusHistory(userId:"%s"){events{id}}}' % self.buyer.pk)
        self.assertEqual(result['data']['accountStatusHistory']['events'], [])
        self.assertEqual(prune_account_status_history.run(), 1)
        self.assertEqual(AccountStatusEvent.objects.count(), 0)
        self.buyer.refresh_from_db()
        self.assertFalse(self.buyer.is_active)
        self.assertEqual(self.buyer.session_version, 1)

    def test_session_hash_preserves_existing_users_and_supports_secret_fallback(self):
        from django.contrib.auth.base_user import AbstractBaseUser
        self.assertEqual(self.buyer.get_session_auth_hash(), AbstractBaseUser._get_session_auth_hash(self.buyer))
        self.change()
        self.buyer.refresh_from_db()
        with self.settings(SECRET_KEY='old-test-secret'):
            old_hash = self.buyer.get_session_auth_hash()
        with self.settings(SECRET_KEY='new-test-secret', SECRET_KEY_FALLBACKS=['old-test-secret']):
            self.assertNotEqual(self.buyer.get_session_auth_hash(), old_hash)
            self.assertIn(old_hash, list(self.buyer.get_session_auth_fallback_hash()))

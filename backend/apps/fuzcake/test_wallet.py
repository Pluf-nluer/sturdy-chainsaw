# SPDX-License-Identifier: AGPL-3.0-only
"""Owner scope, draft recovery, immutable receipts and atomic credit regressions."""
import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from types import SimpleNamespace
from unittest import skipUnless
from unittest.mock import patch

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError, connection, connections, transaction
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase, override_settings

from apps.accounts.models import User
from config.experience import load_experience
from . import wallet as service
from .models import Persona, Wallet, WalletEntry, WalletTopup


def configuration(**changes):
    return {**settings.EXPERIENCE, 'FUZCAKE_WALLET_TOPUP_ENABLED': True,
            'FUZCAKE_WALLET_TOPUP_MAX_AMOUNT': 50000000, 'FUZCAKE_WALLET_TOPUPS_PER_HOUR': 60, **changes}


@override_settings(FUZCAKE_ENABLED=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class WalletTests(TestCase):
    def setUp(self):
        self.configuration = override_settings(EXPERIENCE=configuration())
        self.configuration.enable(); self.addCleanup(self.configuration.disable)
        self.user = User.objects.create_user('wallet_owner', 'john.atkinson@fuzcake.set', 'Wallet-password-537!', display_name='John Atkinson')
        self.other = User.objects.create_user('wallet_other', 'alex.bennett@fuzcake.set', 'Wallet-password-629!', display_name='Alex Bennett')
        for index, user in enumerate((self.user, self.other), 1):
            Persona.objects.create(user=user, index=index)
            row = Wallet.objects.create(user=user, balance=10000000, held_balance=1250000)
            WalletEntry.objects.create(wallet=row, reference='opening-credit', amount=row.balance)
        self.wallet = self.user.wallet
        self.client.force_login(self.user)
        self.base = '/api/fuzcake/wallet/'
        self.values = {'clientReference': str(uuid.uuid4()), 'amount': '250000', 'sourceId': 'treasurarity-bank-source', 'walletScope':service.wallet_scope(self.wallet)}

    def post(self, path, values, client=None):
        return (client or self.client).post(path, json.dumps(values), content_type='application/json')

    def prepare(self, **changes):
        return self.post(self.base+'topups/', {**self.values, **changes})

    def act(self, action='confirm', reference=None):
        return self.post(self.base+'topups/'+(reference or self.values['clientReference'])+'/', {'action': action, 'walletScope':self.values['walletScope']})

    def test_review_does_not_credit_and_confirmation_is_exactly_once_with_holds_preserved(self):
        draft = self.prepare().json()
        self.assertEqual(draft['topup']['state'], 'DRAFT')
        self.wallet.refresh_from_db(); self.assertEqual(self.wallet.balance, 10000000)
        self.assertEqual(WalletEntry.objects.filter(wallet=self.wallet).count(), 1)
        self.assertEqual(draft['wallet']['pendingTopup']['reference'], self.values['clientReference'])
        result = self.act().json()
        self.assertEqual(result['topup']['state'], 'COMPLETED')
        self.assertEqual(result['topup']['balanceAfter'], '10250000')
        self.assertEqual(result['wallet']['availableBalance'], '9000000')
        self.assertEqual(result['wallet']['heldBalance'], '1250000')
        self.assertIsNone(result['wallet']['pendingTopup'])
        self.assertEqual(self.act().json()['topup'], result['topup'])
        self.assertEqual(self.prepare().json()['topup'], result['topup'])
        self.assertEqual(self.act('cancel').status_code, 409)
        self.assertEqual(WalletEntry.objects.filter(wallet=self.wallet).count(), 2)
        detail = self.client.get(self.base+'topups/'+self.values['clientReference']+'/').json()
        self.assertEqual(detail['topup'], result['topup'])
        history = self.client.get(self.base).json()['transactions'][0]
        self.assertEqual(history['topup'], result['topup'])
        self.assertEqual(history['kind'], 'TOPUP')
        self.assertIn('private', self.client.get(self.base)['Cache-Control'])

    def test_cancel_is_terminal_and_blocks_late_confirmation_and_new_drafts_until_resolved(self):
        self.prepare()
        self.assertEqual(self.prepare(clientReference=str(uuid.uuid4())).status_code, 409)
        self.assertEqual(self.act('cancel').json()['topup']['state'], 'CANCELLED')
        self.assertEqual(self.act('cancel').status_code, 200)
        self.assertEqual(self.act('confirm').status_code, 409)
        self.assertEqual(self.prepare(clientReference=str(uuid.uuid4())).json()['topup']['state'], 'DRAFT')
        self.wallet.refresh_from_db(); self.assertEqual(self.wallet.balance, 10000000)

    def test_source_holder_is_current_owner_and_receipt_is_immutable(self):
        response = self.client.get(self.base+'sources/').json()
        self.assertEqual(len(response['items']), 7)
        self.assertEqual({s['holder'] for s in response['items']}, {'John Atkinson'})
        self.assertEqual({s['kind'] for s in response['items']}, {'bank-card', 'wallet'})
        self.assertNotIn('fictional_holder', str(response))
        self.prepare()
        User.objects.filter(pk=self.user.pk).update(display_name='John A.')
        self.assertEqual(self.client.get(self.base+'sources/').json()['items'][0]['holder'], 'John A.')
        result = self.act().json()['topup']
        self.assertEqual(result['source']['holder'], 'John Atkinson')
        self.assertNotIn('brand', result['source'])
        self.assertEqual(self.prepare(amount='300000').status_code, 409)
        self.assertEqual(self.prepare(sourceId='limy-source').status_code, 409)

    def test_sources_and_wallet_are_owner_bound_for_all_inherited_roles(self):
        for role in ('CUSTOMER', 'SELLER', 'ADMIN'):
            User.objects.filter(pk=self.user.pk).update(role=role)
            self.assertEqual(self.client.get(self.base).status_code, 200)
            self.assertEqual(self.client.get(self.base+'sources/').status_code, 200)
        self.prepare()
        other = Client(); other.force_login(self.other)
        foreign = other.get(self.base+'topups/'+self.values['clientReference']+'/')
        self.assertEqual(foreign.status_code, 404)
        self.assertEqual(self.post(self.base+'topups/'+self.values['clientReference']+'/', {'action': 'confirm', 'walletScope':service.wallet_scope(self.other.wallet)}, other).status_code, 404)
        self.assertEqual(self.prepare(user=self.other.pk).status_code, 400)
        self.assertEqual(self.client.get(self.base+f'?user={self.other.pk}').json()['pendingTopup']['reference'], self.values['clientReference'])
        self.assertEqual(self.other.wallet.balance, 10000000)

    def test_profile_switch_feature_switch_and_inactive_identity_do_not_credit(self):
        self.prepare()
        with override_settings(EXPERIENCE=configuration(FUZCAKE_WALLET_TOPUP_ENABLED=False)):
            self.assertFalse(self.client.get(self.base).json()['topupEnabled'])
            self.assertEqual(self.act().status_code, 403)
            self.assertEqual(self.client.get(self.base+'sources/').status_code, 403)
            self.assertEqual(self.act('cancel').status_code, 200)
            self.assertEqual(self.prepare(clientReference=str(uuid.uuid4())).status_code, 403)
        with override_settings(FUZCAKE_ENABLED=False):
            self.assertEqual(self.client.get(self.base).status_code, 404)
            self.assertEqual(self.client.get(self.base+'sources/').status_code, 404)
            self.assertEqual(self.prepare().status_code, 404)
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.assertEqual(self.prepare().status_code, 401)
        self.wallet.refresh_from_db(); self.assertEqual(self.wallet.balance, 10000000)

    def test_amounts_currency_owner_selectors_and_unknown_actions_are_rejected(self):
        for amount in ('0', '-1', 'NaN', 'Infinity', '1.5', '1e6', '', '01', ' 1', '50000001', None, 100, True):
            with self.subTest(amount=amount):
                self.assertEqual(self.prepare(amount=amount).status_code, 400)
        for change in ({'currency':'USD'}, {'sourceId':'unknown-source'}, {'clientReference':'wrong'}):
            self.assertEqual(self.prepare(**change).status_code, 400)
        self.assertEqual(WalletTopup.objects.count(), 0)
        self.prepare()
        for action in (None, 'charge', '', 1):
            self.assertEqual(self.act(action).status_code, 400)
        self.assertEqual(self.client.get(self.base+'?before=NaN').status_code, 400)

    def test_changed_limits_and_capacity_do_not_partly_credit(self):
        self.prepare()
        with override_settings(EXPERIENCE=configuration(FUZCAKE_WALLET_TOPUP_MAX_AMOUNT=100000)):
            self.assertEqual(self.act().status_code, 400)
        with patch('apps.fuzcake.wallet.CAPACITY', Decimal('10000000')):
            self.assertEqual(self.act().status_code, 400)
        self.assertEqual(WalletEntry.objects.filter(wallet=self.wallet).count(), 1)
        self.assertEqual(WalletTopup.objects.get().state, 'DRAFT')

    def test_credit_and_ledger_roll_back_if_receipt_write_fails(self):
        self.prepare()
        with patch.object(WalletTopup, 'save', side_effect=RuntimeError('Receipt write failed')):
            with self.assertRaises(RuntimeError):
                self.act()
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.balance, 10000000)
        self.assertEqual(WalletTopup.objects.get().state, 'DRAFT')
        self.assertEqual(WalletEntry.objects.filter(wallet=self.wallet).count(), 1)
        self.assertEqual(self.act().json()['topup']['state'], 'COMPLETED')

    def test_quota_counts_new_drafts_not_replays(self):
        with override_settings(EXPERIENCE=configuration(FUZCAKE_WALLET_TOPUPS_PER_HOUR=1)):
            self.assertEqual(self.prepare().status_code, 200)
            self.assertEqual(self.prepare().status_code, 200)
            self.act('cancel')
            self.assertEqual(self.prepare(clientReference=str(uuid.uuid4())).status_code, 429)

    def test_catalog_failure_does_not_hide_balance_or_an_existing_receipt(self):
        with patch('apps.fuzcake.wallet.load_catalog', side_effect=service.BrandCatalogError()):
            self.assertEqual(self.client.get(self.base).status_code, 200)
            self.assertEqual(self.client.get(self.base+'sources/').status_code, 503)
            self.assertEqual(self.prepare().status_code, 503)
        self.prepare()
        with patch('apps.fuzcake.wallet.load_catalog', side_effect=service.BrandCatalogError()):
            self.assertEqual(self.act().json()['topup']['state'], 'COMPLETED')
            self.assertEqual(self.prepare().json()['topup']['state'], 'COMPLETED')

    def test_history_paginates_without_other_wallet_rows(self):
        for index in range(55):
            WalletEntry.objects.create(wallet=self.wallet, reference=f'credit-{index}', amount=1)
        first = self.client.get(self.base).json()
        self.assertEqual(len(first['transactions']), 50)
        last = self.client.get(self.base+'?before='+str(first['nextBefore'])).json()
        self.assertEqual(len(last['transactions']), 6)
        self.assertIsNone(last['nextBefore'])
        self.assertFalse({t['reference'] for t in first['transactions']} & {t['reference'] for t in last['transactions']})

    def test_database_rejects_reserved_credit_outside_total_balance(self):
        for held in (-1, 10000001):
            with self.subTest(held=held), self.assertRaises(IntegrityError), transaction.atomic():
                Wallet.objects.filter(pk=self.wallet.pk).update(held_balance=held)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_balance, 1250000)

    def test_a_session_switch_cannot_prepare_or_confirm_for_a_different_wallet(self):
        self.prepare()
        self.client.force_login(self.other)
        for result in (self.prepare(clientReference=str(uuid.uuid4())), self.act()):
            self.assertEqual(result.status_code, 409)
            self.assertTrue(result.json()['error']['params']['walletChanged'])
        self.assertNotEqual(self.client.get(self.base).json()['ownerScope'], self.values['walletScope'])
        self.assertEqual(self.other.wallet.balance, 10000000)
        self.assertEqual(self.wallet.topups.get().state, 'DRAFT')
        self.assertFalse(self.other.wallet.topups.exists())

    def test_post_requires_csrf_and_guests_cannot_read_private_sources(self):
        guest = Client()
        self.assertEqual(guest.get(self.base).status_code, 401)
        self.assertEqual(guest.get(self.base+'sources/').status_code, 401)
        browser = Client(enforce_csrf_checks=True); browser.force_login(self.user)
        self.assertEqual(self.post(self.base+'topups/', self.values, browser).status_code, 403)
        token = browser.get('/auth/csrf/').json()['csrfToken']
        result = browser.post(self.base+'topups/', json.dumps(self.values), content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(WalletEntry.objects.filter(wallet=self.wallet).count(), 1)


class WalletConfigTests(SimpleTestCase):
    def test_defaults_and_invalid_operator_settings(self):
        self.assertFalse(load_experience({})['FUZCAKE_WALLET_TOPUP_ENABLED'])
        self.assertTrue(load_experience({'FUZCAKE_WALLET_TOPUP_ENABLED':'true'})['FUZCAKE_WALLET_TOPUP_ENABLED'])
        for values in ({'FUZCAKE_WALLET_TOPUP_ENABLED':'yes'}, {'FUZCAKE_WALLET_TOPUP_MAX_AMOUNT':'0'}, {'FUZCAKE_WALLET_TOPUPS_PER_HOUR':'NaN'}):
            with self.assertRaises(ImproperlyConfigured):
                load_experience(values)


@skipUnless(connection.vendor == 'postgresql', 'PostgreSQL row locks are required.')
@override_settings(FUZCAKE_ENABLED=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class WalletConcurrencyTests(TransactionTestCase):
    def test_concurrent_confirmations_create_one_credit(self):
        user = User.objects.create_user('concurrent_wallet', 'alex.bennett@fuzcake.set', display_name='Alex Bennett')
        Persona.objects.create(user=user, index=1)
        row = Wallet.objects.create(user=user, balance=10000000)
        values = {'clientReference':str(uuid.uuid4()), 'amount':'250000', 'sourceId':'limy-source', 'walletScope':service.wallet_scope(row)}
        with override_settings(EXPERIENCE=configuration()):
            service.prepare(SimpleNamespace(user=user), values)
            def confirm():
                try:
                    actor = User.objects.get(pk=user.pk)
                    return service.act(SimpleNamespace(user=actor), uuid.UUID(values['clientReference']), 'confirm', values['walletScope'])[0]
                finally:
                    connections.close_all()
            with ThreadPoolExecutor(max_workers=3) as pool:
                results = list(pool.map(lambda _: confirm(), range(3)))
        self.assertEqual(len({r['reference'] for r in results}), 1)
        self.assertTrue(all(r['state']=='COMPLETED' for r in results))
        row.refresh_from_db(); self.assertEqual(row.balance, Decimal('10250000'))
        self.assertEqual(row.entries.count(), 1)

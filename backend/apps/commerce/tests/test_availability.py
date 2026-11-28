# SPDX-License-Identifier: AGPL-3.0-only
"""Paused-store cart diagnostics, safe reductions and a common checkout/order marketplace gate."""
import copy
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.test import TestCase
from apps.accounts.models import User
from apps.catalog.models import ManagedProduct
from apps.stores.models import Store
from apps.core.errors import DomainError, ErrorCode
from apps.commerce import services as s, orders, checkout, availability
from apps.commerce.models import CartLink, OrderPlacement
from . import test_cart as cart_fixture, test_orders as order_fixture


class CartAvailabilityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user('availability_buyer', 'buyer@example.test', None, display_name='Buyer')
        cls.seller = User.objects.create_user('availability_seller', 'seller@example.test', None, display_name='Seller', role='SELLER')
        cls.store = Store.objects.create(owner=cls.seller, name='Cards', slug='availability-cards')
        cls.product = ManagedProduct.objects.create(store=cls.store, saleor_id='p1', variant_id='v1', name='Card',
            slug='availability-card', sku='AVAILABILITY-CARD', price=100, product_type_id='type',
            desired_published=True, sync_status='READY', created_by=cls.seller, updated_by=cls.seller)

    def req(self):
        return SimpleNamespace(user=self.buyer)

    def bind(self):
        return CartLink.objects.update_or_create(user=self.buyer, defaults={
            'checkout_id': 'private-checkout-capability', 'channel_slug': settings.SALEOR_CHANNEL})[0]

    def error(self, code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def pause(self):
        Store.objects.filter(pk=self.store.pk).update(is_active=False)

    def test_local_flag_is_true_for_available_managed_product_and_null_for_native_merchant(self):
        row = cart_fixture.snapshot()
        self.assertIs(s.public_cart(row)['lines'][0]['local_purchase_allowed'], True)
        ManagedProduct.objects.filter(pk=self.product.pk).delete()
        self.assertIsNone(s.public_cart(row)['lines'][0]['local_purchase_allowed'])

    def test_known_variant_in_paused_store_cannot_create_cart_or_leave_local_link(self):
        self.pause()
        with patch('apps.commerce.services.saleor_query') as remote:
            self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, s.set_cart_line, self.req(), 'v1', 1)
        remote.assert_not_called(); self.assertFalse(CartLink.objects.exists())

    def test_all_local_disabling_states_apply_to_cart_and_order_gate(self):
        for target, changes in (
            (Store.objects.filter(pk=self.store.pk), {'is_active': False}),
            (Store.objects.filter(pk=self.store.pk), {'is_suspended': True}),
            (User.objects.filter(pk=self.seller.pk), {'is_active': False}),
            (ManagedProduct.objects.filter(pk=self.product.pk), {'desired_published': False}),
            (ManagedProduct.objects.filter(pk=self.product.pk), {'sync_status': 'PENDING'})):
            target.update(**changes)
            self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, availability.ensure_variant_allowed, 'v1')
            self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, orders.managed_catalog_gate, cart_fixture.snapshot())
            self.assertFalse(s.public_cart(cart_fixture.snapshot())['lines'][0]['local_purchase_allowed'])
            Store.objects.filter(pk=self.store.pk).update(is_active=True, is_suspended=False)
            User.objects.filter(pk=self.seller.pk).update(is_active=True)
            ManagedProduct.objects.filter(pk=self.product.pk).update(desired_published=True, sync_status='READY')

    def test_existing_cart_warns_once_without_native_write_or_state_details(self):
        self.bind(); self.pause()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': cart_fixture.snapshot()}) as remote:
            cart, warnings = s.get_cart(self.req())
        self.assertEqual(remote.call_count, 1); self.assertTrue(remote.call_args.args[0].startswith('query'))
        self.assertFalse(cart['lines'][0]['local_purchase_allowed'])
        self.assertEqual(len(warnings), 1); self.assertEqual(warnings[0]['code'], 'CART_ITEMS_UNAVAILABLE')
        self.assertEqual(warnings[0]['params'], {'unavailableLineCount': 1}); self.assertEqual(warnings[0]['severity'], 'WARNING')
        self.assertNotIn('STORE_PAUSED', str(warnings)); self.assertNotIn(self.seller.email, str(warnings))

    def test_increase_is_blocked_after_fresh_native_cart_read(self):
        self.bind(); self.pause()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': cart_fixture.snapshot()}) as remote:
            self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, s.set_cart_line, self.req(), 'v1', 3)
        self.assertEqual(remote.call_count, 1)

    def test_existing_native_product_id_blocks_alias_variant_even_when_local_binding_changed(self):
        self.bind(); self.pause(); ManagedProduct.objects.filter(pk=self.product.pk).update(variant_id='different-native-variant')
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': cart_fixture.snapshot()}) as remote:
            self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, s.set_cart_line, self.req(), 'v1', 3)
        self.assertEqual(remote.call_count, 1)

    def test_decrease_keeps_absolute_quantity_and_warning(self):
        self.bind(); self.pause()
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': cart_fixture.snapshot()},
                {'checkoutLinesUpdate': {'checkout': cart_fixture.snapshot(1), 'errors': []}}]) as remote:
            cart, warnings = s.set_cart_line(self.req(), 'v1', 1)
        self.assertEqual(cart['lines'][0]['quantity'], 1); self.assertEqual(warnings[0]['code'], 'CART_ITEMS_UNAVAILABLE')
        self.assertEqual(remote.call_args.args[1]['lines'], [{'lineId': 'private-line-id', 'quantity': 1}])

    def test_removal_is_allowed_and_clears_warning_when_last_blocked_line_removed(self):
        self.bind(); self.pause(); empty = cart_fixture.snapshot(); empty['lines'] = []
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': cart_fixture.snapshot()},
                {'checkoutLinesDelete': {'checkout': empty, 'errors': []}}]) as remote:
            cart, warnings = s.set_cart_line(self.req(), 'v1', 0)
        self.assertEqual(cart['lines'], []); self.assertEqual(warnings, [])
        self.assertEqual(remote.call_args.args[1]['linesIds'], ['private-line-id'])

    def test_same_quantity_is_read_only_and_warns_without_becoming_failed_retry(self):
        self.bind(); self.pause()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': cart_fixture.snapshot()}) as remote:
            _, warnings = s.set_cart_line(self.req(), 'v1', 2)
        self.assertEqual(remote.call_count, 1); self.assertEqual(warnings[0]['code'], 'CART_ITEMS_UNAVAILABLE')

    def test_reopening_store_removes_only_local_block_and_still_uses_native_validation(self):
        self.bind(); self.pause()
        Store.objects.filter(pk=self.store.pk).update(is_active=True)
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': cart_fixture.snapshot()},
            {'checkoutLinesUpdate': {'checkout': None, 'errors': [{'code': 'INSUFFICIENT_STOCK'}]}}]):
            self.error(ErrorCode.STOCK_INSUFFICIENT, s.set_cart_line, self.req(), 'v1', 3)
        self.assertTrue(s.public_cart(cart_fixture.snapshot())['lines'][0]['local_purchase_allowed'])

    def test_add_native_unmapped_variant_does_not_claim_local_permission_or_invent_stock(self):
        ManagedProduct.objects.filter(pk=self.product.pk).delete()
        with patch('apps.commerce.services.saleor_query', return_value={'checkoutCreate': {'checkout': cart_fixture.snapshot(), 'errors': []}}):
            cart, warnings = s.set_cart_line(self.req(), 'v1', 2)
        self.assertIsNone(cart['lines'][0]['local_purchase_allowed']); self.assertEqual(warnings, [])
        self.assertEqual(cart['lines'][0]['quantity_available'], 20)

    def test_unmapped_alias_is_reported_when_native_response_resolves_managed_product(self):
        self.pause(); ManagedProduct.objects.filter(pk=self.product.pk).update(variant_id='different-variant')
        with patch('apps.commerce.services.saleor_query', return_value={'checkoutCreate': {'checkout': cart_fixture.snapshot(), 'errors': []}}):
            cart, warnings = s.set_cart_line(self.req(), 'v1', 2)
        self.assertFalse(cart['lines'][0]['local_purchase_allowed']); self.assertEqual(warnings[0]['code'], 'CART_ITEMS_UNAVAILABLE')
        self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, orders.managed_catalog_gate, cart_fixture.snapshot())
        self.assertFalse(OrderPlacement.objects.exists())

    def test_empty_or_expired_cart_has_no_invented_availability_warning(self):
        with patch('apps.commerce.services.saleor_query') as remote:
            self.assertEqual(s.get_cart(self.req()), (None, [])); self.assertEqual(s.set_cart_line(self.req(), 'v1', 0), (None, []))
        remote.assert_not_called(); self.bind()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': None}):
            cart, warnings = s.get_cart(self.req())
        self.assertIsNone(cart); self.assertEqual([issue['code'] for issue in warnings], ['CART_EXPIRED'])

    def test_expired_cart_cannot_be_recreated_with_known_blocked_variant(self):
        link = self.bind(); self.pause()
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': None}) as remote:
            self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, s.set_cart_line, self.req(), 'v1', 1)
        self.assertEqual(remote.call_count, 1); link.refresh_from_db(); self.assertEqual(link.checkout_id, 'private-checkout-capability')

    def test_fresh_locked_identity_rejects_stale_active_request_user(self):
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        with patch('apps.commerce.services.saleor_query') as remote:
            self.error(ErrorCode.AUTH_REQUIRED, s.set_cart_line, self.req(), 'v1', 1)
        remote.assert_not_called()

    def test_local_assessment_is_batched_and_returns_no_owner_or_store_identifiers(self):
        row = cart_fixture.snapshot()
        for index in range(20):
            line = copy.deepcopy(row['lines'][0]); line['variant']['product']['id'] = 'native-'+str(index); row['lines'].append(line)
        with self.assertNumQueries(1):
            result = availability.assessment(row)
        self.assertEqual(result['p1'], True); self.assertIsNone(result['native-0'])
        self.assertNotIn('owner', str(result)); self.assertNotIn('store', str(result))

    def test_malformed_native_product_identity_fails_before_local_lookup(self):
        for product_id in (None, {}, '', 'x'*256):
            row = cart_fixture.snapshot(); row['lines'][0]['variant']['product']['id'] = product_id
            self.error(ErrorCode.PROVIDER_UNAVAILABLE, s.validate_remote, row)

    def test_graphql_warning_is_nonfatal_and_field_does_not_expose_cart_capability(self):
        self.bind(); self.pause(); self.client.force_login(self.buyer)
        query = '{myCart{ok cart{lines{variantId localPurchaseAllowed quantity}} warnings{code severity params} errors{code}}}'
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': cart_fixture.snapshot()}):
            result = self.client.post('/graphql/', {'query': query}, content_type='application/json').json()
        self.assertNotIn('errors', result); payload = result['data']['myCart']; self.assertTrue(payload['ok'])
        self.assertFalse(payload['cart']['lines'][0]['localPurchaseAllowed']); self.assertEqual(payload['errors'], [])
        self.assertNotIn('private-checkout', str(result)); self.assertNotIn(self.seller.email, str(result))


class OrderAvailabilityTests(order_fixture.OrderFixture, TestCase):
    def setUp(self):
        super().setUp()
        self.seller = User.objects.create_user('order_availability_seller', 'seller@example.test', None, display_name='Seller', role='SELLER')
        self.store = Store.objects.create(owner=self.seller, name='Cards', slug='order-availability', is_active=False)
        self.product = ManagedProduct.objects.create(store=self.store, saleor_id='p1', variant_id='v1', name='Card',
            slug='order-availability-card', sku='ORDER-AVAILABILITY', price=100, product_type_id='type',
            desired_published=True, sync_status='READY', created_by=self.seller, updated_by=self.seller)

    def test_checkout_exposes_local_issue_and_is_not_ready_while_order_creation_is_blocked(self):
        projected = checkout.project(self.user, self.link, self.row)
        self.assertFalse(projected['details_complete']); self.assertIn('LOCAL_ITEMS_UNAVAILABLE', projected['preparation_issues'])
        self.assertFalse(projected['cart']['lines'][0]['local_purchase_allowed'])
        self.error(ErrorCode.CART_PRODUCT_UNAVAILABLE, orders.prepare, self.req(), **self.values())
        self.assertFalse(OrderPlacement.objects.exists()); self.assertEqual(self.create_count, 0)

    def test_reopening_does_not_change_cart_totals_or_create_order_during_read(self):
        before = copy.deepcopy(self.row)
        Store.objects.filter(pk=self.store.pk).update(is_active=True)
        projected = checkout.project(self.user, self.link, self.row)
        self.assertTrue(projected['details_complete']); self.assertEqual(projected['preparation_issues'], [])
        self.assertEqual(before, self.row); self.assertEqual(self.create_count, 0)

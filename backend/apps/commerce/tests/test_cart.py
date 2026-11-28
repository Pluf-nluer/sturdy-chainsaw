# SPDX-License-Identifier: AGPL-3.0-only
"""Test owner-bound cart commands against pinned Saleor GraphQL contracts."""
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.test import TestCase, override_settings
from graphql import build_schema, parse, validate
from graphql.execution.values import get_variable_values
from apps.accounts.models import User
from apps.catalog.schema import saleor_query
from apps.commerce.models import CartLink
from apps.commerce import services
from apps.core.errors import DomainError, ErrorCode


def snapshot(quantity=2):
    """Return a provider cart fixture with confidential checkout and line IDs."""
    money = {'net': {'amount': '100', 'currency': 'VND'}, 'gross': {'amount': '100', 'currency': 'VND'}}
    return {'id': 'private-checkout-capability', 'channel': {'slug': settings.SALEOR_CHANNEL},
            'updatedAt': '2026-01-01T00:00:00Z', 'lines': [{
                'id': 'private-line-id', 'quantity': quantity,
                'variant': {'id': 'v1', 'name': 'Edition', 'sku': 'TEST-1', 'quantityAvailable': 20,
                            'product': {'id': 'p1', 'name': 'Card', 'slug': 'card', 'thumbnail': None}},
                'unitPrice': money, 'totalPrice': money}],
            'subtotalPrice': money, 'shippingPrice': money, 'totalPrice': money}


class CartTests(TestCase):
    """Validate API privacy and expected business outcomes without a live Saleor."""

    @classmethod
    def setUpClass(cls):
        """Load the exact Saleor image tag's upstream schema for operation validation."""
        super().setUpClass()
        path = Path(__file__).parents[2] / 'catalog/tests/fixtures/saleor-3.23.44.graphql'
        cls.saleor_schema = build_schema(path.read_text())

    def setUp(self):
        """Create two separate account owners."""
        self.owner = User.objects.create_user('owner', 'owner@example.com', 'Example-password-1234', display_name='Owner')
        self.other = User.objects.create_user('other', 'other@example.com', 'Example-password-1234', display_name='Other')

    def call(self, operation):
        """Execute an operation through the configured Django GraphQL endpoint."""
        return self.client.post('/graphql/', {'query': operation}, content_type='application/json').json()

    def set_line(self, quantity=2, variant='v1'):
        """Set a line and request only the public cart fields."""
        operation = '''mutation{setCartLine(variantId:"%s",quantity:%s){ok errors{code field params}
            warnings{code severity} cart{updatedAt lines{variantId quantity productId unitPrice{gross{amount currency}}}
            totalPrice{gross{amount currency}}}}}''' % (variant, quantity)
        return self.call(operation)['data']['setCartLine']

    def bind(self):
        """Link the owner's cart to a provider capability."""
        return CartLink.objects.create(user=self.owner, checkout_id='private-checkout-capability', channel_slug=settings.SALEOR_CHANNEL)

    def test_guest_rejected_before_network(self):
        """An absent session cannot read or modify a checkout."""
        with patch('apps.commerce.services.saleor_query') as upstream:
            self.assertEqual(self.set_line()['errors'][0]['code'], 'AUTH_REQUIRED')
            self.assertEqual(self.call('{myCart{ok errors{code}}}')['data']['myCart']['errors'][0]['code'], 'AUTH_REQUIRED')
        upstream.assert_not_called()

    def test_empty_cart_and_zero_are_no_network_operations(self):
        """Do not create empty remote checkouts from read/remove operations."""
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query') as upstream:
            self.assertIsNone(self.call('{myCart{cart{lines{quantity}}}}')['data']['myCart']['cart'])
            self.assertTrue(self.set_line(0)['ok'])
        upstream.assert_not_called()

    def test_create_cart_and_hide_capability(self):
        """Bind a new checkout to the session owner without exposing its secret ID."""
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query', return_value={'checkoutCreate': {'checkout': snapshot(), 'errors': []}}) as upstream:
            result = self.set_line()
            variables = upstream.call_args.args[1]
            self.assertEqual(variables['input']['lines'], [{'variantId': 'v1', 'quantity': 2}])
            self.assertNotIn('email', variables['input'])
        self.assertTrue(result['ok'], result)
        self.assertNotIn('private-', str(result))
        self.assertEqual(CartLink.objects.get(user=self.owner).checkout_id, snapshot()['id'])

    def test_other_account_cannot_target_cart(self):
        """No API parameter accepts a checkout capability or another account's ID."""
        self.bind()
        self.client.force_login(self.other)
        with patch('apps.commerce.services.saleor_query') as upstream:
            self.assertIsNone(self.call('{myCart{cart{lines{quantity}}}}')['data']['myCart']['cart'])
        upstream.assert_not_called()
        result = self.call('mutation{setCartLine(variantId:"v1",quantity:2,checkoutId:"private-checkout-capability"){ok}}')
        self.assertEqual(result['errors'][0]['extensions']['code'], 'PARAMETER_UNKNOWN')

    def test_update_uses_absolute_quantity_and_line_id(self):
        """Increasing/decreasing a line does not use the additive mutation."""
        self.bind()
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': snapshot()}, {'checkoutLinesUpdate': {'checkout': snapshot(5), 'errors': []}}]) as upstream:
            self.assertEqual(self.set_line(5)['cart']['lines'][0]['quantity'], 5)
            self.assertEqual(upstream.call_args.args[1]['lines'], [{'lineId': 'private-line-id', 'quantity': 5}])

    def test_repeated_same_quantity_is_idempotent(self):
        """A retry reads state and sends no mutation when the desired state exists."""
        self.bind()
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': snapshot()}) as upstream:
            self.assertTrue(self.set_line(2)['ok'])
        self.assertEqual(upstream.call_count, 1)

    def test_remove_line_by_zero(self):
        """Resolve line identity server-side before deletion."""
        self.bind()
        self.client.force_login(self.owner)
        empty = snapshot()
        empty['lines'] = []
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': snapshot()}, {'checkoutLinesDelete': {'checkout': empty, 'errors': []}}]) as upstream:
            self.assertEqual(self.set_line(0)['cart']['lines'], [])
            self.assertEqual(upstream.call_args.args[1]['linesIds'], ['private-line-id'])

    def test_add_another_variant_and_line_cap(self):
        """Add missing variants only after checking the configured line cap."""
        self.bind()
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': snapshot()}, {'checkoutLinesAdd': {'checkout': snapshot(), 'errors': []}}]) as upstream:
            self.assertTrue(self.set_line(1, 'v2')['ok'])
            self.assertEqual(upstream.call_args.args[1]['lines'], [{'variantId': 'v2', 'quantity': 1}])
        policy = deepcopy(settings.POLICY)
        policy['cart']['max_lines'] = 1
        with override_settings(POLICY=policy), patch('apps.commerce.services.saleor_query', return_value={'checkout': snapshot()}) as upstream:
            self.assertEqual(self.set_line(1, 'v2')['errors'][0]['code'], 'CART_LINE_LIMIT')
            self.assertEqual(upstream.call_count, 1)

    def test_validation_before_network_and_saleor_stock_mapping(self):
        """Distinguish local limits from stock failures and strip provider messages."""
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query') as upstream:
            self.assertEqual(self.set_line(-1)['errors'][0]['code'], 'CART_QUANTITY_EXCEEDED')
            self.assertEqual(self.set_line(100000)['errors'][0]['field'], 'quantity')
            self.assertEqual(self.set_line(1, '')['errors'][0]['field'], 'variantId')
        upstream.assert_not_called()
        for code, expected in [('INSUFFICIENT_STOCK', 'STOCK_INSUFFICIENT'), ('PRODUCT_NOT_PUBLISHED', 'CART_PRODUCT_UNAVAILABLE'), ('FUTURE_CODE', 'CART_REJECTED')]:
            with self.subTest(code=code), patch('apps.commerce.services.saleor_query', return_value={
                'checkoutCreate': {'checkout': None, 'errors': [{'code': code, 'field': 'lines', 'message': 'secret internal SQL'}]}}):
                result = self.set_line()
                self.assertEqual(result['errors'][0]['code'], expected)
                self.assertNotIn('secret', str(result))

    def test_expired_cart_read_and_recreation_warning(self):
        """Read is side-effect free; adding explicitly recreates an expired checkout."""
        link = self.bind()
        self.client.force_login(self.owner)
        with patch('apps.commerce.services.saleor_query', return_value={'checkout': None}):
            result = self.call('{myCart{ok cart{lines{quantity}} warnings{code severity}}}')['data']['myCart']
        self.assertTrue(result['ok'])
        self.assertEqual(result['warnings'][0], {'code': 'CART_EXPIRED', 'severity': 'WARNING'})
        link.refresh_from_db()
        self.assertEqual(link.checkout_id, 'private-checkout-capability')
        with patch('apps.commerce.services.saleor_query', side_effect=[{'checkout': None}, {'checkoutCreate': {'checkout': snapshot(), 'errors': []}}]):
            self.assertEqual(self.set_line()['warnings'][0]['code'], 'CART_RECREATED')

    def test_channel_change_and_network_failure_do_not_recreate(self):
        """Never silently move a cart or treat a network failure as expiration."""
        link = self.bind()
        self.client.force_login(self.owner)
        with override_settings(SALEOR_CHANNEL='different'), patch('apps.commerce.services.saleor_query') as upstream:
            self.assertEqual(self.set_line()['errors'][0]['code'], 'CART_CHANNEL_MISMATCH')
        upstream.assert_not_called()
        with patch('apps.commerce.services.saleor_query', side_effect=DomainError(ErrorCode.UPSTREAM_NETWORK)) as upstream:
            self.assertEqual(self.set_line()['errors'][0]['code'], 'UPSTREAM_NETWORK')
            self.assertEqual(upstream.call_count, 1)
        link.refresh_from_db()
        self.assertEqual(link.checkout_id, 'private-checkout-capability')

    def test_pinned_saleor_documents_and_variable_types(self):
        """Validate every read/mutation against the precise Saleor SDL snapshot."""
        cases = [(services.READ_CART, {'id': 'checkout'}),
                 (services.CREATE_CART, {'input': {'channel': settings.SALEOR_CHANNEL, 'lines': [{'variantId': 'v1', 'quantity': 2}]}}),
                 (services.ADD_LINE, {'id': 'checkout', 'lines': [{'variantId': 'v1', 'quantity': 2}]}),
                 (services.UPDATE_LINE, {'id': 'checkout', 'lines': [{'lineId': 'line', 'quantity': 2}]}),
                 (services.DELETE_LINE, {'id': 'checkout', 'linesIds': ['line']})]
        for query, variables in cases:
            with self.subTest(query=query[:70]):
                document = parse(query)
                self.assertEqual(validate(self.saleor_schema, document), [])
                self.assertIsInstance(get_variable_values(self.saleor_schema, document.definitions[0].variable_definitions, variables), dict)

    def test_cart_policy_is_public_but_not_writable(self):
        """Clients can read guidance without accessing checkout IDs or changing limits."""
        body = self.call('{publicConfig{cart{maxLines maxQuantityPerLine}}}')
        self.assertEqual(body['data']['publicConfig']['cart']['maxLines'], settings.POLICY['cart']['max_lines'])
        self.assertNotIn('private-checkout', str(body))

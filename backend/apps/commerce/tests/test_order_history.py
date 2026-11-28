# SPDX-License-Identifier: AGPL-3.0-only
"""Buyer search, private cursors, retained snapshots and migration regression."""
import importlib
import uuid
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.apps import apps
from django.contrib.auth.models import AnonymousUser
from django.core import signing
from django.db import connection
from django.test import TestCase, TransactionTestCase, override_settings
from django.db.migrations.executor import MigrationExecutor
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.accounts.models import User
from apps.commerce import orders, order_history
from apps.commerce.models import OrderPlacement
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class BuyerOrderHistoryTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user('cedric', 'cedric@orchard.test', 'Order-password-842!', display_name='Cedric Moss')
        self.other = User.objects.create_user('amber', 'amber@orchard.test', 'Other-password-842!', display_name='Amber Lane')
        self.req = SimpleNamespace(user=self.user)
        self.rows = [self.make_row(number='HC-100', name='Harvest Charizard', status='UNCONFIRMED'),
                     self.make_row(number='HC-101', name='Moonlit Pikachu', status='FULFILLED', paid=True),
                     self.make_row(number='HC-102', name='Harvest Charizard', status='CANCELED', attention=['TOTAL_CHANGED'])]
        self.foreign = self.make_row(user=self.other, number='PRIVATE-100', name='Private product')
        self.make_row(number='Pending', name='Harvest Charizard', state='UNKNOWN')

    def make_row(self, user=None, number='HC-900', name='Product', status='UNCONFIRMED', paid=False, attention=None, state='CREATED'):
        snapshot = dict(number=number, status=status, is_paid=paid, total={'gross': {'amount': '120', 'currency': 'VND'}, 'net': {'amount': '120', 'currency': 'VND'}},
                        lines=[dict(product_name=name, variant_name='Foil edition', sku='HC-FOIL')], email='confidential@orchard.test',
                        shipping_address={'street_line1': '18 Private Street'})
        return OrderPlacement.objects.create(user=user or self.user, client_reference=uuid.uuid4(), digest='a'*64,
            checkout_id=str(uuid.uuid4()), checkout_token=uuid.uuid4(), channel_slug='orchard', state=state,
            expected_total='120', currency='VND', terms_snapshot={}, snapshot=snapshot,
            search_text=order_history.search_text(snapshot), attention_reasons=attention or [], observed_at=timezone.now())

    def error(self, code, **values):
        with self.assertRaises(DomainError) as caught:
            orders.listing(self.req, **values)
        self.assertEqual(caught.exception.code, code)

    def test_search_product_variant_sku_number_and_exclude_private_fields(self):
        for term, count in [('Harvest', 2), ('moonlit', 1), ('HC-101', 1), ('Foil edition', 3), ('HC-FOIL', 3),
                            ('confidential', 0), ('Private Street', 0), ('120', 0), ('PRIVATE-100', 0), ('%', 0), ("' OR 1=1 --", 0)]:
            with self.subTest(term=term):
                result = orders.listing(self.req, filter={'search': term})
                self.assertEqual(result['total_count'], count)
                self.assertEqual(len(result['items']), count)

    def test_filters_dates_and_unknown_intents(self):
        middle = self.rows[1]
        start = timezone.now()-timedelta(days=2)
        OrderPlacement.objects.filter(pk=middle.pk).update(created_at=start)
        cases = [({'statuses': ['FULFILLED'], 'is_paid': True}, [middle.pk]),
                 ({'statuses': ['CANCELED'], 'needs_attention': True}, [self.rows[2].pk]),
                 ({'needs_attention': False, 'is_paid': False}, [self.rows[0].pk]),
                 ({'placed_from': start, 'placed_until': start+timedelta(seconds=1)}, [middle.pk]),
                 ({'placed_until': start}, [])]
        for filters, expected in cases:
            self.assertEqual([r['id'] for r in orders.listing(self.req, filter=filters)['items']], expected)
        self.assertEqual(orders.listing(self.req)['total_count'], 3)

    def test_both_directions_signed_pages_counts_and_legacy_before_id(self):
        for order, expected in [('NEWEST', list(reversed(self.rows))), ('OLDEST', self.rows)]:
            ids = []; after = None
            while True:
                page = orders.listing(self.req, first=1, after=after, order=order)
                ids.extend(r['id'] for r in page['items'])
                self.assertEqual(page['total_count'], 3)
                if not page['has_next_page']:
                    break
                after = page['end_cursor']
            self.assertEqual(ids, [r.pk for r in expected])
        result = orders.listing(self.req, first=1, before_id=str(self.rows[-1].pk))
        self.assertEqual(result['end_id'], self.rows[1].pk)
        self.assertEqual(result['total_count'], 3)
        self.assertEqual(orders.listing(self.req, before_id='1')['items'], [])

    def test_cursor_binds_owner_password_filters_direction_and_rejects_tampering(self):
        token = orders.listing(self.req, first=1)['end_cursor']
        self.assertEqual(set(signing.loads(token, salt=order_history.CURSOR_SALT)), {'version', 'scope', 'id'})
        for changes in [{'filter': {'search': 'Harvest'}}, {'filter': {'statuses': ['FULFILLED']}}, {'order': 'OLDEST'},
                        {'filter': {'is_paid': False}}, {'filter': {'needs_attention': False}},
                        {'filter': {'placed_from': timezone.now()-timedelta(days=1)}}]:
            self.error(ErrorCode.CONFLICT, after=token, **changes)
        for bad in (token+'broken', '', 'x'*2049, signing.dumps({'scope': 'other', 'id': 1}, salt=order_history.CURSOR_SALT)):
            self.error(ErrorCode.CONFLICT, after=bad)
        with self.assertRaises(DomainError) as caught:
            orders.listing(SimpleNamespace(user=self.other), after=token)
        self.assertEqual(caught.exception.code, ErrorCode.CONFLICT)
        self.user.set_password('Changed-password-931!'); self.user.save(update_fields=['password'])
        self.error(ErrorCode.CONFLICT, after=token)

    def test_limits_bad_dates_combinations_and_read_only(self):
        cases = [{'first': 0}, {'first': 21}, {'order': None}, {'filter': {'search': 'x'*10001}},
                 {'filter': {'search': 'bad\x00input'}}, {'filter': {'statuses': []}}, {'filter': {'statuses': ['DELIVERED']}},
                 {'filter': {'is_paid': 1}}, {'filter': {'placed_from': timezone.now().replace(tzinfo=None)}},
                 {'filter': {'placed_from': timezone.now(), 'placed_until': timezone.now()-timedelta(days=1)}},
                 {'before_id': '1', 'after': 'token'}, {'before_id': '1', 'order': 'OLDEST'}]
        for values in cases:
            self.error(ErrorCode.VALIDATION_INVALID, **values)
        with CaptureQueriesContext(connection) as queries, patch('apps.commerce.order_client.query') as native:
            orders.listing(self.req, filter={'search': 'Harvest', 'is_paid': False})
        native.assert_not_called()
        self.assertFalse(any(q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE')) for q in queries))

    def test_guest_revocation_stale_credentials_and_fuzcake_isolation(self):
        from apps.fuzcake.models import Persona
        with self.assertRaises(DomainError):orders.listing(SimpleNamespace(user=AnonymousUser()))
        User.objects.filter(pk=self.user.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED)
        User.objects.filter(pk=self.user.pk).update(is_active=True, password='revoked')
        self.error(ErrorCode.AUTH_REQUIRED)
        self.user.refresh_from_db()
        Persona.objects.create(index=1, user=self.user)
        with override_settings(FUZCAKE_ENABLED=False):self.error(ErrorCode.AUTH_REQUIRED)
        with override_settings(FUZCAKE_ENABLED=True):self.assertEqual(orders.listing(self.req)['total_count'], 3)

    def test_backfill_preserves_snapshots_money_ownership_and_references(self):
        before = list(OrderPlacement.objects.order_by('pk').values('id', 'snapshot', 'user_id', 'client_reference', 'state', 'expected_total', 'updated_at'))
        OrderPlacement.objects.update(search_text='')
        migration = importlib.import_module('apps.commerce.migrations.0023_orderplacement_search_text')
        with patch('apps.commerce.order_client.query') as native:
            migration.backfill(apps, SimpleNamespace(connection=connection))
        native.assert_not_called()
        self.assertEqual(before, list(OrderPlacement.objects.order_by('pk').values('id', 'snapshot', 'user_id', 'client_reference', 'state', 'expected_total', 'updated_at')))
        self.assertEqual(orders.listing(self.req, filter={'search': 'Harvest'})['total_count'], 2)
        self.assertNotIn('confidential', OrderPlacement.objects.get(pk=self.rows[0].pk).search_text)

    def test_graphql_variables_coercion_and_original_selection_remain_compatible(self):
        result = schema.execute('query($f:BuyerOrderHistoryFilter,$o:BuyerOrderHistoryOrder){myOrders(first:1,filter:$f,order:$o){totalCount endId endCursor hasNextPage items{id number status}}}',
                                variable_values={'f': {'statuses': ['FULFILLED'], 'isPaid': True}, 'o': 'OLDEST'}, context_value=self.req)
        self.assertIsNone(result.errors)
        self.assertEqual(result.data['myOrders']['totalCount'], 1)
        result = schema.execute('{myOrders{items{id number} endId}}', context_value=self.req)
        self.assertIsNone(result.errors)
        self.assertEqual(len(result.data['myOrders']['items']), 3)
        result = schema.execute('{myOrders(filter:{statuses:[DELIVERED]}){totalCount}}', context_value=self.req)
        self.assertTrue(result.errors)


class BuyerOrderHistoryMigrationTests(TransactionTestCase):
    def test_upgrade_and_reverse_preserve_old_orders_and_restore_latest_schema(self):
        latest = MigrationExecutor(connection).loader.graph.leaf_nodes()
        user = User.objects.create_user('migration_buyer', 'migration.buyer@orchard.test', None, display_name='Jordan Wells')
        before = [('commerce', '0022_expand_cancellation_event_reason')]
        try:
            executor = MigrationExecutor(connection); executor.migrate(before)
            OldOrder = executor.loader.project_state(before).apps.get_model('commerce', 'OrderPlacement')
            snapshot = {'number': 'AL-204', 'status': 'UNCONFIRMED', 'is_paid': False,
                        'lines': [{'product_name': 'Cafe\u0301 Album', 'variant_name': 'Linen', 'sku': 'AL-204'}],
                        'email': 'private@orchard.test', 'shipping_address': {'city': 'Private City'}}
            row = OldOrder.objects.create(user_id=user.pk, client_reference=uuid.uuid4(), digest='a'*64,
                checkout_id='history-migration-order', checkout_token=uuid.uuid4(), channel_slug='orchard',
                state='CREATED', expected_total='120', currency='VND', terms_snapshot={}, snapshot=snapshot,
                native_order_id='private-native-order', observed_at=timezone.now())
            unknown = OldOrder.objects.create(user_id=user.pk, client_reference=uuid.uuid4(), digest='b'*64,
                checkout_id='history-migration-unknown', checkout_token=uuid.uuid4(), channel_slug='orchard',
                state='UNKNOWN', expected_total='90', currency='VND', terms_snapshot={})
            preserved = (row.pk, row.snapshot, row.expected_total, row.client_reference, row.updated_at)
            MigrationExecutor(connection).migrate(latest)
            saved = OrderPlacement.objects.get(pk=row.pk)
            self.assertEqual((saved.pk, saved.snapshot, saved.expected_total, saved.client_reference, saved.updated_at),
                             (preserved[0], preserved[1], Decimal(preserved[2]), preserved[3], preserved[4]))
            self.assertEqual(saved.user_id, user.pk)
            self.assertEqual(saved.search_text, 'AL-204\nCafé Album\nLinen\nAL-204')
            self.assertEqual(OrderPlacement.objects.get(pk=unknown.pk).search_text, '')
            executor = MigrationExecutor(connection); executor.migrate(before)
            OldOrder = executor.loader.project_state(before).apps.get_model('commerce', 'OrderPlacement')
            self.assertNotIn('search_text', [field.name for field in OldOrder._meta.fields])
            self.assertEqual(OldOrder.objects.get(pk=row.pk).snapshot, snapshot)
        finally:
            MigrationExecutor(connection).migrate(latest)

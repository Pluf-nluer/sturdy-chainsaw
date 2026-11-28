# SPDX-License-Identifier: AGPL-3.0-only
"""REST activity isolation, consent, explicit ingestion and failure semantics."""
from copy import deepcopy
from datetime import timedelta
import json
import uuid
from unittest.mock import patch
from django.conf import settings
from django.db import connections
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User
from apps.activity.models import ActivityNamespace, ActivityEvent, ActivityPreference, ActivityQuota
from apps.activity.collector import prune, subject


class CollectorTests(TestCase):
    databases = {'default', 'activity'}

    def setUp(self):
        ActivityNamespace.objects.create(pk=1, value=settings.ACTIVITY_ACCOUNT_NAMESPACE)
        self.user = User.objects.create_user('activity_user', 'activity@example.test', None, display_name='Reader')
        self.other = User.objects.create_user('activity_other', 'other@example.test', None, display_name='Other')
        self.client.force_login(self.user)
        self.policy = deepcopy(settings.POLICY)
        self.policy['activity'].update(collection_enabled=True, statistics_enabled=True)
        self.policy['activity']['types'] = {key: True for key in self.policy['activity']['types']}
        self.enterContext(self.settings(POLICY=self.policy))

    def call(self, method, route, data=None, client=None):
        return getattr(client or self.client, method)('/api/activity/' + route + '/', data=json.dumps(data or {}), content_type='application/json')

    def consent(self, client=None):
        browser = client or self.client
        scope = browser.get('/api/activity/config/').json()['consentScope']
        return self.call('patch', 'preferences/me', {'collectionConsent': True, 'consentScope': scope}, browser)

    def event(self, **values):
        return dict(eventId=str(uuid.uuid4()), type='SEARCH_HISTORY', searchText='Vintage cards', **values)

    def post(self, event=None, client=None):
        return self.call('post', 'events', event or self.event(), client)

    def test_tables_are_isolated_and_have_no_business_relations(self):
        main = connections['default'].introspection.table_names()
        separate = connections['activity'].introspection.table_names()
        self.assertFalse(any(name.startswith('activity_') for name in main))
        self.assertFalse(any(name.startswith(('accounts_', 'auth_', 'catalog_')) for name in separate))
        self.assertTrue(ActivityEvent._meta.db_table in separate)
        self.assertFalse(any(field.is_relation for field in ActivityEvent._meta.fields))

    def test_unsupported_methods_are_explicit_and_do_not_record(self):
        response = self.client.get('/api/activity/events/')
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response['Allow'], 'POST')
        self.assertEqual(response.json()['error']['code'], 'METHOD_NOT_ALLOWED')
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_explicit_consent_is_required_then_committed(self):
        self.assertEqual(self.post().json()['error']['code'], 'ACTIVITY_CONSENT_REQUIRED')
        self.assertEqual(ActivityEvent.objects.count(), 0)
        self.assertEqual(self.consent().status_code, 200)
        response = self.post()
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()['stored'])
        self.assertEqual(ActivityEvent.objects.get().subject_id, subject(self.user))
        self.assertIn('no-store', response['Cache-Control'])

    def test_switches_for_recording_and_reading_are_independent(self):
        self.consent()
        self.policy['activity']['statistics_enabled'] = False
        self.assertEqual(self.post().status_code, 201)
        self.assertEqual(self.client.get('/api/activity/history/me/').status_code, 403)
        self.assertEqual(self.client.get('/api/activity/statistics/me/').status_code, 403)
        self.policy['activity'].update(statistics_enabled=True, collection_enabled=False)
        self.assertEqual(self.post().json()['error']['code'], 'FEATURE_DISABLED')
        self.assertEqual(len(self.client.get('/api/activity/history/me/').json()['items']), 1)

    def test_role_and_type_gates_do_not_grant_exceptions_to_admin(self):
        self.consent()
        self.policy['activity']['collection_allowed_roles'] = 'SELLER'
        self.assertEqual(self.post().json()['error']['code'], 'AUTH_FORBIDDEN')
        self.policy['activity']['collection_allowed_roles'] = 'CUSTOMER'
        self.policy['activity']['types']['SEARCH_HISTORY'] = False
        self.assertEqual(self.post().json()['error']['code'], 'ACTIVITY_TYPE_DISABLED')

    def test_changed_scope_requires_fresh_consent(self):
        self.consent()
        previous = self.client.get('/api/activity/config/').json()['consentScope']
        self.policy['activity']['consent_version'] = 'activity-v2'
        self.assertEqual(self.post().json()['error']['code'], 'ACTIVITY_CONSENT_REQUIRED')
        response = self.call('patch', 'preferences/me', {'collectionConsent': True, 'consentScope': previous})
        self.assertEqual(response.json()['error']['code'], 'CONFLICT')
        self.consent()
        self.assertEqual(self.post().status_code, 201)

    def test_retry_uses_same_payload_without_charging_quota(self):
        self.consent()
        event = self.event()
        self.assertEqual(self.post(event).status_code, 201)
        duplicate = self.post(event)
        self.assertEqual(duplicate.status_code, 200)
        self.assertFalse(duplicate.json()['created'])
        self.assertEqual(ActivityEvent.objects.count(), 1)
        self.assertEqual(ActivityQuota.objects.get().count, 1)
        event['searchText'] = 'Different text'
        self.assertEqual(self.post(event).json()['error']['code'], 'CONFLICT')

    def test_duration_is_incremental_and_never_requires_product_or_article_module(self):
        self.consent()
        view = str(uuid.uuid4())
        with patch('apps.catalog.schema.saleor_query') as saleor:
            for _ in range(2):
                value = dict(eventId=str(uuid.uuid4()), type='PRODUCT_VIEWING_TIME', viewId=view, targetId='native-product', durationMs=30000)
                self.assertEqual(self.post(value).status_code, 201)
        saleor.assert_not_called()
        metrics = self.client.get('/api/activity/statistics/me/').json()['metrics']
        self.assertEqual(metrics['PRODUCT_VIEWING_TIME'], {'recordedCount': 2, 'recordedActiveMs': 60000})
        self.assertIsNone(metrics['PRODUCT_VIEW_HISTORY'])
        self.assertIsNone(metrics['SEARCH_HISTORY'])

    def test_all_event_types_have_explicit_field_contracts(self):
        self.consent()
        for name in self.policy['activity']['types']:
            value = dict(eventId=str(uuid.uuid4()), type=name)
            if name != 'SEARCH_HISTORY': value['viewId'] = str(uuid.uuid4())
            if name.startswith(('PRODUCT_', 'ARTICLE_')): value['targetId'] = 'resource-1'
            if name.startswith('PAGE_'): value['pageKey'] = 'catalog'
            if name.endswith('TIME'): value['durationMs'] = 1000
            if name == 'SEARCH_HISTORY': value['searchText'] = 'Cards'
            response = self.post(value)
            self.assertEqual(response.status_code, 201, response.content)

    def test_unknown_fields_raw_urls_controls_and_bad_types_are_rejected(self):
        self.consent()
        for payload in (
            {'userId': self.other.pk}, {'searchText': ''}, {'searchText': 'x'*201}, {'searchText': 'bad\x00'},
            {'searchText': None}, {'searchText': '\ud800'}, {'type': ['SEARCH_HISTORY']},
            {'durationMs': 12}, {'viewId': 'extra'}, {'eventId': 'invalid'},
        ):
            event = self.event(); event.update(payload)
            self.assertEqual(self.post(event).status_code, 400)
        value = dict(eventId=str(uuid.uuid4()), type='PAGE_VIEW_HISTORY', viewId=str(uuid.uuid4()), pageKey='/profile?token=secret')
        self.assertEqual(self.post(value).status_code, 400)
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_time_bounds_and_boolean_duration_are_rejected(self):
        self.consent()
        for occurred in (None, 'bad', '2020-01-01T00:00:00Z', '2026-01-01T00:00:00', (timezone.now()+timedelta(minutes=10)).isoformat()):
            event = self.event(); event['occurredAt'] = occurred
            self.assertEqual(self.post(event).status_code, 400)
        for duration in (True, -1, 0, 60001):
            event = dict(eventId=str(uuid.uuid4()), type='SESSION_USAGE_TIME', viewId=str(uuid.uuid4()), durationMs=duration)
            self.assertEqual(self.post(event).status_code, 400)

    def test_payload_size_duplicate_keys_and_non_json_are_safe(self):
        self.consent()
        for raw in ('x'*3000, '{"type":1,"type":2}', '[]', '{"number":NaN}', 'invalid'):
            response = self.client.post('/api/activity/events/', data=raw, content_type='application/json')
            self.assertEqual(response.status_code, 400)
            self.assertFalse(response.json()['stored'])
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_quota_deduplication_and_delete_cannot_reset_budget(self):
        self.policy['activity']['events_per_minute'] = 1
        self.consent()
        event = self.event()
        self.post(event)
        self.assertEqual(self.post(event).status_code, 200)
        self.assertEqual(self.post().status_code, 429)
        self.call('delete', 'history/me')
        self.consent()
        self.assertEqual(self.post().status_code, 429)

    def test_withdraw_and_delete_work_when_flags_are_off(self):
        self.consent(); self.post()
        self.policy['activity'].update(collection_enabled=False, statistics_enabled=False)
        self.assertEqual(self.call('patch', 'preferences/me', {'collectionConsent': False}).status_code, 200)
        self.assertEqual(self.call('delete', 'history/me').json()['deleted'], 1)
        self.assertFalse(ActivityPreference.objects.get().consent)
        self.policy['activity']['collection_enabled'] = True
        self.assertEqual(self.post().json()['error']['code'], 'ACTIVITY_CONSENT_REQUIRED')

    def test_ownership_read_delete_and_event_id_are_scoped_to_session(self):
        self.consent(); event = self.event(); self.post(event)
        browser = Client(); browser.force_login(self.other)
        self.assertEqual(browser.get('/api/activity/history/me/').json()['items'], [])
        self.assertEqual(self.call('delete', 'history/me', client=browser).json()['deleted'], 0)
        self.consent(browser)
        self.assertEqual(self.post(event, browser).status_code, 201)
        self.assertEqual(ActivityEvent.objects.count(), 2)

    def test_queries_and_business_operations_do_not_record_events(self):
        self.consent()
        self.client.get('/api/activity/config/')
        self.client.get('/api/activity/history/me/')
        self.client.get('/api/activity/statistics/me/')
        self.client.get('/activity/')
        self.client.post('/graphql/', {'query': '{publicConfig{version} myStore{id}}'}, content_type='application/json')
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_history_pagination_and_parameter_rejection(self):
        self.consent()
        for _ in range(3): self.post()
        first = self.client.get('/api/activity/history/me/?first=2').json()
        second = self.client.get('/api/activity/history/me/', {'first': 2, 'beforeId': first['endId']}).json()
        self.assertTrue(first['hasNextPage'])
        self.assertEqual(len(second['items']), 1)
        self.assertFalse(second['hasNextPage'])
        for query in ('first=0', 'first=101', 'beforeId=-1', 'userId=1', 'type=BAD', 'first=1&first=2'):
            self.assertEqual(self.client.get('/api/activity/history/me/?'+query).status_code, 400)

    def test_empty_statistics_and_retention_have_no_fake_zeroes(self):
        self.assertEqual(self.client.get('/api/activity/statistics/me/').json()['error']['code'], 'ACTIVITY_DATA_UNAVAILABLE')
        self.consent(); self.post()
        ActivityEvent.objects.update(received_at=timezone.now()-timedelta(days=31))
        self.assertEqual(self.client.get('/api/activity/history/me/').json()['items'], [])
        self.assertEqual(self.client.get('/api/activity/statistics/me/').status_code, 409)
        self.policy['activity']['collection_enabled'] = False
        self.assertEqual(prune(), 1)

    def test_statistics_and_graphql_dashboard_use_same_source(self):
        self.consent(); self.post()
        self.assertEqual(self.client.get('/api/activity/statistics/me/?type=SEARCH_HISTORY').json()['metrics']['SEARCH_HISTORY']['recordedCount'], 1)
        result = self.client.post('/graphql/', {'query': '{myActivityStatistics{ok metrics{searchCount productViewCount}} myActivityAccess{statisticsAvailable}}'}, content_type='application/json').json()['data']
        self.assertTrue(result['myActivityStatistics']['ok'])
        self.assertEqual(result['myActivityStatistics']['metrics'], {'searchCount': 1, 'productViewCount': None})
        self.assertTrue(result['myActivityAccess']['statisticsAvailable'])
        self.assertContains(self.client.get('/activity/'), 'Recorded activity')

    def test_namespace_mismatch_never_reads_or_writes_another_file(self):
        ActivityNamespace.objects.update(value=uuid.uuid4())
        self.assertEqual(self.client.get('/api/activity/config/').status_code, 503)
        self.assertEqual(self.post().status_code, 503)
        self.assertEqual(ActivityEvent.objects.count(), 0)

    def test_guest_csrf_and_unexpected_storage_failure_do_not_claim_success(self):
        self.assertEqual(self.call('post', 'events', self.event(), Client()).status_code, 401)
        browser = Client(enforce_csrf_checks=True); browser.force_login(self.user)
        self.assertEqual(self.call('post', 'events', self.event(), browser).status_code, 403)
        self.consent()
        with patch('apps.activity.collector.ActivityEvent.objects.create', side_effect=RuntimeError('private text')):
            response = self.post()
        self.assertEqual(response.status_code, 500)
        self.assertNotIn('private text', response.content.decode())
        self.assertEqual(ActivityEvent.objects.count(), 0)
        self.assertEqual(ActivityQuota.objects.count(), 0)

    def test_reused_account_id_with_different_creation_time_cannot_inherit_history(self):
        from types import SimpleNamespace
        first = subject(self.user)
        recreated = SimpleNamespace(pk=self.user.pk, date_joined=self.user.date_joined + timedelta(seconds=1))
        self.assertNotEqual(first, subject(recreated))

    def test_read_window_validation_and_empty_recorded_window(self):
        self.consent(); self.post()
        start = (timezone.now() - timedelta(days=2)).isoformat()
        end = (timezone.now() - timedelta(days=1)).isoformat()
        response = self.client.get('/api/activity/statistics/me/', {'from': start, 'to': end, 'type': 'SEARCH_HISTORY'})
        self.assertEqual(response.json()['metrics']['SEARCH_HISTORY']['recordedCount'], 0)
        self.assertEqual(self.client.get('/api/activity/statistics/me/', {'from': end, 'to': start}).status_code, 400)

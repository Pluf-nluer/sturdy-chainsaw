# SPDX-License-Identifier: AGPL-3.0-only
"""Private report intake, target visibility, review authorization and retention."""
from copy import deepcopy
from datetime import timedelta
import uuid
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.catalog.models import ManagedProduct
from apps.conversations.models import ProductComment
from apps.core.errors import DomainError, ErrorCode
from apps.core.tasks import prune_violation_reports
from apps.stores.models import Store
from .models import ViolationReport, ReportDecision


class ViolationReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.buyer = User.objects.create_user('report_buyer', 'buyer@example.test', None, display_name='Buyer')
        cls.other = User.objects.create_user('other_buyer', 'other@example.test', None, display_name='Other')
        cls.seller = User.objects.create_user('report_seller', 'seller@example.test', None, display_name='Seller', role='SELLER')
        cls.admin = User.objects.create_user('report_admin', 'admin@example.test', None, display_name='Reviewer', role='ADMIN')
        cls.no_permission = User.objects.create_user('limited_admin', 'limited@example.test', None, display_name='Limited', role='ADMIN')
        cls.permission = Permission.objects.get(codename='review_violation_reports', content_type__app_label='moderation')
        cls.admin.user_permissions.add(cls.permission)
        cls.store = Store.objects.create(owner=cls.seller, name='Reported Store', slug='reported-store')
        cls.product = ManagedProduct.objects.create(store=cls.store, saleor_id='saleor-card', name='Card', slug='card', sku='CARD',
            product_type_id='type', price='100', desired_published=True, sync_status='READY', created_by=cls.seller, updated_by=cls.seller)
        cls.comment = ProductComment.objects.create(product=cls.product, author=cls.seller, client_reference=uuid.uuid4(),
                                                   body='Published answer', status='PUBLISHED')

    def setUp(self):
        self.client.force_login(self.buyer)
        self.remote = self.enterContext(patch('apps.catalog.schema.saleor_query', side_effect=lambda query, values: {
            'product': {'id': values['id'], 'name': 'Card', 'slug': 'card', 'variants': [], 'media': []}}))

    def api(self, query, variables=None, client=None):
        return (client or self.client).post('/graphql/', {'query': query, 'variables': variables or {}}, content_type='application/json').json()

    def submit(self, kind='PRODUCT', target='saleor-card', reason='COUNTERFEIT', details='Please review the printed markings.', reference=None, client=None):
        return self.api('mutation($k:String!,$t:ID!,$reason:String!,$d:String!,$r:UUID!){submitViolationReport(targetKind:$k,targetReference:$t,reason:$reason,details:$d,clientReference:$r){ok changed report{id targetKind targetReference details reason status revision decisionReason} errors{code field}}}',
            dict(k=kind, t=str(target), reason=reason, d=details, r=str(reference or uuid.uuid4())), client)['data']['submitViolationReport']

    def review(self, id, revision=1, status='IN_REVIEW', reason='TRIAGE'):
        return self.api('mutation($id:ID!,$v:Int!,$s:String!,$r:String!){reviewViolationReport(id:$id,expectedRevision:$v,status:$s,reason:$r){ok changed report{id status revision decisionReason} errors{code field}}}',
                        dict(id=str(id), v=revision, s=status, r=reason))['data']['reviewViolationReport']

    def test_new_report_is_private_and_does_not_enforce_sanctions(self):
        result = self.submit()
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['changed'])
        self.assertEqual(result['report']['status'], 'OPEN')
        row = ViolationReport.objects.get()
        self.assertEqual(row.reporter_id, self.buyer.pk)
        self.assertEqual(row.subject_id, self.seller.pk)
        self.assertEqual(ReportDecision.objects.count(), 0)
        self.seller.refresh_from_db()
        self.product.refresh_from_db()
        self.assertTrue(self.seller.is_active)
        self.assertTrue(self.product.desired_published)
        self.assertNotIn('reporterId', result['report'])
        self.assertNotIn('seller@example.test', str(result))

    def test_retry_is_free_without_visibility_request_and_payload_changes_conflict(self):
        reference = uuid.uuid4()
        first = self.submit(reference=reference)
        self.remote.reset_mock()
        retry = self.submit(reference=reference)
        self.assertTrue(retry['ok'])
        self.assertFalse(retry['changed'])
        self.assertEqual(first['report']['id'], retry['report']['id'])
        self.remote.assert_not_called()
        conflict = self.submit(reference=reference, details='Different details')
        self.assertEqual(conflict['errors'][0]['code'], 'CONFLICT')
        self.assertEqual(RateBucket.objects.get().count, 1)
        self.assertEqual(ViolationReport.objects.count(), 1)

    def test_reference_is_scoped_to_reporter(self):
        reference = uuid.uuid4()
        self.submit(reference=reference)
        self.client.force_login(self.other)
        self.assertTrue(self.submit(reference=reference)['ok'])
        self.assertEqual(ViolationReport.objects.count(), 2)

    def test_store_report_uses_public_reference_and_captures_owner_privately(self):
        result = self.submit(kind='STORE', target='00' + str(self.store.pk), reason='FRAUD')
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['report']['targetReference'], str(self.store.pk))
        self.assertEqual(ViolationReport.objects.get().subject_id, self.seller.pk)
        self.remote.assert_not_called()
        self.store.is_suspended = True
        self.store.save()
        self.assertEqual(self.submit(kind='STORE', target=self.store.pk, reason='FRAUD')['errors'][0]['code'], 'NOT_FOUND')

    def test_comment_report_accepts_only_visible_published_content(self):
        self.assertTrue(self.submit(kind='COMMENT', target=self.comment.pk, reason='ABUSE')['ok'])
        self.comment.status = 'PENDING'
        self.comment.save()
        self.assertEqual(self.submit(kind='COMMENT', target=self.comment.pk, reason='ABUSE')['errors'][0]['code'], 'NOT_FOUND')

    def test_hidden_root_and_inactive_author_block_reply_reports(self):
        reply = ProductComment.objects.create(product=self.product, author=self.seller, client_reference=uuid.uuid4(),
                                              parent=self.comment, body='Reply', status='PUBLISHED')
        self.comment.status = 'HIDDEN'
        self.comment.save()
        self.assertEqual(self.submit(kind='COMMENT', target=reply.pk, reason='ABUSE')['errors'][0]['code'], 'NOT_FOUND')
        self.seller.is_active = False
        self.seller.save()
        self.assertEqual(self.submit(kind='COMMENT', target=reply.pk, reason='ABUSE')['errors'][0]['code'], 'NOT_FOUND')

    def test_saleor_failure_is_not_recorded_as_a_success_or_budget_use(self):
        self.remote.side_effect = DomainError(ErrorCode.UPSTREAM_NETWORK)
        result = self.submit()
        self.assertFalse(result['ok'])
        self.assertEqual(result['errors'][0]['code'], 'UPSTREAM_NETWORK')
        self.assertEqual(ViolationReport.objects.count(), 0)
        self.assertEqual(RateBucket.objects.count(), 0)

    def test_missing_or_mismatched_native_product_is_not_accepted(self):
        self.remote.side_effect = None
        self.remote.return_value = {'product': None}
        self.assertEqual(self.submit()['errors'][0]['code'], 'NOT_FOUND')
        self.remote.return_value = {'product': {'id': 'different'}}
        self.assertEqual(self.submit()['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')
        self.assertEqual(ViolationReport.objects.count(), 0)

    def test_unmanaged_native_product_can_be_reported_without_invented_owner(self):
        result = self.submit(target='native-only')
        self.assertTrue(result['ok'])
        self.assertIsNone(ViolationReport.objects.get().subject_id)

    def test_details_are_bounded_normalized_plain_text_and_invalid_input_rolls_back(self):
        self.assertTrue(self.submit(details='  Cafe\u0301\r\n<script>text</script>  ')['ok'])
        self.assertEqual(ViolationReport.objects.get().details, 'Café\n<script>text</script>')
        for details in ('   ', 'bad\x00text', 'x' * 2001):
            self.assertEqual(self.submit(details=details)['errors'][0]['field'], 'details')
        for values in (dict(kind='ACCOUNT'), dict(reason='SPAM'), dict(kind='STORE', target='not-an-id', reason='FRAUD')):
            self.assertEqual(self.submit(**values)['errors'][0]['code'], 'VALIDATION_INVALID')
        self.assertEqual(ViolationReport.objects.count(), 1)

    def test_rate_limit_and_retry_do_not_charge_duplicate_reports(self):
        policy = deepcopy(settings.POLICY)
        policy['moderation']['reports_per_window'] = 1
        reference = uuid.uuid4()
        with self.settings(POLICY=policy):
            self.assertTrue(self.submit(reference=reference)['ok'])
            self.assertTrue(self.submit(reference=reference)['ok'])
            self.assertEqual(self.submit()['errors'][0]['code'], 'RATE_LIMITED')
            RateBucket.objects.update(resets_at=timezone.now() - timedelta(seconds=1))
            self.assertTrue(self.submit()['ok'])

    def test_feature_flag_blocks_new_intake_but_keeps_replay_and_read_access(self):
        reference = uuid.uuid4()
        self.submit(reference=reference)
        policy = deepcopy(settings.POLICY)
        policy['moderation']['enabled'] = False
        with self.settings(POLICY=policy):
            self.assertTrue(self.submit(reference=reference)['ok'])
            self.assertEqual(self.submit()['errors'][0]['code'], 'FEATURE_DISABLED')
            rows = self.api('{myViolationReports{reports{id} hasNextPage}}')['data']['myViolationReports']['reports']
            self.assertEqual(len(rows), 1)
            self.client.force_login(self.admin)
            self.assertTrue(self.review(ViolationReport.objects.get().pk)['ok'])

    def test_owner_queries_do_not_allow_other_reporters_or_public_access(self):
        report_id = self.submit()['report']['id']
        self.client.force_login(self.other)
        self.assertEqual(self.api('{myViolationReports{reports{id}}}')['data']['myViolationReports']['reports'], [])
        result = self.api('query($id:ID!){myViolationReport(id:$id){id details}}', dict(id=report_id))
        self.assertEqual(result['errors'][0]['extensions']['code'], 'NOT_FOUND')
        result = self.api('{myViolationReports{reports{id}}}', client=Client())
        self.assertEqual(result['errors'][0]['extensions']['code'], 'AUTH_REQUIRED')
        self.assertEqual(self.submit(client=Client())['errors'][0]['code'], 'AUTH_REQUIRED')

    def test_admin_role_and_permission_both_required(self):
        row = self.submit()['report']
        self.buyer.user_permissions.add(self.permission)
        for actor in (self.buyer, self.no_permission, self.seller):
            self.client.force_login(actor)
            query = self.api('{adminViolationReports{reports{id details reporterId}}}')
            self.assertEqual(query['errors'][0]['extensions']['code'], 'AUTH_FORBIDDEN')
            self.assertEqual(self.review(row['id'])['errors'][0]['code'], 'AUTH_FORBIDDEN')

    def test_review_revision_history_and_final_state_are_atomic(self):
        row = self.submit()['report']
        self.client.force_login(self.admin)
        self.remote.reset_mock()
        first = self.review(row['id'])
        self.assertEqual(first['report']['revision'], 2)
        self.assertFalse(self.review(row['id'], revision=2)['changed'])
        self.assertEqual(self.review(row['id'])['errors'][0]['field'], 'expectedRevision')
        final = self.review(row['id'], revision=2, status='CONFIRMED', reason='VERIFIED')
        self.assertTrue(final['ok'])
        self.assertEqual(final['report']['revision'], 3)
        self.assertEqual(self.review(row['id'], revision=3)['errors'][0]['code'], 'CONFLICT')
        history = self.api('query($id:ID!){violationReportHistory(reportId:$id){events{actorId status revision reason}}}', dict(id=row['id']))
        events = history['data']['violationReportHistory']['events']
        self.assertEqual([e['revision'] for e in events], [3, 2])
        self.assertEqual(ReportDecision.objects.count(), 2)
        self.remote.assert_not_called()
        self.comment.refresh_from_db()
        self.assertEqual(self.comment.status, 'PUBLISHED')
        self.store.refresh_from_db()
        self.assertFalse(self.store.is_suspended)

    def test_failed_decision_event_rolls_back_case_update(self):
        row = self.submit()['report']
        self.client.force_login(self.admin)
        with patch('apps.moderation.services.ReportDecision.objects.create', side_effect=RuntimeError('private')):
            result = self.api('mutation($id:ID!){reviewViolationReport(id:$id,expectedRevision:1,status:"IN_REVIEW",reason:"TRIAGE"){ok}}', dict(id=row['id']))
        self.assertEqual(result['errors'][0]['extensions']['code'], 'INTERNAL_ERROR')
        saved = ViolationReport.objects.get()
        self.assertEqual((saved.status, saved.revision), ('OPEN', 1))

    def test_review_rejects_reporter_and_known_subject(self):
        self.client.force_login(self.admin)
        row = self.submit()['report']
        self.assertEqual(self.review(row['id'])['errors'][0]['code'], 'AUTH_FORBIDDEN')
        self.client.force_login(self.buyer)
        row = self.submit()['report']
        self.seller.role = 'ADMIN'
        self.seller.save()
        self.seller.user_permissions.add(self.permission)
        self.client.force_login(self.seller)
        self.assertEqual(self.review(row['id'])['errors'][0]['code'], 'AUTH_FORBIDDEN')

    def test_queue_filter_keyset_pagination_and_invalid_values(self):
        for _ in range(3):
            self.submit(kind='STORE', target=self.store.pk, reason='FRAUD')
        self.client.force_login(self.admin)
        query = 'query($before:ID){adminViolationReports(first:2,beforeId:$before,targetKind:"STORE",status:"OPEN"){reports{id reporterId subjectId} hasNextPage endId}}'
        first = self.api(query)['data']['adminViolationReports']
        second = self.api(query, dict(before=first['endId']))['data']['adminViolationReports']
        self.assertTrue(first['hasNextPage'])
        self.assertEqual(len(second['reports']), 1)
        self.assertFalse(second['hasNextPage'])
        self.assertEqual(first['reports'][0]['reporterId'], str(self.buyer.pk))
        for query in ('{adminViolationReports(first:0){reports{id}}}', '{adminViolationReports(status:"BAD"){reports{id}}}',
                      '{adminViolationReports(targetKind:"ACCOUNT"){reports{id}}}', '{myViolationReports(beforeId:"-1"){reports{id}}}'):
            result = self.api(query)
            self.assertEqual(result['errors'][0]['extensions']['code'], 'VALIDATION_INVALID')

    def test_retention_hides_cases_and_cascades_decisions_even_when_disabled(self):
        reference = uuid.uuid4()
        row = self.submit(reference=reference)['report']
        self.client.force_login(self.admin)
        self.review(row['id'])
        ViolationReport.objects.update(created_at=timezone.now() - timedelta(days=181))
        self.assertEqual(self.api('{adminViolationReports{reports{id}}}')['data']['adminViolationReports']['reports'], [])
        history = self.api('query($id:ID!){violationReportHistory(reportId:$id){events{id}}}', dict(id=row['id']))
        self.assertEqual(history['errors'][0]['extensions']['code'], 'NOT_FOUND')
        self.assertEqual(self.review(row['id'], revision=2)['errors'][0]['code'], 'NOT_FOUND')
        self.client.force_login(self.buyer)
        self.assertEqual(self.submit(reference=reference)['errors'][0]['code'], 'REPORT_EXPIRED')
        policy = deepcopy(settings.POLICY)
        policy['moderation']['enabled'] = False
        with self.settings(POLICY=policy):
            self.assertEqual(prune_violation_reports(), 1)
            call_command('prune_violation_reports')
        self.assertEqual(ViolationReport.objects.count(), 0)
        self.assertEqual(ReportDecision.objects.count(), 0)

    def test_database_guards_invalid_status_kind_revision_and_retry_duplicates(self):
        self.submit()
        row = ViolationReport.objects.get()
        for values in (dict(status='INVALID'), dict(target_kind='ACCOUNT'), dict(revision=0)):
            with self.assertRaises(IntegrityError), transaction.atomic():
                ViolationReport.objects.filter(pk=row.pk).update(**values)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ViolationReport.objects.create(reporter=self.buyer, client_reference=row.client_reference,
                target_kind='PRODUCT', target_reference='same', reason='OTHER', details='duplicate')

    def test_public_policy_exposes_only_safe_reporting_settings(self):
        result = self.api('{publicConfig{reporting{enabled detailsMaxLength reportsPerWindow windowSeconds retentionDays}}}', client=Client())
        self.assertEqual(result['data']['publicConfig']['reporting']['retentionDays'], 180)

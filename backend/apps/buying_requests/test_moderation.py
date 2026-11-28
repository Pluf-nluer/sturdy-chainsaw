# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit moderation enforces visibility while preserving lifecycle, consent and source privacy."""
import copy
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.core.errors import DomainError, ErrorCode
from apps.moderation import services as reports
from apps.moderation.models import ViolationReport
from . import moderation as m, services as s, tests as fixture
from .models import BuyingRequest, SellerProposal, BuyingMessageModerationEvent as Event


class BuyingModerationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.BuyingRequestTests.setUpTestData.__func__(cls)
        cls.admin = User.objects.create_user('buying_moderator', 'moderator@example.test', None, display_name='Moderator', role='ADMIN')
        cls.basic = User.objects.create_user('buying_basic', 'basic@example.test', None, display_name='Basic Admin', role='ADMIN')
        cls.permission = Permission.objects.get(content_type__app_label='buying_requests', codename='moderate_buying_messages')
        cls.common = Permission.objects.get(content_type__app_label='moderation', codename='review_violation_reports')
        cls.private = Permission.objects.get(content_type__app_label='moderation', codename='review_proposal_reports')
        cls.admin.user_permissions.add(cls.permission, cls.common, cls.private)

    def setUp(self):
        self.enterContext(self.settings(POLICY=copy.deepcopy(settings.POLICY)))
        settings.POLICY['buying_requests'].update(enabled=True, moderation_enabled=True)
        settings.POLICY['moderation'].update(enabled=True, proposal_reports_enabled=True)
        self.post = BuyingRequest.objects.create(owner=self.buyer, title='Wanted card', body='Buyer public message.')
        self.offer = SellerProposal.objects.create(request=self.post, store=self.store, body='Selected private message.')
        self.other_offer = SellerProposal.objects.create(request=self.post, store=self.other_store, body='Other private message.')

    def req(self, user=None):
        return SimpleNamespace(user=user or self.admin)

    def report(self):
        return reports.report_seller_proposal(SimpleNamespace(context=self.req(self.buyer)), self.offer.pk,
            'FRAUD', 'Please review the selected offer.', uuid.uuid4(), True)[0]

    def decide(self, kind='BUYING_REQUEST', id=None, user=None, **changes):
        values = dict(id=id or self.post.pk, expected_moderation_revision=0, hidden=True, reason='SPAM', client_reference=uuid.uuid4())
        values.update(changes)
        return m.decide(self.req(user), kind, **values)

    def error(self, code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def api(self, user, query, variables=None):
        self.client.force_login(user)
        return self.client.post('/graphql/', dict(query=query, variables=variables or {}), content_type='application/json').json()

    def test_hide_post_enforces_list_detail_and_new_offer_without_mutating_body_or_owner_status(self):
        before = (self.post.body, self.post.title, self.post.status, self.post.revision)
        value, changed = self.decide()
        self.assertTrue(changed); self.assertTrue(value['is_hidden']); self.assertEqual(value['moderation_revision'], 1)
        self.post.refresh_from_db(); self.assertEqual((self.post.body, self.post.title, self.post.status, self.post.revision), before)
        self.assertEqual(s.list_posts(self.req(self.seller))['items'], [])
        self.error(ErrorCode.NOT_FOUND, s.get_post, self.req(self.seller), self.post.pk)
        SellerProposal.objects.filter(pk=self.other_offer.pk).delete()
        self.error(ErrorCode.NOT_FOUND, s.propose, self.req(self.second), self.post.pk, 'New offer')
        self.assertTrue(s.get_post(self.req(self.buyer), self.post.pk)['is_hidden'])
        self.assertEqual(s.list_posts(self.req(self.buyer), mine=True)['items'][0]['body'], self.post.body)

    def test_owner_cannot_unhide_via_publish_replay_or_close(self):
        self.decide()
        value, changed = s.publish(self.req(self.buyer), self.post.title, self.post.body, self.post.client_reference)
        self.assertFalse(changed); self.assertTrue(value['is_hidden'])
        value, _ = s.close(self.req(self.buyer), self.post.pk, 0)
        self.assertEqual(value['status'], 'CLOSED'); self.assertTrue(value['is_hidden'])
        restored, _ = self.decide(expected_moderation_revision=1, hidden=False, reason='APPEAL_ACCEPTED')
        self.assertEqual(restored['status'], 'CLOSED'); self.assertEqual(s.list_posts(self.req(self.seller))['items'], [])

    def test_restore_rechecks_regular_store_and_post_visibility(self):
        self.decide(); self.decide(expected_moderation_revision=1, hidden=False, reason='NO_VIOLATION')
        self.assertEqual(len(s.list_posts(self.req(self.seller))['items']), 1)
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.assertEqual(s.list_posts(self.req(self.seller))['items'], [])
        self.assertEqual(Event.objects.count(), 2)

    def test_role_dedicated_permission_and_self_conflict(self):
        for user in (self.buyer, self.seller, self.basic):
            self.error(ErrorCode.AUTH_FORBIDDEN, self.decide, user=user)
        self.buyer.role = 'ADMIN'; self.buyer.save(); self.buyer.user_permissions.add(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN, self.decide, user=self.buyer)
        self.assertEqual(m.listing(self.req(self.buyer))['items'], [])
        User.objects.filter(pk=self.admin.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED, self.decide)
        self.assertFalse(Event.objects.exists())

    def test_flag_disables_moderator_actions_but_never_removes_hidden_guards(self):
        self.decide(); settings.POLICY['buying_requests']['moderation_enabled'] = False
        self.error(ErrorCode.FEATURE_DISABLED, self.decide, expected_moderation_revision=1, hidden=False, reason='OTHER')
        self.assertEqual(s.list_posts(self.req(self.seller))['items'], [])
        self.assertEqual(s.get_post(self.req(self.buyer), self.post.pk)['moderation_revision'], 1)

    def test_source_moderation_remains_available_when_message_intake_is_disabled(self):
        settings.POLICY['buying_requests']['enabled'] = False
        value, changed = self.decide()
        self.assertTrue(changed); self.assertTrue(value['is_hidden'])

    def test_revision_reason_nonce_and_noop_guards(self):
        for values in ({'expected_moderation_revision': -1}, {'expected_moderation_revision': True}, {'hidden': 1},
                       {'reason': 'NO_VIOLATION'}, {'client_reference': 'invalid'}):
            self.error(ErrorCode.VALIDATION_INVALID, self.decide, **values)
        self.error(ErrorCode.CONFLICT, self.decide, expected_moderation_revision=1)
        self.error(ErrorCode.CONFLICT, self.decide, hidden=False, reason='NO_VIOLATION')
        self.assertFalse(Event.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_old_nonce_does_not_rehide_after_later_restoration(self):
        nonce = uuid.uuid4(); self.decide(client_reference=nonce)
        self.decide(expected_moderation_revision=1, hidden=False, reason='APPEAL_ACCEPTED')
        current, changed = self.decide(client_reference=nonce)
        self.assertFalse(changed); self.assertFalse(current['is_hidden']); self.assertEqual(current['moderation_revision'], 2)
        self.error(ErrorCode.CONFLICT, self.decide, client_reference=nonce, reason='ABUSE')
        self.assertEqual(Event.objects.count(), 2); self.assertEqual(RateBucket.objects.get().count, 2)

    def test_case_finding_never_hides_source_without_explicit_action(self):
        report = self.report()
        reports.decide(self.req(), report.pk, 1, 'CONFIRMED', 'VERIFIED')
        self.offer.refresh_from_db(); self.assertFalse(self.offer.is_hidden); self.assertFalse(Event.objects.exists())
        self.decide(kind='SELLER_PROPOSAL', id=report.pk)
        self.offer.refresh_from_db(); self.assertTrue(self.offer.is_hidden)

    def test_private_action_uses_consented_report_and_never_returns_text_or_participants(self):
        report = self.report(); original = ViolationReport.objects.values().get(pk=report.pk)
        value, _ = self.decide(kind='SELLER_PROPOSAL', id=report.pk)
        self.assertEqual(set(value), {'id', 'kind', 'status', 'is_hidden', 'moderation_revision', 'moderation_reason'})
        self.assertNotIn(self.offer.body, str(value)); self.assertNotIn(self.buyer.email, str(value))
        event = Event.objects.get(); self.assertEqual(event.report_reference, report.pk)
        self.assertNotIn(self.offer.body, str(Event.objects.values().get()))
        self.assertEqual(original, ViolationReport.objects.values().get(pk=report.pk))

    def test_private_hide_filters_recipient_but_sender_keeps_own_state_and_no_new_report(self):
        report = self.report(); self.decide(kind='SELLER_PROPOSAL', id=report.pk)
        received = s.list_proposals(self.req(self.buyer), self.post.pk)['items']
        self.assertEqual([row['id'] for row in received], [self.other_offer.pk])
        sent = s.list_proposals(self.req(self.seller), mine=True)['items'][0]
        self.assertTrue(sent['is_hidden']); self.assertEqual(sent['body'], self.offer.body)
        self.error(ErrorCode.NOT_FOUND, self.report)
        restored, _ = self.decide(kind='SELLER_PROPOSAL', id=report.pk, expected_moderation_revision=1, hidden=False, reason='APPEAL_ACCEPTED')
        self.assertFalse(restored['is_hidden']); self.assertEqual(len(s.list_proposals(self.req(self.buyer), self.post.pk)['items']), 2)

    def test_private_moderator_permission_does_not_grant_inbox_or_bypass_report_permissions(self):
        report = self.report(); self.basic.user_permissions.add(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN, self.decide, kind='SELLER_PROPOSAL', id=report.pk, user=self.basic)
        self.basic.user_permissions.add(self.private)
        self.error(ErrorCode.AUTH_FORBIDDEN, self.decide, kind='SELLER_PROPOSAL', id=report.pk, user=self.basic)
        self.error(ErrorCode.NOT_FOUND, s.list_proposals, self.req(), self.post.pk)

    def test_private_self_review_scope_survives_role_permission_changes(self):
        report = self.report()
        for user in (self.buyer, self.seller):
            user.role = 'ADMIN'; user.save(); user.user_permissions.add(self.permission, self.common, self.private)
            self.error(ErrorCode.NOT_FOUND, self.decide, kind='SELLER_PROPOSAL', id=report.pk, user=user)
        self.assertFalse(Event.objects.exists())

    def test_withdrawal_is_terminal_and_cannot_be_restored_by_moderator(self):
        report = self.report(); self.decide(kind='SELLER_PROPOSAL', id=report.pk)
        s.withdraw(self.req(self.seller), self.offer.pk, 0)
        self.error(ErrorCode.CONFLICT, self.decide, kind='SELLER_PROPOSAL', id=report.pk, expected_moderation_revision=1, hidden=False, reason='OTHER')
        row = next(row for row in s.list_proposals(self.req(self.buyer), self.post.pk)['items'] if row['id'] == self.offer.pk)
        self.assertEqual(row['status'], 'WITHDRAWN'); self.assertIsNone(row['body'])

    def test_expired_wrong_kind_or_removed_source_report_cannot_authorize_private_action_or_history(self):
        report = self.report(); ViolationReport.objects.filter(pk=report.pk).update(private_expires_at=timezone.now())
        self.error(ErrorCode.NOT_FOUND, self.decide, kind='SELLER_PROPOSAL', id=report.pk)
        self.error(ErrorCode.NOT_FOUND, m.history, self.req(), 'SELLER_PROPOSAL', report.pk)
        public, _ = reports.report_buying_request(SimpleNamespace(context=self.req(self.seller)), self.post.pk, 'FRAUD', 'Public concern.', uuid.uuid4())
        self.error(ErrorCode.NOT_FOUND, self.decide, kind='SELLER_PROPOSAL', id=public.pk)
        report = self.report(); self.offer.delete()
        self.error(ErrorCode.NOT_FOUND, self.decide, kind='SELLER_PROPOSAL', id=report.pk)

    def test_private_snapshot_mismatch_blocks_source_operation(self):
        report = self.report(); SellerProposal.objects.filter(pk=self.offer.pk).update(body='Changed outside the immutable API.')
        self.error(ErrorCode.CONFLICT, self.decide, kind='SELLER_PROPOSAL', id=report.pk)
        self.assertFalse(Event.objects.exists())

    def test_public_hide_prevents_new_reports_but_preserves_existing_case(self):
        report, _ = reports.report_buying_request(SimpleNamespace(context=self.req(self.seller)), self.post.pk, 'SPAM', 'Public concern.', uuid.uuid4())
        self.decide()
        self.error(ErrorCode.NOT_FOUND, reports.report_buying_request, SimpleNamespace(context=self.req(self.seller)), self.post.pk, 'SPAM', 'Public concern.', uuid.uuid4())
        self.assertTrue(reports.retained().filter(pk=report.pk).exists())

    def test_audit_failure_rolls_back_visibility_revision_and_budget(self):
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError): self.decide()
        self.post.refresh_from_db(); self.assertFalse(self.post.is_hidden); self.assertEqual(self.post.moderation_revision, 0)
        self.assertFalse(RateBucket.objects.exists())

    def test_independent_admin_budget_rolls_back_rate_limited_restore(self):
        settings.POLICY['buying_requests']['posts_per_window'] = 1
        self.decide()
        self.error(ErrorCode.RATE_LIMITED, self.decide, expected_moderation_revision=1, hidden=False, reason='OTHER')
        self.assertEqual(RateBucket.objects.get().count, 1); self.post.refresh_from_db(); self.assertTrue(self.post.is_hidden)

    def test_cleanup_drops_history_and_nonce_but_preserves_visibility_and_stale_revision_guard(self):
        nonce = uuid.uuid4(); self.decide(client_reference=nonce)
        Event.objects.update(created_at=timezone.now()-timedelta(days=181))
        self.assertEqual(m.history(self.req(), 'BUYING_REQUEST', self.post.pk)['items'], [])
        self.error(ErrorCode.CONFLICT, self.decide, client_reference=nonce)
        settings.POLICY['buying_requests']['moderation_enabled'] = False
        self.assertEqual(m.prune(), 1); self.post.refresh_from_db(); self.assertTrue(self.post.is_hidden)
        settings.POLICY['buying_requests']['moderation_enabled'] = True
        self.error(ErrorCode.CONFLICT, self.decide, client_reference=nonce)

    def test_admin_queue_and_history_page_filters_before_pagination(self):
        self.decide(); self.decide(expected_moderation_revision=1, hidden=False, reason='OTHER')
        page = m.history(self.req(), 'BUYING_REQUEST', self.post.pk, first=1)
        self.assertTrue(page['has_next_page']); self.assertEqual(page['items'][0].revision, 2)
        tail = m.history(self.req(), 'BUYING_REQUEST', self.post.pk, first=1, before_id=page['end_id'])
        self.assertEqual(tail['items'][0].revision, 1)
        self.assertEqual(m.listing(self.req(), hidden=True)['items'], [])
        self.assertEqual(len(m.listing(self.req(), hidden=False)['items']), 1)
        self.error(ErrorCode.VALIDATION_INVALID, m.listing, self.req(), first=0)

    def test_graphql_public_and_private_mutations_history_privacy_and_csrf(self):
        query = 'mutation($id:ID!,$n:UUID!){moderateBuyingRequest(id:$id,expectedModerationRevision:0,hidden:true,reason:"SPAM",clientReference:$n){ok changed target{id kind isHidden moderationRevision} errors{code}}}'
        values = dict(id=self.post.pk, n=str(uuid.uuid4()))
        result = self.api(self.admin, query, values)
        self.assertNotIn('errors', result); self.assertTrue(result['data']['moderateBuyingRequest']['ok'])
        history = self.api(self.admin, '{adminBuyingRequestModeration(id:"%s"){target{isHidden} items{actorId reason revision}}}' % self.post.pk)
        self.assertEqual(history['data']['adminBuyingRequestModeration']['items'][0]['revision'], 1)
        report = self.report()
        query = 'mutation($id:ID!,$n:UUID!){moderateReportedSellerProposal(reportId:$id,expectedModerationRevision:0,hidden:true,reason:"FRAUD",clientReference:$n){ok target{isHidden kind} errors{code}}}'
        values = dict(id=report.pk, n=str(uuid.uuid4()))
        self.assertTrue(self.api(self.admin, query, values)['data']['moderateReportedSellerProposal']['ok'])
        result = self.api(self.admin, '{adminReportedProposalModeration(reportId:"%s"){target{isHidden} items{reason}}}' % report.pk)
        self.assertNotIn(self.offer.body, str(result)); self.assertNotIn(self.other_offer.body, str(result))
        self.assertIn('errors', self.api(self.admin, '{adminReportedProposalModeration(reportId:"%s"){target{body}}}' % report.pk))
        self.assertIn('errors', self.api(self.buyer, '{adminBuyingRequests{items{id}}}'))
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.admin)
        self.assertEqual(csrf.post('/graphql/', dict(query=query, variables=values), content_type='application/json').status_code, 403)

    def test_config_bounds_and_no_native_or_implicit_activity(self):
        import os
        from django.core.exceptions import ImproperlyConfigured
        from apps.core.policy import load_policy
        for variable, value in (('POLICY_BUYING_REQUESTS_MODERATION_ENABLED', 'sometimes'), ('POLICY_BUYING_REQUESTS_MODERATION_RETENTION_DAYS', '0'), ('POLICY_BUYING_REQUESTS_MODERATION_RETENTION_DAYS', '3651')):
            with patch.dict(os.environ, {variable: value}):
                with self.assertRaises(ImproperlyConfigured): load_policy()
        with patch('apps.catalog.schema.saleor_query', side_effect=AssertionError('Unexpected Saleor call')):
            self.decide(); m.history(self.req(), 'BUYING_REQUEST', self.post.pk)

    def test_database_rejects_duplicate_nonce_revision_and_noop_audit(self):
        self.decide(); event = Event.objects.get()
        values = {field: getattr(event, field) for field in ('actor', 'kind', 'target_id', 'report_reference', 'client_reference', 'digest', 'previous_hidden', 'hidden', 'reason', 'revision')}
        with self.assertRaises(IntegrityError), transaction.atomic(): Event.objects.create(**values)
        with self.assertRaises(IntegrityError), transaction.atomic(): Event.objects.filter(pk=event.pk).update(hidden=False)

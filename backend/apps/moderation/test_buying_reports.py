# SPDX-License-Identifier: AGPL-3.0-only
"""Public buying post reports and private recipient-consented proposal sharing."""
import copy
import uuid
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, Permission
from django.db import IntegrityError, transaction
from django.test import Client, TestCase
from apps.accounts.models import User, RateBucket
from apps.buying_requests.models import BuyingRequest, SellerProposal
from apps.buying_requests import tests as fixture
from apps.buying_requests import services as buying
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema
from apps.stores.models import Store
from . import services as s
from .models import ViolationReport as Report, ReportDecision


class BuyingMessageReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        fixture.BuyingRequestTests.setUpTestData.__func__(cls)
        cls.admin = User.objects.create_user('proposal_reviewer', 'reviewer@example.test', None, display_name='Proposal Reviewer', role='ADMIN')
        cls.basic_admin = User.objects.create_user('public_reviewer', 'public@example.test', None, display_name='Public Reviewer', role='ADMIN')
        cls.common = Permission.objects.get(content_type__app_label='moderation', codename='review_violation_reports')
        cls.private = Permission.objects.get(content_type__app_label='moderation', codename='review_proposal_reports')
        cls.admin.user_permissions.add(cls.common, cls.private)
        cls.basic_admin.user_permissions.add(cls.common)

    def setUp(self):
        self.enterContext(self.settings(POLICY=copy.deepcopy(settings.POLICY)))
        settings.POLICY['moderation'].update(enabled=True, proposal_reports_enabled=True)
        settings.POLICY['buying_requests']['enabled'] = True
        self.post = BuyingRequest.objects.create(owner=self.buyer, title='Wanted card', body='Unshared buyer context.')
        self.proposal = SellerProposal.objects.create(request=self.post, store=self.store, body='Suspicious private seller message.')
        self.second_proposal = SellerProposal.objects.create(request=self.post, store=self.other_store, body='Unshared other seller message.')

    def info(self, user=None):
        return SimpleNamespace(context=SimpleNamespace(user=user or self.buyer))

    def error(self, code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def proposal_report(self, user=None, **changes):
        values = dict(proposal_id=self.proposal.pk, share_proposal_details=True, reason='FRAUD',
                      details='Please review this received offer.', client_reference=uuid.uuid4())
        values.update(changes)
        return s.report_seller_proposal(self.info(user), **values)

    def post_report(self, user=None, **changes):
        values = dict(request_id=self.post.pk, reason='FRAUD', details='Please review this public buying post.', client_reference=uuid.uuid4())
        values.update(changes)
        return s.report_buying_request(self.info(user or self.seller), **values)

    def api(self, user, query, variables=None):
        self.client.force_login(user)
        return self.client.post('/graphql/', dict(query=query, variables=variables or {}), content_type='application/json').json()

    def test_seller_reports_public_post_without_copying_body_or_selecting_buyer(self):
        row, changed = self.post_report()
        self.assertTrue(changed)
        self.assertEqual((row.target_kind, row.target_reference, row.subject_id), ('BUYING_REQUEST', str(self.post.pk), self.buyer.pk))
        self.assertEqual(row.source_context, dict(source_kind='BUYING_REQUEST', source_reference=str(self.post.pk), source_revision=0))
        self.assertIsNone(row.private_expires_at)
        self.assertNotIn(self.post.body, str(row.source_context))

    def test_post_requires_public_open_active_source_and_not_own(self):
        self.error(ErrorCode.AUTH_FORBIDDEN, self.post_report, user=self.buyer)
        self.post.status = 'CLOSED'; self.post.save()
        self.error(ErrorCode.NOT_FOUND, self.post_report)
        self.post.status = 'OPEN'; self.post.save()
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.error(ErrorCode.NOT_FOUND, self.post_report)
        self.assertFalse(Report.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_recipient_explicitly_shares_only_one_selected_message(self):
        row, changed = self.proposal_report()
        self.assertTrue(changed); self.assertEqual(row.target_kind, 'SELLER_PROPOSAL')
        self.assertEqual(row.subject_id, self.seller.pk); self.assertIsNone(row.source_actor_id)
        context = row.source_context
        self.assertEqual(set(context), {'source_kind', 'proposal_id', 'request_id', 'source_revision', 'body', 'sharing_consent', 'sharing_expires_at'})
        self.assertEqual(context['body'], self.proposal.body); self.assertTrue(context['sharing_consent'])
        self.assertEqual(context['sharing_expires_at'], row.private_expires_at.isoformat())
        for text in (self.post.body, self.second_proposal.body, self.buyer.email, self.seller.email):
            self.assertNotIn(text, str(context))

    def test_consent_requires_literal_true_and_generic_mutation_cannot_bypass(self):
        for consent in (False, None, 1, 'true'):
            self.error(ErrorCode.REPORT_MESSAGE_CONSENT_REQUIRED, self.proposal_report, share_proposal_details=consent)
        self.error(ErrorCode.REPORT_MESSAGE_CONSENT_REQUIRED, s.submit, self.info(), 'SELLER_PROPOSAL', str(self.proposal.pk), 'FRAUD', 'Review offer.', uuid.uuid4())
        self.assertFalse(Report.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_sender_other_seller_other_buyer_and_admin_have_no_recipient_bypass(self):
        for user in (self.seller, self.second, self.other, self.admin):
            self.error(ErrorCode.NOT_FOUND, self.proposal_report, user=user)
        self.error(ErrorCode.NOT_FOUND, self.proposal_report, proposal_id=999999)
        self.assertFalse(Report.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_withdrawn_message_cannot_be_recovered_into_new_report(self):
        buying.withdraw(self.info(self.seller).context, self.proposal.pk, 0)
        self.error(ErrorCode.NOT_FOUND, self.proposal_report)
        self.assertFalse(Report.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_closed_post_recipient_still_has_access_to_active_received_offer(self):
        buying.close(self.info().context, self.post.pk, 0)
        row, _ = self.proposal_report()
        self.assertEqual(row.source_context['body'], self.proposal.body)
        self.assertEqual(BuyingRequest.objects.get(pk=self.post.pk).status, 'CLOSED')

    def test_hidden_or_ineligible_store_cannot_share_new_message(self):
        for changes in ({'is_active': False}, {'is_suspended': True}):
            Store.objects.filter(pk=self.store.pk).update(**changes)
            self.error(ErrorCode.NOT_FOUND, self.proposal_report)
            Store.objects.filter(pk=self.store.pk).update(is_active=True, is_suspended=False)
        User.objects.filter(pk=self.seller.pk).update(role='CUSTOMER')
        self.error(ErrorCode.NOT_FOUND, self.proposal_report)
        User.objects.filter(pk=self.seller.pk).update(role='SELLER', is_active=False)
        self.error(ErrorCode.NOT_FOUND, self.proposal_report)
        self.assertFalse(RateBucket.objects.exists())

    def test_new_intake_requires_both_feature_gates(self):
        settings.POLICY['moderation']['proposal_reports_enabled'] = False
        self.error(ErrorCode.FEATURE_DISABLED, self.proposal_report)
        settings.POLICY['moderation']['proposal_reports_enabled'] = True
        settings.POLICY['buying_requests']['enabled'] = False
        self.error(ErrorCode.FEATURE_DISABLED, self.proposal_report)
        self.error(ErrorCode.FEATURE_DISABLED, self.post_report)
        settings.POLICY['buying_requests']['enabled'] = True
        settings.POLICY['moderation']['enabled'] = False
        self.error(ErrorCode.FEATURE_DISABLED, self.proposal_report)
        self.assertFalse(RateBucket.objects.exists())

    def test_retry_after_withdrawal_and_disabled_gates_preserves_consented_snapshot(self):
        nonce = uuid.uuid4(); row, _ = self.proposal_report(client_reference=nonce)
        buying.withdraw(self.info(self.seller).context, self.proposal.pk, 0)
        settings.POLICY['moderation'].update(enabled=False, proposal_reports_enabled=False)
        settings.POLICY['buying_requests']['enabled'] = False
        same, changed = self.proposal_report(client_reference=nonce)
        self.assertFalse(changed); self.assertEqual(row.pk, same.pk); self.assertEqual(same.source_context['body'], self.proposal.body)
        self.error(ErrorCode.CONFLICT, self.proposal_report, client_reference=nonce, details='Changed allegation.')
        self.error(ErrorCode.REPORT_MESSAGE_CONSENT_REQUIRED, self.proposal_report, client_reference=nonce, share_proposal_details=False)
        self.assertEqual(RateBucket.objects.get().count, 1)

    def test_public_post_retry_after_closure_uses_original_context(self):
        nonce = uuid.uuid4(); row, _ = self.post_report(client_reference=nonce)
        buying.close(self.info().context, self.post.pk, 0)
        same, changed = self.post_report(client_reference=nonce)
        self.assertFalse(changed); self.assertEqual(same.source_context, row.source_context)
        self.error(ErrorCode.NOT_FOUND, self.post_report)

    def test_basic_reviewer_cannot_list_read_history_or_decide_private_message(self):
        certificate_permission = Permission.objects.get(content_type__app_label='moderation', codename='review_certificate_reports')
        self.basic_admin.user_permissions.add(certificate_permission)
        row, _ = self.proposal_report()
        result = self.api(self.basic_admin, '{adminViolationReports{reports{id sourceContext}}}')
        self.assertEqual(result['data']['adminViolationReports']['reports'], [])
        for query, code in (
            ('{adminViolationReports(targetKind:"SELLER_PROPOSAL"){reports{id}}}', 'AUTH_FORBIDDEN'),
            ('{adminViolationReport(id:"%s"){sourceContext}}' % row.pk, 'NOT_FOUND'),
            ('{violationReportHistory(reportId:"%s"){events{id}}}' % row.pk, 'NOT_FOUND')):
            self.assertEqual(self.api(self.basic_admin, query)['errors'][0]['extensions']['code'], code)
        self.error(ErrorCode.AUTH_FORBIDDEN, s.decide, self.info(self.basic_admin).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')

    def test_public_reviewer_can_review_post_but_subject_and_reporter_cannot(self):
        row, _ = self.post_report()
        for user in (self.buyer, self.seller):
            User.objects.filter(pk=user.pk).update(role='ADMIN'); user.refresh_from_db(); user.user_permissions.add(self.common, self.private)
            self.assertFalse(s.review_scope(user).filter(pk=row.pk).exists())
            self.error(ErrorCode.AUTH_FORBIDDEN, s.decide, self.info(user).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')
        reviewed, changed = s.decide(self.info(self.basic_admin).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')
        self.assertTrue(changed); self.assertEqual(reviewed.status, 'CONFIRMED')

    def test_private_permission_does_not_override_conflict_or_common_permission(self):
        row, _ = self.proposal_report()
        for user in (self.buyer, self.seller):
            User.objects.filter(pk=user.pk).update(role='ADMIN'); user.refresh_from_db(); user.user_permissions.add(self.common, self.private)
            self.assertFalse(s.review_scope(user).filter(pk=row.pk).exists())
            self.error(ErrorCode.AUTH_FORBIDDEN, s.decide, self.info(user).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')
        self.admin.user_permissions.remove(self.common)
        self.error(ErrorCode.AUTH_FORBIDDEN, s.decide, self.info(self.admin).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')

    def test_review_is_atomic_and_does_not_hide_message_post_or_suspend_accounts(self):
        row, _ = self.proposal_report()
        before = SellerProposal.objects.values().get(pk=self.proposal.pk)
        with patch.object(ReportDecision.objects, 'create', side_effect=RuntimeError('audit unavailable')):
            with self.assertRaises(RuntimeError):
                s.decide(self.info(self.admin).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')
        self.assertEqual(Report.objects.get().revision, 1); self.assertFalse(ReportDecision.objects.exists())
        reviewed, _ = s.decide(self.info(self.admin).context, row.pk, 1, 'CONFIRMED', 'VERIFIED')
        self.assertEqual(reviewed.status, 'CONFIRMED'); self.assertEqual(ReportDecision.objects.count(), 1)
        self.assertEqual(before, SellerProposal.objects.values().get(pk=self.proposal.pk))
        self.assertTrue(User.objects.get(pk=self.seller.pk).is_active); self.assertFalse(Store.objects.get(pk=self.store.pk).is_suspended)
        self.assertEqual(BuyingRequest.objects.get(pk=self.post.pk).status, 'OPEN')

    def test_fixed_expiry_cannot_be_revived_and_cleanup_cascades_decisions_only(self):
        row, _ = self.proposal_report(); s.decide(self.info(self.admin).context, row.pk, 1, 'IN_REVIEW', 'TRIAGE')
        settings.POLICY['moderation']['retention_days'] = 3650
        with patch('apps.moderation.services.timezone.now', return_value=row.private_expires_at):
            self.assertFalse(s.retained().filter(pk=row.pk).exists())
            self.error(ErrorCode.REPORT_EXPIRED, self.proposal_report, client_reference=row.client_reference)
            self.assertEqual(s.prune(), 1)
        self.assertFalse(ReportDecision.objects.exists()); self.assertTrue(SellerProposal.objects.filter(pk=self.proposal.pk).exists())

    def test_failed_intake_rolls_back_shared_budget_and_sensitive_snapshot(self):
        with patch.object(Report.objects, 'create', side_effect=RuntimeError('case unavailable')):
            with self.assertRaises(RuntimeError): self.proposal_report()
        self.assertFalse(Report.objects.exists()); self.assertFalse(RateBucket.objects.exists())
        settings.POLICY['moderation']['reports_per_window'] = 1
        self.proposal_report()
        self.error(ErrorCode.RATE_LIMITED, s.report_store_owner, self.info(), self.store.pk, 'FRAUD', 'Store concern.', uuid.uuid4())
        self.assertEqual(RateBucket.objects.get().count, 1)

    def test_database_requires_private_deadline_and_forbids_one_on_public_case(self):
        private, _ = self.proposal_report(); public, _ = self.post_report()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.filter(pk=private.pk).update(private_expires_at=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Report.objects.filter(pk=public.pk).update(private_expires_at=private.private_expires_at)

    def test_invalid_input_and_inactive_actor_never_consume_budget(self):
        for identity in ('0', '-1', '9'*20, 'https://example.test/message', '١'):
            self.error(ErrorCode.VALIDATION_INVALID, self.proposal_report, proposal_id=identity)
        self.error(ErrorCode.VALIDATION_INVALID, self.proposal_report, reason='COUNTERFEIT')
        self.error(ErrorCode.VALIDATION_INVALID, self.proposal_report, details='\ud800')
        self.error(ErrorCode.AUTH_REQUIRED, self.proposal_report, user=AnonymousUser())
        User.objects.filter(pk=self.buyer.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED, self.proposal_report)
        self.assertFalse(RateBucket.objects.exists())

    def test_graphql_required_consent_owner_only_projection_and_public_reporting(self):
        query = 'mutation($id:ID!,$n:UUID!){reportReceivedSellerProposal(proposalId:$id,shareProposalDetails:true,reason:"FRAUD",details:"Review received message.",clientReference:$n){ok report{id targetKind sourceContext privateExpiresAt} errors{code}}}'
        values = dict(id=str(self.proposal.pk), n=str(uuid.uuid4()))
        result = self.api(self.buyer, query, values)
        self.assertNotIn('errors', result); report = result['data']['reportReceivedSellerProposal']['report']
        self.assertEqual(report['targetKind'], 'SELLER_PROPOSAL'); self.assertIsNotNone(report['privateExpiresAt'])
        for user in (self.other, self.seller):
            result = self.api(user, '{myViolationReport(id:"%s"){sourceContext}}' % report['id'])
            self.assertEqual(result['errors'][0]['extensions']['code'], 'NOT_FOUND'); self.assertNotIn(self.proposal.body, str(result))
        self.assertIn('errors', self.api(self.buyer, '{myViolationReport(id:"%s"){subjectId reporterId}}' % report['id']))
        self.assertIn('errors', self.api(self.buyer, query.replace('shareProposalDetails:true,', ''), values))
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.buyer)
        self.assertEqual(csrf.post('/graphql/', dict(query=query, variables=values), content_type='application/json').status_code, 403)
        query = 'mutation($id:ID!,$n:UUID!){reportBuyingRequest(requestId:$id,reason:"FRAUD",details:"Review public post.",clientReference:$n){ok report{targetKind} errors{code}}}'
        self.assertTrue(self.api(self.seller, query, dict(id=self.post.pk, n=str(uuid.uuid4())))['data']['reportBuyingRequest']['ok'])

    def test_public_config_exposes_effective_gate_and_rejects_invalid_boolean_config(self):
        import os
        from django.core.exceptions import ImproperlyConfigured
        from apps.core.policy import load_policy
        query = '{publicConfig{reporting{proposalReportsEnabled}}}'
        self.assertTrue(schema.execute(query).data['publicConfig']['reporting']['proposalReportsEnabled'])
        settings.POLICY['buying_requests']['enabled'] = False
        self.assertFalse(schema.execute(query).data['publicConfig']['reporting']['proposalReportsEnabled'])
        with patch.dict(os.environ, {'POLICY_MODERATION_PROPOSAL_REPORTS_ENABLED': 'sometimes'}):
            with self.assertRaises(ImproperlyConfigured): load_policy()

    def test_history_survives_source_deletion_without_native_or_activity_calls(self):
        with patch('apps.catalog.schema.saleor_query', side_effect=AssertionError('Unexpected native request')):
            row, _ = self.proposal_report()
            self.post.delete()
            result = self.api(self.admin, '{adminViolationReport(id:"%s"){sourceContext}}' % row.pk)
            self.assertEqual(result['data']['adminViolationReport']['sourceContext']['body'], self.proposal.body)
            self.assertTrue(Report.objects.filter(pk=row.pk).exists())

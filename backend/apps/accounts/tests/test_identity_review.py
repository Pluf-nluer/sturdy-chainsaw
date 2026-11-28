# SPDX-License-Identifier: AGPL-3.0-only
"""Manual identity review privacy, transitions, retry, retention and atomicity."""
import uuid
from copy import deepcopy
from datetime import timedelta
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission, AnonymousUser
from django.db import IntegrityError, transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, IdentitySubmission as Submission, IdentitySubmissionEvent as Event
from apps.accounts import identity_review as service
from apps.core.errors import DomainError


class IdentityReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('identityowner', 'identity@example.test', 'Example-Password#2026', display_name='Owner')
        cls.other = User.objects.create_user('identityother', 'other@example.test', 'Example-Password#2026', display_name='Other')
        cls.admin = User.objects.create_user('identityadmin', 'admin@example.test', 'Example-Password#2026', display_name='Admin', role='ADMIN')
        cls.admin.user_permissions.add(*Permission.objects.filter(codename__in=['view_identity_submissions', 'review_identity_submissions'], content_type__app_label='accounts'))

    def setUp(self):
        policy = deepcopy(settings.POLICY)
        policy['identity_review']['enabled'] = True
        self.override = self.settings(POLICY=policy)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def request(self, user=None):
        from types import SimpleNamespace
        return SimpleNamespace(user=user or self.owner)

    def submit(self, user=None, **changes):
        values = dict(client_reference=uuid.uuid4(), legal_name='Example Owner', country='VN', evidence_reference=uuid.uuid4(), consent=True)
        values.update(changes)
        return service.submit(self.request(user), **values)

    def review(self, row, action='APPROVED', **changes):
        values = dict(id=row['id'], client_reference=uuid.uuid4(), expected_revision=row['revision'], action=action, text='Evidence checked through the private operator channel.', evidence_checked=True)
        values.update(changes)
        return service.transition(self.request(self.admin), **values)

    def assert_code(self, code, fn, *args, **kwargs):
        with self.assertRaises(DomainError) as caught:
            fn(*args, **kwargs)
        self.assertEqual(caught.exception.code.value, code)

    def test_submit_consent_private_detail_and_summary_redaction(self):
        row, changed = self.submit()
        self.assertTrue(changed)
        self.assertEqual(row['status'], 'PENDING')
        self.assertEqual(row['revision'], 0)
        self.assertEqual(len(row['events']), 1)
        self.assertIsNone(row['events'][0]['actor_id'])
        self.assertNotIn('owner_id', row)
        summary = service.listing(self.request())['submissions'][0]
        for field in ('legal_name', 'country', 'evidence_reference', 'events'):
            self.assertNotIn(field, summary)
        self.assertFalse(row['official_identity_verified'])
        self.assert_code('VALIDATION_REQUIRED', self.submit, user=self.other, consent=False)

    def test_other_owner_even_staff_cannot_read_or_withdraw(self):
        row, _ = self.submit()
        self.other.is_staff = True
        self.other.save(update_fields=['is_staff'])
        self.assert_code('NOT_FOUND', service.readable, self.request(self.other), row['id'])
        self.assertEqual(service.listing(self.request(self.other))['submissions'], [])
        self.assert_code('NOT_FOUND', service.transition, self.request(self.other), row['id'], uuid.uuid4(), 0, 'WITHDRAWN')

    def test_dedicated_permissions_separate_view_and_review(self):
        row, _ = self.submit()
        self.admin.user_permissions.clear()
        self.admin.user_permissions.add(Permission.objects.get(codename='view_platform_accounts', content_type__app_label='accounts'))
        self.assert_code('AUTH_FORBIDDEN', service.listing, self.request(self.admin), admin=True)
        self.assert_code('AUTH_FORBIDDEN', self.review, row)
        self.admin.user_permissions.add(Permission.objects.get(codename='view_identity_submissions', content_type__app_label='accounts'))
        self.assertEqual(service.readable(self.request(self.admin), row['id'], admin=True)['owner_id'], self.owner.pk)
        self.assert_code('AUTH_FORBIDDEN', self.review, row)
        self.admin.user_permissions.clear()
        self.admin.user_permissions.add(Permission.objects.get(codename='review_identity_submissions', content_type__app_label='accounts'))
        self.assert_code('AUTH_FORBIDDEN', service.listing, self.request(self.admin), admin=True)
        self.assertTrue(self.review(row)[1])

    def test_non_admin_permission_cannot_review(self):
        row, _ = self.submit()
        self.other.user_permissions.add(*Permission.objects.filter(codename__in=['view_identity_submissions', 'review_identity_submissions'], content_type__app_label='accounts'))
        self.assert_code('AUTH_FORBIDDEN', service.listing, self.request(self.other), admin=True)
        self.assert_code('AUTH_FORBIDDEN', service.transition, self.request(self.other), row['id'], uuid.uuid4(), 0, 'APPROVED', text='Checked', evidence_checked=True)

    def test_self_review_blocked_after_role_change(self):
        row, _ = self.submit()
        self.owner.role = 'ADMIN'
        self.owner.is_superuser = True
        self.owner.save(update_fields=['role', 'is_superuser'])
        self.assert_code('AUTH_FORBIDDEN', service.transition, self.request(), row['id'], uuid.uuid4(), 0, 'APPROVED', text='Checked', evidence_checked=True)

    def test_needs_info_resubmit_keeps_immutable_versions(self):
        row, _ = self.submit()
        row, _ = self.review(row, 'NEEDS_INFO', text='Please correct the name.')
        next_evidence = uuid.uuid4()
        row, changed = service.transition(self.request(), row['id'], uuid.uuid4(), 1, 'RESUBMITTED', fields=dict(legal_name='Corrected Owner', country='VN', evidence_reference=next_evidence))
        self.assertTrue(changed)
        self.assertEqual(row['status'], 'PENDING')
        self.assertEqual(row['events'][0]['legal_name'], 'Example Owner')
        self.assertEqual(row['events'][2]['legal_name'], 'Corrected Owner')
        self.assertEqual(str(row['evidence_reference']), str(next_evidence))
        row, _ = self.review(row)
        self.assertEqual(row['status'], 'APPROVED')
        self.assertEqual(row['revision'], 3)

    def test_approval_requires_explicit_evidence_check(self):
        row, _ = self.submit()
        self.assert_code('VALIDATION_REQUIRED', self.review, row, evidence_checked=False)
        self.assertEqual(Event.objects.count(), 1)

    def test_approval_does_not_change_user_flags_role_or_session(self):
        row, _ = self.submit()
        before = User.objects.filter(pk=self.owner.pk).values().get()
        self.review(row)
        self.assertEqual(before, User.objects.filter(pk=self.owner.pk).values().get())
        self.assertEqual(Submission.objects.get().status, 'APPROVED')

    def test_submit_nonce_same_payload_and_conflicting_replay(self):
        nonce, evidence = uuid.uuid4(), uuid.uuid4()
        first, _ = self.submit(client_reference=nonce, evidence_reference=evidence)
        same, changed = self.submit(client_reference=nonce, evidence_reference=evidence)
        self.assertFalse(changed)
        self.assertEqual(first['id'], same['id'])
        self.assert_code('CONFLICT', self.submit, client_reference=nonce, evidence_reference=evidence, legal_name='Changed Owner')
        self.assertEqual(Submission.objects.count(), 1)

    def test_review_nonce_stale_revision_retry_and_conflicting_replay(self):
        row, _ = self.submit()
        nonce = uuid.uuid4()
        self.review(row, client_reference=nonce)
        self.assertFalse(self.review(row, client_reference=nonce)[1])
        self.assert_code('CONFLICT', self.review, row, client_reference=nonce, text='Different message')
        self.assert_code('CONFLICT', self.review, row)
        self.assertEqual(Event.objects.count(), 2)

    def test_retry_cross_actor_conflicts(self):
        row, _ = self.submit()
        nonce = uuid.uuid4()
        service.transition(self.request(), row['id'], nonce, 0, 'WITHDRAWN')
        self.assert_code('CONFLICT', self.review, row, 'REJECTED', client_reference=nonce)

    def test_terminal_states_never_reopened_and_new_rejected_case_allowed(self):
        row, _ = self.submit()
        rejected, _ = self.review(row, 'REJECTED')
        self.assert_code('IDENTITY_STATE', self.review, rejected)
        self.assert_code('IDENTITY_STATE', service.transition, self.request(), row['id'], uuid.uuid4(), 1, 'WITHDRAWN')
        self.assertTrue(self.submit()[1])

    def test_open_and_approved_submissions_block_duplicate_new_cases(self):
        row, _ = self.submit()
        self.assert_code('IDENTITY_STATE', self.submit)
        self.review(row)
        self.assert_code('IDENTITY_STATE', self.submit)

    def test_owner_withdraw_idempotency(self):
        row, _ = self.submit()
        nonce = uuid.uuid4()
        out, changed = service.transition(self.request(), row['id'], nonce, 0, 'WITHDRAWN')
        self.assertTrue(changed)
        self.assertEqual(out['status'], 'WITHDRAWN')
        self.assertFalse(service.transition(self.request(), row['id'], nonce, 0, 'WITHDRAWN')[1])
        self.assertTrue(self.submit()[1])

    def test_expiry_hides_pii_blocks_actions_and_releases_open_slot(self):
        row, _ = self.submit()
        Submission.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assert_code('IDENTITY_EXPIRED', service.readable, self.request(), row['id'])
        self.assert_code('IDENTITY_EXPIRED', self.review, row)
        self.assertEqual(service.listing(self.request())['submissions'], [])
        self.assertTrue(self.submit()[1])
        self.assertEqual(Submission.objects.get(pk=row['id']).status, 'EXPIRED')

    def test_bounded_cleanup_removes_events_including_pending_but_keeps_users(self):
        row, _ = self.submit()
        self.submit(user=self.other)
        Submission.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        settings.POLICY['identity_review']['cleanup_batch_size'] = 1
        self.assertEqual(service.prune(), 1)
        self.assertEqual(Submission.objects.count(), 1)
        self.assertEqual(Event.objects.count(), 1)
        self.assertEqual(service.prune(), 1)
        self.assertEqual(Event.objects.count(), 0)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())

    def test_live_cleanup_no_op(self):
        self.submit()
        self.assertEqual(service.prune(), 0)
        self.assertEqual(Event.objects.count(), 1)

    def test_limits_do_not_mutate_data(self):
        settings.POLICY['identity_review']['max_submissions_per_user'] = 1
        row, _ = self.submit()
        self.review(row, 'REJECTED')
        self.assert_code('IDENTITY_LIMIT', self.submit)
        self.assertEqual(Submission.objects.count(), 1)
        row, _ = self.submit(user=self.other)
        settings.POLICY['identity_review']['max_updates'] = 1
        row, _ = self.review(row, 'NEEDS_INFO')
        self.assert_code('IDENTITY_LIMIT', service.transition, self.request(self.other), row['id'], uuid.uuid4(), 1, 'RESUBMITTED', fields=dict(legal_name='Owner', country='VN', evidence_reference=uuid.uuid4()))
        self.assertEqual(Submission.objects.get(pk=row['id']).revision, 1)

    def test_validation_no_raw_urls_document_numbers_or_control_chars(self):
        for fields in [dict(legal_name=''), dict(legal_name='X'*151), dict(legal_name='Name\x00'), dict(country='vn'), dict(country='Vietnam'), dict(evidence_reference='https://example.test/proof')]:
            self.assert_code('VALIDATION_INVALID', self.submit, **fields)
        row, _ = self.submit()
        self.assert_code('VALIDATION_INVALID', self.review, row, text='')
        self.assert_code('VALIDATION_INVALID', self.review, row, text='X'*1001)
        self.assert_code('VALIDATION_INVALID', self.review, row, expected_revision=-1)

    def test_auth_enabled_and_active_gates(self):
        self.assert_code('AUTH_REQUIRED', service.listing, self.request(AnonymousUser()))
        self.owner.is_active = False
        self.owner.save(update_fields=['is_active'])
        self.assert_code('AUTH_REQUIRED', self.submit)
        settings.POLICY['identity_review']['enabled'] = False
        self.assert_code('FEATURE_DISABLED', service.listing, self.request(self.other))

    def test_inactive_target_cannot_be_approved(self):
        row, _ = self.submit()
        User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.assert_code('AUTH_FORBIDDEN', self.review, row)

    def test_state_and_event_rollback_together(self):
        row, _ = self.submit()
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):
                self.review(row)
        self.assertEqual(Submission.objects.get().status, 'PENDING')
        self.assertEqual(Event.objects.count(), 1)
        with patch.object(Event.objects, 'create', side_effect=RuntimeError('Simulated audit failure')):
            with self.assertRaises(RuntimeError):
                self.submit(user=self.other)
        self.assertEqual(Submission.objects.count(), 1)

    def test_db_unique_open_constraint(self):
        self.submit()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Submission.objects.create(owner=self.owner, client_reference=uuid.uuid4(), request_digest='x'*64, legal_name='Duplicate', country='VN', evidence_reference=uuid.uuid4(), expires_at=timezone.now()+timedelta(days=1))

    def test_uuid_cursor_status_filter_and_list_privacy(self):
        self.submit()
        self.submit(user=self.other)
        settings.POLICY['identity_review']['page_size'] = 1
        page = service.listing(self.request(self.admin), admin=True, status='PENDING')
        self.assertTrue(page['has_next_page'])
        second = service.listing(self.request(self.admin), admin=True, before_id=page['end_id'])
        self.assertFalse(second['has_next_page'])
        self.assertNotEqual(page['submissions'][0]['id'], second['submissions'][0]['id'])
        self.assert_code('VALIDATION_INVALID', service.listing, self.request(), before_id='bad')
        self.assert_code('VALIDATION_INVALID', service.listing, self.request(), status='ALL')

    def call(self, query, variables=None, user=None):
        client = Client()
        client.force_login(user or self.owner)
        return client.post('/graphql/', {'query':query, 'variables':variables or {}}, content_type='application/json').json()

    def test_graphql_submission_private_projection_and_review(self):
        result = self.call('mutation($r:UUID!,$e:UUID!){submitMyIdentity(clientReference:$r,legalName:"Example Owner",country:"VN",evidenceReference:$e,consent:true){ok submission{id revision source officialIdentityVerified events{actorId}} errors{code}}}', dict(r=str(uuid.uuid4()),e=str(uuid.uuid4())))
        value = result['data']['submitMyIdentity']
        self.assertTrue(value['ok'])
        id = value['submission']['id']
        self.assertFalse(value['submission']['officialIdentityVerified'])
        self.assertEqual(value['submission']['events'], [{'actorId':None}])
        out = self.call('mutation($id:UUID!,$r:UUID!){reviewIdentitySubmission(id:$id,clientReference:$r,expectedRevision:0,decision:"APPROVED",message:"Evidence checked privately.",evidenceChecked:true){ok submission{status ownerId} errors{code}}}', dict(id=id,r=str(uuid.uuid4())), self.admin)
        self.assertTrue(out['data']['reviewIdentitySubmission']['ok'])
        private = self.call('query($id:UUID!){myIdentitySubmission(id:$id){legalName}}', dict(id=id), self.other)
        self.assertEqual(private['errors'][0]['extensions']['code'], 'NOT_FOUND')
        summaries = self.call('{myIdentitySubmissions{submissions{legalName evidenceReference events{message}}}}')
        self.assertEqual(summaries['data']['myIdentitySubmissions']['submissions'], [{'legalName':None,'evidenceReference':None,'events':None}])

    def test_graphql_reviewer_cannot_call_owner_actions_via_decision(self):
        row, _ = self.submit()
        out = self.call('mutation($id:UUID!,$r:UUID!){reviewIdentitySubmission(id:$id,clientReference:$r,expectedRevision:0,decision:"WITHDRAWN",message:"Invalid action",evidenceChecked:false){ok errors{code}}}',dict(id=str(row['id']),r=str(uuid.uuid4())),self.admin)
        self.assertEqual(out['data']['reviewIdentitySubmission']['errors'][0]['code'], 'VALIDATION_INVALID')
        self.assertEqual(Submission.objects.get().status, 'PENDING')

    def test_graphql_csrf_and_public_policy(self):
        client=Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        response=client.post('/graphql/', {'query':'mutation{logout{ok}}'}, content_type='application/json')
        self.assertEqual(response.status_code,403)
        config = self.call('{publicConfig{identityReview{enabled retentionDays messageMaxLength}}}')
        self.assertEqual(config['data']['publicConfig']['identityReview'], dict(enabled=True,retentionDays=90,messageMaxLength=1000))

    def test_owner_can_withdraw_at_update_cap(self):
        row, _ = self.submit()
        settings.POLICY['identity_review']['max_updates'] = 1
        row, _ = self.review(row, 'NEEDS_INFO')
        row, changed = service.transition(self.request(), row['id'], uuid.uuid4(), 1, 'WITHDRAWN')
        self.assertTrue(changed)
        self.assertEqual(row['revision'], 2)
        self.assertEqual(Event.objects.count(), 3)

    def test_resubmit_retry_never_rewrites_snapshot_or_extends_retention(self):
        row, _ = self.submit()
        expires = row['expires_at']
        row, _ = self.review(row, 'NEEDS_INFO')
        nonce = uuid.uuid4()
        fields = dict(legal_name='Corrected Owner', country='VN', evidence_reference=uuid.uuid4())
        out, _ = service.transition(self.request(), row['id'], nonce, 1, 'RESUBMITTED', fields=fields)
        self.assertFalse(service.transition(self.request(), row['id'], nonce, 1, 'RESUBMITTED', fields=fields)[1])
        self.assertEqual(out['expires_at'], expires)
        self.assertEqual(Event.objects.count(), 3)
        self.assert_code('CONFLICT', service.transition, self.request(), row['id'], nonce, 1, 'RESUBMITTED', fields={**fields, 'legal_name':'Different'})

    def test_admin_cannot_submit_and_invalid_owner_transition_fails(self):
        self.assert_code('AUTH_FORBIDDEN', self.submit, user=self.admin)
        row, _ = self.submit()
        self.assert_code('IDENTITY_STATE', service.transition, self.request(), row['id'], uuid.uuid4(), 0, 'RESUBMITTED', fields=dict(legal_name='Owner', country='VN', evidence_reference=uuid.uuid4()))
        self.assert_code('VALIDATION_INVALID', service.transition, self.request(), row['id'], uuid.uuid4(), 0, 'UNKNOWN')

    def test_policy_loader_rejects_unsafe_and_nonpositive_bounds(self):
        import os
        from django.core.exceptions import ImproperlyConfigured
        from apps.core.policy import load_policy
        for value in ('0', '-1', '101'):
            with patch.dict(os.environ, {'POLICY_IDENTITY_REVIEW_PAGE_SIZE':value}):
                with self.assertRaises(ImproperlyConfigured):
                    load_policy()

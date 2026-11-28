# SPDX-License-Identifier: AGPL-3.0-only
"""Version-bound application review, owner-safe history and legacy workflow preservation."""
import copy
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import Permission
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, RateBucket
from apps.core.errors import DomainError, ErrorCode
from apps.core.schema import schema
from apps.stores import onboarding as s, schema as legacy
from apps.stores.models import SellerApplication as Application, SellerApplicationEvent as Event, Store


class OnboardingVersionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('onboarding_owner','owner@example.test',None,display_name='Owner')
        cls.other = User.objects.create_user('onboarding_other','other@example.test',None,display_name='Other')
        cls.reviewer = User.objects.create_user('onboarding_reviewer','reviewer@example.test',None,display_name='Reviewer')
        cls.permission = Permission.objects.get(content_type__app_label='stores',codename='review_sellerapplication')
        cls.reviewer.user_permissions.add(cls.permission)

    def setUp(self):
        self.enterContext(self.settings(POLICY=copy.deepcopy(settings.POLICY)))

    def req(self, user=None):
        return SimpleNamespace(user=user or self.owner)

    def payload(self, **changes):
        values = dict(store_name='Cards',legal_name='Private Owner Name',evidence_reference='private-evidence-reference',description='Private declaration.')
        values.update(changes); return values

    def submit(self, **changes):
        values = dict(values=self.payload(),expected_revision=0,client_reference=uuid.uuid4()); values.update(changes)
        return s.submit(self.req(),**values)

    def review(self, row, **changes):
        values = dict(application_id=row.pk,decision='NEEDS_INFO',reason='Please clarify the supplied information.',
                      expected_revision=row.revision,client_reference=uuid.uuid4()); values.update(changes)
        return s.review(self.req(self.reviewer),**values)

    def error(self, code, operation, *args, **kwargs):
        with self.assertRaises(DomainError) as caught: operation(*args,**kwargs)
        self.assertEqual(caught.exception.code,code)

    def api(self, user, query, variables=None):
        self.client.force_login(user)
        return self.client.post('/graphql/',dict(query=query,variables=variables or {}),content_type='application/json').json()

    def test_initial_submission_records_revision_without_copying_legal_fields_to_history(self):
        row,changed = self.submit(); self.assertTrue(changed)
        self.assertEqual((row.revision,row.submission_version,row.status),(1,1,'PENDING'))
        event = Event.objects.get(); self.assertEqual(event.action,'SUBMITTED'); self.assertEqual(event.message,'')
        for value in self.payload().values(): self.assertNotIn(value,str(Event.objects.values().get()))
        self.assertFalse(Store.objects.exists()); self.owner.refresh_from_db(); self.assertEqual(self.owner.role,'CUSTOMER')

    def test_resubmit_advances_version_and_blocks_review_of_previously_seen_revision(self):
        row,_ = self.submit(); old_revision = row.revision
        row,_ = self.review(row); self.assertEqual(row.revision,2)
        row,_ = self.submit(expected_revision=2,values=self.payload(legal_name='Corrected Private Name'))
        self.assertEqual((row.revision,row.submission_version,row.status),(3,2,'PENDING'))
        self.error(ErrorCode.CONFLICT,self.review,row,decision='APPROVED',reason='',expected_revision=old_revision)
        self.assertFalse(Store.objects.exists()); self.assertEqual(Event.objects.count(),3)

    def test_submission_retry_after_resubmit_returns_current_state_without_restoring_old_declaration(self):
        nonce = uuid.uuid4(); row,_ = self.submit(client_reference=nonce)
        row,_ = self.review(row); self.submit(expected_revision=2,values=self.payload(legal_name='Corrected Private Name'))
        row,changed = self.submit(client_reference=nonce)
        self.assertFalse(changed); self.assertEqual(row.revision,3); self.assertEqual(row.legal_name,'Corrected Private Name')
        self.assertEqual(Event.objects.count(),3)
        self.error(ErrorCode.CONFLICT,self.submit,client_reference=nonce,values=self.payload(legal_name='Different payload'))

    def test_review_retry_after_resubmission_does_not_reapply_old_needs_info(self):
        row,_ = self.submit(); nonce = uuid.uuid4()
        self.review(row,client_reference=nonce); self.submit(expected_revision=2)
        row,changed = self.review(row,client_reference=nonce,expected_revision=1)
        self.assertFalse(changed); self.assertEqual(row.status,'PENDING'); self.assertEqual(row.revision,3)

    def test_approval_atomically_grants_role_creates_store_and_retries_without_duplicate_creation(self):
        row,_ = self.submit(); submit_nonce = row.events.get().client_reference; nonce = uuid.uuid4()
        row,_ = self.review(row,decision='APPROVED',reason='Reviewed declaration.',client_reference=nonce)
        self.owner.refresh_from_db(); self.assertEqual(self.owner.role,'SELLER')
        self.assertEqual(Store.objects.get(owner=self.owner).name,'Cards'); self.assertEqual(row.revision,2)
        again,changed = self.review(row,decision='APPROVED',reason='Reviewed declaration.',expected_revision=1,client_reference=nonce)
        self.assertFalse(changed); self.assertEqual(again.status,'APPROVED'); self.assertEqual(Store.objects.count(),1)
        self.assertFalse(self.submit(client_reference=submit_nonce)[1])
        self.assertEqual(Event.objects.count(),2)

    def test_legacy_submit_review_share_audit_and_keep_permission_based_reviewer_contract(self):
        self.assertTrue(legacy.submit(self.req(),self.payload()))
        row = Application.objects.get(); self.assertTrue(legacy.review(self.req(self.reviewer),row.pk,'NEEDS_INFO','More information required.'))
        self.assertTrue(legacy.submit(self.req(),self.payload()))
        row.refresh_from_db(); self.assertEqual((row.revision,row.submission_version),(3,2))
        self.assertEqual(Event.objects.count(),3); self.assertFalse(Event.objects.exclude(client_reference=None).exists())
        self.assertEqual(self.reviewer.role,'CUSTOMER')

    def test_reviewer_permission_self_review_and_current_active_identity(self):
        row,_ = self.submit()
        self.error(ErrorCode.AUTH_FORBIDDEN,s.review,self.req(self.other),row.pk,'APPROVED','')
        self.owner.user_permissions.add(self.permission)
        self.error(ErrorCode.AUTH_FORBIDDEN,s.review,self.req(),row.pk,'APPROVED','')
        User.objects.filter(pk=self.reviewer.pk).update(is_active=False)
        self.error(ErrorCode.AUTH_REQUIRED,self.review,row)

    def test_changed_applicant_role_or_inactive_account_cannot_receive_new_approval(self):
        row,_ = self.submit(); User.objects.filter(pk=self.owner.pk).update(is_active=False)
        self.error(ErrorCode.CONFLICT,self.review,row,decision='APPROVED',reason='')
        User.objects.filter(pk=self.owner.pk).update(is_active=True,role='SELLER')
        self.error(ErrorCode.CONFLICT,self.review,row,decision='APPROVED',reason='')
        self.assertFalse(Store.objects.exists())

    def test_submission_event_failure_rolls_back_declaration_and_submission_budget(self):
        with patch.object(Event.objects,'create',side_effect=RuntimeError('Audit unavailable')):
            with self.assertRaises(RuntimeError): self.submit()
        self.assertFalse(Application.objects.exists()); self.assertFalse(RateBucket.objects.exists())

    def test_approval_event_or_store_failure_rolls_back_role_status_and_review_budget(self):
        row,_ = self.submit()
        for target in (Event.objects,Store.objects):
            method = 'create' if target is Event.objects else 'get_or_create'
            with patch.object(target,method,side_effect=RuntimeError('Write unavailable')):
                with self.assertRaises(RuntimeError): self.review(row,decision='APPROVED',reason='')
            row.refresh_from_db(); self.owner.refresh_from_db()
            self.assertEqual((row.status,row.revision,self.owner.role),('PENDING',1,'CUSTOMER'))
            self.assertFalse(Store.objects.exists()); self.assertEqual(Event.objects.count(),1)

    def test_review_budget_is_shared_by_legacy_and_versioned_operations(self):
        settings.POLICY['stores']['onboarding_reviews_per_window'] = 1
        row,_ = self.submit(); legacy.review(self.req(self.reviewer),row.pk,'NEEDS_INFO','More information required.')
        row,_ = self.submit(expected_revision=2)
        self.error(ErrorCode.RATE_LIMITED,self.review,row,decision='APPROVED',reason='')
        row.refresh_from_db(); self.assertEqual(row.status,'PENDING')

    def test_history_is_owner_scoped_and_never_returns_reviewer_identity_to_owner(self):
        row,_ = self.submit(); self.review(row)
        owner = s.history(self.req()); self.assertNotIn('actor_id',owner['events'][0])
        self.assertEqual(owner['events'][0]['message'],'Please clarify the supplied information.')
        self.error(ErrorCode.NOT_FOUND,s.history,self.req(self.other))
        self.error(ErrorCode.AUTH_FORBIDDEN,s.history,self.req(self.other),application_id=row.pk)
        staff = s.history(self.req(self.reviewer),application_id=row.pk)
        self.assertEqual(staff['events'][0]['actor_id'],self.reviewer.pk)
        for value in self.payload().values(): self.assertNotIn(value,str(staff))

    def test_queue_filters_before_paging_and_detail_is_available_beyond_first_page(self):
        row,_ = self.submit()
        second = Application.objects.create(user=self.other,store_name='Other Cards',legal_name='Other Name')
        head = s.queue(self.req(self.reviewer),first=1); self.assertTrue(head['has_next_page'])
        self.assertEqual(head['items'][0]['id'],second.pk)
        tail = s.queue(self.req(self.reviewer),first=1,before_id=head['end_id'])
        self.assertEqual(tail['items'][0]['id'],row.pk)
        self.assertEqual(s.detail(self.req(self.reviewer),row.pk).legal_name,'Private Owner Name')
        self.error(ErrorCode.AUTH_FORBIDDEN,s.detail,self.req(self.other),row.pk)
        self.owner.user_permissions.add(self.permission)
        self.assertNotIn(row.pk,[item['id'] for item in s.queue(self.req())['items']])
        self.error(ErrorCode.AUTH_FORBIDDEN,s.detail,self.req(),row.pk)

    def test_expiry_hides_history_and_removes_retry_keys_without_altering_current_application(self):
        nonce = uuid.uuid4(); row,_ = self.submit(client_reference=nonce)
        Event.objects.update(created_at=timezone.now()-timedelta(days=181))
        self.assertEqual(s.history(self.req())['events'],[])
        self.error(ErrorCode.CONFLICT,self.submit,client_reference=nonce)
        self.assertEqual(s.prune(),1); row.refresh_from_db(); self.assertEqual((row.status,row.revision),('PENDING',1))
        self.error(ErrorCode.CONFLICT,self.submit,client_reference=nonce)

    def test_optional_values_omitted_preserve_previous_declaration_and_empty_values_clear_it(self):
        row,_ = self.submit(); row,_ = self.review(row)
        row,_ = self.submit(expected_revision=2,values=dict(store_name='Cards',legal_name='Owner Name'))
        self.assertEqual(row.evidence_reference,'private-evidence-reference')
        row,_ = self.review(row)
        row,_ = self.submit(expected_revision=4,values=dict(store_name='Cards',legal_name='Owner Name',evidence_reference=''))
        self.assertEqual(row.evidence_reference,'')

    def test_validation_normalization_limits_and_canonical_pair(self):
        for payload in (self.payload(legal_name='\ud800'),self.payload(description='x'*(settings.PROFILE_TEXT_MAX_LENGTH+1)),self.payload(country=None)):
            self.error(ErrorCode.VALIDATION_INVALID,self.submit,values=payload)
        self.error(ErrorCode.VALIDATION_REQUIRED,self.submit,values=self.payload(legal_name='  '))
        self.error(ErrorCode.VALIDATION_INVALID,self.submit,expected_revision=-1)
        self.error(ErrorCode.VALIDATION_INVALID,self.submit,client_reference='bad')
        row,_ = self.submit(values=self.payload(store_name=' Cafe\u0301 Cards '))
        self.assertEqual(row.store_name,'Café Cards')
        self.error(ErrorCode.VALIDATION_REQUIRED,self.review,row,reason='   ')
        self.assertEqual(Event.objects.count(),1)

    def test_graphql_versioned_flow_private_history_detail_and_csrf(self):
        query = 'mutation($n:UUID!){submitSellerApplicationVersion(input:{storeName:"Cards",legalName:"Private Name"},expectedRevision:0,clientReference:$n){ok changed application{id revision submissionVersion} errors{code}}}'
        result = self.api(self.owner,query,dict(n=str(uuid.uuid4())))
        self.assertNotIn('errors',result); row = result['data']['submitSellerApplicationVersion']['application']
        query = 'mutation($id:ID!,$n:UUID!){reviewSellerApplicationVersion(id:$id,decision:"NEEDS_INFO",reason:"Please clarify.",expectedRevision:1,clientReference:$n){ok application{revision status} errors{code}}}'
        self.assertTrue(self.api(self.reviewer,query,dict(id=row['id'],n=str(uuid.uuid4())))['data']['reviewSellerApplicationVersion']['ok'])
        self.assertIn('errors',self.api(self.owner,'{mySellerApplicationHistory{events{actorId}}}'))
        detail = self.api(self.reviewer,'{sellerApplicationForReview(id:"%s"){legalName revision submissionVersion}}'%row['id'])
        self.assertEqual(detail['data']['sellerApplicationForReview']['legalName'],'Private Name')
        self.assertNotIn('Private Name',str(self.api(self.other,'{mySellerApplicationHistory{events{message}}}')))
        csrf = Client(enforce_csrf_checks=True); csrf.force_login(self.reviewer)
        self.assertEqual(csrf.post('/graphql/',dict(query=query),content_type='application/json').status_code,403)

    def test_policy_and_pagination_bounds(self):
        import os
        from django.core.exceptions import ImproperlyConfigured
        from apps.core.policy import load_policy
        for key,value in (('RETENTION_DAYS','3651'),('REVIEWS_PER_WINDOW','1001'),('WINDOW_SECONDS','86401'),('RETENTION_DAYS','0')):
            with patch.dict(os.environ,{'POLICY_STORES_ONBOARDING_'+key:value}):
                with self.assertRaises(ImproperlyConfigured): load_policy()
        self.error(ErrorCode.VALIDATION_INVALID,s.queue,self.req(self.reviewer),status='UNKNOWN')
        self.error(ErrorCode.VALIDATION_INVALID,s.queue,self.req(self.reviewer),first=0)
        config = schema.execute('{publicConfig{sellerOnboarding{retentionDays reviewsPerWindow windowSeconds}}}')
        self.assertIsNone(config.errors); self.assertEqual(config.data['publicConfig']['sellerOnboarding']['retentionDays'],180)

    def test_read_and_write_never_fetch_evidence_call_saleor_or_collect_activity(self):
        with patch('apps.catalog.schema.saleor_query',side_effect=AssertionError('Unexpected native request')):
            row,_ = self.submit(values=self.payload(evidence_reference='https://example.test/not-fetched'))
            self.review(row); s.history(self.req()); s.queue(self.req(self.reviewer))

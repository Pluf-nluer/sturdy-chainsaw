# SPDX-License-Identifier: AGPL-3.0-only
"""Local-only simulated OTP, durable attempt limits and strict isolation from real authentication flags."""
import copy
import io
import json
import os
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase, Client
from django.utils import timezone
from apps.accounts.models import User, RateBucket, DemoPhoneChallenge as Challenge, DemoPhoneProof as Proof
from apps.accounts import phone_demo as demo, services
from apps.core.errors import DomainError, ErrorCode
from apps.core.policy import load_policy

PASSWORD='Demo-Phone-Password#2026'


class PhoneDemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner=User.objects.create_user('phone_owner','owner@example.test',PASSWORD,display_name='Owner',phone_number='+84901234567')
        cls.other=User.objects.create_user('phone_other','other@example.test',None,display_name='Other',phone_number='+84907654321')
        cls.admin=User.objects.create_superuser('phone_admin','admin@example.test',None,display_name='Admin')

    def setUp(self):
        p=copy.deepcopy(settings.POLICY);p['phone_demo']['enabled']=True
        self.enterContext(self.settings(POLICY=p,FUZZY_PANCAKE_ENVIRONMENT='local',DEBUG=True))

    def req(self,user=None):return SimpleNamespace(user=user or self.owner,META={'REMOTE_ADDR':'127.0.0.1'})

    def request_code(self,ref=None,**changes):
        values=dict(client_reference=ref or uuid.uuid4(),demo_accepted=True);values.update(changes)
        return demo.request_code(self.req(),**values)

    def code(self,row):return demo.inbox(self.req(),row['id'])['code']

    def verify(self,row,code=None,**changes):
        values=dict(challenge_id=row['id'],code=code if code is not None else self.code(row),demo_accepted=True);values.update(changes)
        return demo.confirm(self.req(),**values)

    def error(self,code,fn,*args,**values):
        with self.assertRaises(DomainError) as caught:fn(*args,**values)
        self.assertEqual(caught.exception.code,code)

    def wrong(self,code):return ('1' if code[0]!='1' else '2')+code[1:]

    def test_request_inbox_and_confirmation_are_explicit_demo_only(self):
        row,changed=self.request_code();self.assertTrue(changed);self.assertEqual(row['status'],'PENDING')
        self.assertTrue(row['is_demo']);self.assertFalse(row['real_sms_sent']);self.assertNotIn('code',row)
        inbox=demo.inbox(self.req(),row['id']);self.assertEqual(len(inbox['code']),6);self.assertTrue(inbox['code'].isdigit())
        self.assertIn('No real SMS was sent.',inbox['message']);self.assertNotIn(self.owner.phone_number,str(row))
        confirmed,changed=self.verify(row,inbox['code']);self.assertTrue(changed);self.assertEqual(confirmed['status'],'VERIFIED')
        state=demo.status(self.req());self.assertTrue(state['demo_phone_verified']);self.assertFalse(state['real_phone_verified'])
        self.owner.refresh_from_db();self.assertFalse(self.owner.phone_verified);self.assertIsNone(demo.inbox(self.req(),row['id']))

    def test_plaintext_code_and_credentials_are_not_stored_or_projected(self):
        row,_=self.request_code();stored=Challenge.objects.get();code=self.code(row)
        self.assertEqual(len(stored.code_digest),64);self.assertNotEqual(stored.code_digest,code)
        self.assertNotIn('code',set(f.name for f in Challenge._meta.fields))
        self.assertNotIn('security_stamp',row);self.assertNotIn('code_digest',row);self.assertNotIn('key_tag',row)
        self.assertEqual(code,demo.code_for(stored))

    def test_owner_scope_rejects_foreign_and_superuser_inbox_access(self):
        row,_=self.request_code()
        for user in (self.other,self.admin):
            self.error(ErrorCode.NOT_FOUND,demo.inbox,self.req(user),row['id'])
            self.error(ErrorCode.NOT_FOUND,demo.confirm,self.req(user),row['id'],self.code(row),True)
        self.assertFalse(demo.status(self.req(self.other))['demo_phone_verified'])

    def test_wrong_code_attempts_commit_even_when_domain_error_is_raised(self):
        row,_=self.request_code();actual=self.code(row);wrong=self.wrong(actual)
        for expected in range(1,6):
            self.error(ErrorCode.TOKEN_INVALID,self.verify,row,wrong)
            stored=Challenge.objects.get();self.assertEqual(stored.attempts,expected)
        self.assertEqual(stored.status,'LOCKED');self.assertIsNone(demo.inbox(self.req(),row['id']))
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,actual)
        self.assertFalse(Proof.objects.exists())

    def test_invalid_format_does_not_accept_integer_or_unicode_code(self):
        row,_=self.request_code()
        for code in ('12345','1234567','１２３４５６',123456,None,'abc123'):
            self.error(ErrorCode.VALIDATION_INVALID,demo.confirm,self.req(),row['id'],code,True)
        self.assertEqual(Challenge.objects.get().attempts,0)

    def test_verified_retry_does_not_extend_proof_or_accept_a_wrong_code(self):
        row,_=self.request_code();code=self.code(row);first,_=self.verify(row,code);expires=Proof.objects.get().expires_at
        with patch('apps.accounts.phone_demo.timezone.now',return_value=timezone.now()+timedelta(seconds=30)):
            same,changed=self.verify(row,code)
        self.assertFalse(changed);self.assertEqual(first['verified_at'],same['verified_at']);self.assertEqual(Proof.objects.get().expires_at,expires)
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,self.wrong(code))
        self.assertEqual(Proof.objects.count(),1)

    def test_expired_challenge_is_not_accepted_and_expiry_persists(self):
        row,_=self.request_code();code=self.code(row)
        Challenge.objects.filter(reference=row['id']).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertIsNone(demo.inbox(self.req(),row['id']))
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)
        self.assertEqual(Challenge.objects.get().status,'EXPIRED');self.assertFalse(Proof.objects.exists())

    def test_request_uuid_retry_never_resends_or_consumes_another_budget(self):
        ref=uuid.uuid4();first,_=self.request_code(ref);same,changed=self.request_code(ref)
        self.assertFalse(changed);self.assertEqual(first,same);self.assertEqual(RateBucket.objects.get().count,1)
        Challenge.objects.filter(reference=first['id']).update(expires_at=timezone.now()-timedelta(seconds=1))
        replay,changed=self.request_code(ref);self.assertFalse(changed);self.assertEqual(replay['status'],'EXPIRED')
        self.assertEqual(Challenge.objects.count(),1)

    def test_resend_cooldown_and_supersession_invalidate_the_old_reference(self):
        row,_=self.request_code();code=self.code(row);self.error(ErrorCode.PHONE_DEMO_COOLDOWN,self.request_code)
        after=Challenge.objects.get().created_at+timedelta(seconds=61)
        with patch('apps.accounts.phone_demo.timezone.now',return_value=after):new,_=self.request_code()
        self.assertEqual(Challenge.objects.get(reference=row['id']).status,'SUPERSEDED')
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)
        self.assertNotEqual(new['id'],row['id']);self.assertEqual(Challenge.objects.filter(status='PENDING').count(),1)

    def test_request_budget_and_retained_challenge_cap_are_independent(self):
        p=copy.deepcopy(settings.POLICY);p['phone_demo'].update(requests_per_window=1,max_challenges_per_user=10)
        with self.settings(POLICY=p):
            self.request_code();after=Challenge.objects.get().created_at+timedelta(seconds=61)
            with patch('apps.accounts.phone_demo.timezone.now',return_value=after):self.error(ErrorCode.RATE_LIMITED,self.request_code)
        p['phone_demo'].update(requests_per_window=5,max_challenges_per_user=1)
        with self.settings(POLICY=p),patch('apps.accounts.phone_demo.timezone.now',return_value=after):
            self.error(ErrorCode.PHONE_DEMO_LIMIT,self.request_code)
        self.assertEqual(Challenge.objects.count(),1)

    def test_request_window_resets_without_reactivating_the_expired_old_code(self):
        p=copy.deepcopy(settings.POLICY);p['phone_demo']['requests_per_window']=1
        with self.settings(POLICY=p):
            row,_=self.request_code();old_code=self.code(row)
            after=RateBucket.objects.get().resets_at+timedelta(seconds=1)
            with patch('apps.accounts.phone_demo.timezone.now',return_value=after):
                fresh,_=self.request_code()
                self.assertEqual(RateBucket.objects.get().count,1)
                self.error(ErrorCode.TOKEN_INVALID,self.verify,row,old_code)
                self.assertNotEqual(fresh['id'],row['id'])

    def test_pending_digit_and_attempt_limits_are_snapshots_of_issuance_policy(self):
        row,_=self.request_code();code=self.code(row)
        p=copy.deepcopy(settings.POLICY);p['phone_demo'].update(digits=8,max_attempts=1)
        with self.settings(POLICY=p):
            self.assertEqual(len(self.code(row)),6)
            self.error(ErrorCode.TOKEN_INVALID,self.verify,row,self.wrong(code))
            self.assertEqual(Challenge.objects.get().status,'PENDING')
            self.assertTrue(self.verify(row,code)[1])

    def test_phone_change_invalidates_pending_code_and_existing_demo_proof(self):
        row,_=self.request_code();code=self.code(row);self.verify(row,code)
        User.objects.filter(pk=self.owner.pk).update(phone_number='+84901111111')
        self.assertFalse(demo.status(self.req())['demo_phone_verified'])
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)

    def test_password_and_session_version_changes_invalidate_pending_challenges(self):
        row,_=self.request_code();code=self.code(row)
        User.objects.filter(pk=self.owner.pk).update(session_version=1)
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)
        self.assertEqual(Challenge.objects.get().status,'INVALIDATED')
        User.objects.filter(pk=self.owner.pk).update(session_version=0)
        Challenge.objects.all().delete();row,_=self.request_code();code=self.code(row)
        user=User.objects.get(pk=self.owner.pk);user.set_password('New-Demo-Phone-Password#2026');user.save()
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)

    def test_signing_key_rotation_invalidates_pending_outbox_and_confirmation(self):
        row,_=self.request_code();code=self.code(row)
        with self.settings(SECRET_KEY='a-different-test-only-signing-key'):
            self.assertIsNone(demo.inbox(self.req(),row['id']))
            self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)
        self.assertFalse(Proof.objects.exists())

    def test_feature_local_debug_and_account_gates_apply_to_replays(self):
        ref=uuid.uuid4();row,_=self.request_code(ref);code=self.code(row)
        for changes in (dict(FUZZY_PANCAKE_ENVIRONMENT='production'),dict(DEBUG=False)):
            with self.settings(**changes):
                self.error(ErrorCode.FEATURE_DISABLED,self.request_code,ref)
                self.error(ErrorCode.FEATURE_DISABLED,demo.inbox,self.req(),row['id'])
                self.error(ErrorCode.FEATURE_DISABLED,self.verify,row,code)
        p=copy.deepcopy(settings.POLICY);p['phone_demo']['enabled']=False
        with self.settings(POLICY=p):self.error(ErrorCode.FEATURE_DISABLED,demo.status,self.req())
        self.error(ErrorCode.AUTH_REQUIRED,demo.status,self.req(AnonymousUser()))
        self.owner.is_active=False;self.owner.save();self.error(ErrorCode.AUTH_REQUIRED,self.request_code,ref)

    def test_demo_result_never_satisfies_real_phone_login_policy(self):
        row,_=self.request_code();self.verify(row,self.code(row))
        p=copy.deepcopy(settings.POLICY);p['accounts']['registration']['phone_verification_required']=True
        with self.settings(POLICY=p):
            self.error(ErrorCode.AUTH_FORBIDDEN,services.sign_in,self.req(),self.owner.username,PASSWORD)
        self.owner.refresh_from_db();self.assertFalse(self.owner.phone_verified)

    def test_existing_real_verification_flag_is_not_reset_by_demo(self):
        User.objects.filter(pk=self.owner.pk).update(phone_verified=True)
        row,_=self.request_code();self.verify(row,self.code(row))
        self.assertTrue(demo.status(self.req())['real_phone_verified'])
        self.assertTrue(User.objects.get(pk=self.owner.pk).phone_verified)

    def test_demo_proof_expiry_is_read_only_and_does_not_reveal_the_code(self):
        row,_=self.request_code();self.verify(row,self.code(row));proof=Proof.objects.get()
        with patch('apps.accounts.phone_demo.timezone.now',return_value=proof.expires_at+timedelta(seconds=1)):
            self.assertFalse(demo.status(self.req())['demo_phone_verified'])
            self.assertIsNone(demo.inbox(self.req(),row['id']))
        self.assertEqual(Challenge.objects.get().status,'VERIFIED')

    def test_new_challenge_and_budget_rollback_if_persistence_fails(self):
        with patch.object(Challenge,'save',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.request_code()
        self.assertFalse(Challenge.objects.exists());self.assertFalse(RateBucket.objects.exists())

    def test_confirmation_failure_rolls_back_status_and_can_be_retried(self):
        row,_=self.request_code();code=self.code(row)
        with patch.object(Proof.objects,'update_or_create',side_effect=RuntimeError('Unavailable')):
            with self.assertRaises(RuntimeError):self.verify(row,code)
        self.assertEqual(Challenge.objects.get().status,'PENDING');self.assertFalse(Proof.objects.exists())
        self.assertTrue(self.verify(row,code)[1])

    def test_non_test_outer_transaction_cannot_erase_attempt_budget(self):
        row,_=self.request_code();code=self.wrong(self.code(row))
        with transaction.atomic():
            with self.assertRaises(RuntimeError):self.verify(row,code)
        self.assertEqual(Challenge.objects.get().attempts,0)
        self.error(ErrorCode.TOKEN_INVALID,self.verify,row,code)
        self.assertEqual(Challenge.objects.get().attempts,1)

    def test_cleanup_preserves_live_proof_then_removes_old_challenge_and_expired_proof(self):
        row,_=self.request_code();self.verify(row,self.code(row))
        Challenge.objects.filter(reference=row['id']).update(created_at=timezone.now()-timedelta(days=2))
        self.assertEqual(demo.prune(),0);self.assertTrue(Proof.objects.exists())
        Proof.objects.update(expires_at=timezone.now()-timedelta(seconds=1))
        call_command('prune_demo_phone_challenges',stdout=io.StringIO())
        self.assertFalse(Challenge.objects.exists());self.assertFalse(Proof.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())

    def test_live_proof_references_do_not_starve_other_cleanup_candidates(self):
        row,_=self.request_code();self.verify(row,self.code(row))
        Challenge.objects.filter(reference=row['id']).update(created_at=timezone.now()-timedelta(days=3))
        other,_=demo.request_code(self.req(self.other),uuid.uuid4(),True)
        Challenge.objects.filter(reference=other['id']).update(created_at=timezone.now()-timedelta(days=2),expires_at=timezone.now()-timedelta(days=1))
        p=copy.deepcopy(settings.POLICY);p['phone_demo']['cleanup_batch_size']=1
        with self.settings(POLICY=p):self.assertEqual(demo.prune(),1)
        self.assertTrue(Challenge.objects.filter(reference=row['id']).exists())
        self.assertFalse(Challenge.objects.filter(reference=other['id']).exists())
        self.assertTrue(Proof.objects.filter(user=self.owner).exists())

    def test_missing_phone_demo_ack_and_policy_limits(self):
        self.error(ErrorCode.PHONE_CONTACT_REQUIRED,demo.request_code,self.req(self.admin),uuid.uuid4(),True)
        self.error(ErrorCode.PHONE_DEMO_ACK_REQUIRED,self.request_code,demo_accepted=False)
        for env in ({'POLICY_PHONE_DEMO_DIGITS':'5'},{'POLICY_PHONE_DEMO_MAX_ATTEMPTS':'11'},
                    {'POLICY_PHONE_DEMO_PROOF_SECONDS':'90000'},{'POLICY_PHONE_DEMO_WINDOW_SECONDS':'30'}):
            with patch.dict(os.environ,env),self.assertRaises(ImproperlyConfigured):load_policy()

    def test_graphql_owner_flow_failed_attempts_csrf_and_public_policy(self):
        self.client.force_login(self.owner)
        query='mutation($ref:UUID!){requestMyDemoPhoneVerification(clientReference:$ref,demoAccepted:true){ok changed challenge{id status isDemo realSmsSent} errors{code}}}'
        variables={'ref':str(uuid.uuid4())}
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':variables}),content_type='application/json').json()
        self.assertNotIn('errors',result);self.assertTrue(result['data']['requestMyDemoPhoneVerification']['ok'])
        id=result['data']['requestMyDemoPhoneVerification']['challenge']['id']
        inbox=self.client.post('/graphql/',json.dumps({'query':'{myDemoSmsMessage(challengeId:"%s"){code realSmsSent}}'%id}),content_type='application/json').json()['data']['myDemoSmsMessage']
        query='mutation($id:UUID!,$code:String!){verifyMyDemoPhoneCode(challengeId:$id,code:$code,demoAccepted:true){ok challenge{status} errors{code}}}'
        bad={'id':id,'code':self.wrong(inbox['code'])}
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':bad}),content_type='application/json').json()
        self.assertFalse(result['data']['verifyMyDemoPhoneCode']['ok']);self.assertEqual(Challenge.objects.get().attempts,1)
        result=self.client.post('/graphql/',json.dumps({'query':query,'variables':{'id':id,'code':inbox['code']}}),content_type='application/json').json()
        self.assertTrue(result['data']['verifyMyDemoPhoneCode']['ok'])
        self.client.force_login(self.other)
        result=self.client.post('/graphql/',json.dumps({'query':'{myDemoSmsMessage(challengeId:"%s"){code}}'%id}),content_type='application/json').json()
        self.assertEqual(result['errors'][0]['extensions']['code'],'NOT_FOUND')
        csrf=Client(enforce_csrf_checks=True);csrf.force_login(self.owner)
        self.assertEqual(csrf.post('/graphql/',json.dumps({'query':query,'variables':bad}),content_type='application/json').status_code,403)
        with self.settings(FUZZY_PANCAKE_ENVIRONMENT='production'):
            result=Client().post('/graphql/',json.dumps({'query':'{publicConfig{phoneDemo{enabled isDemo realSmsEnabled}}}'}),content_type='application/json').json()
        self.assertFalse(result['data']['publicConfig']['phoneDemo']['enabled']);self.assertFalse(result['data']['publicConfig']['phoneDemo']['realSmsEnabled'])

"""Exercise real GraphQL sessions, consent, proofs and owner boundaries."""
import json
from datetime import timedelta
from unittest.mock import patch
from django.contrib.auth.models import Permission
from django.contrib.sessions.models import Session
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from apps.accounts.models import User, ContactToken, Address
from apps.stores.models import SellerApplication

PASSWORD = 'Example-Strong-Password#2026'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', AUTH_RATE_LIMIT=100)
class IdentityTests(TestCase):
    """Verify expected failures return safe payloads and do not mutate state."""

    @classmethod
    def setUpTestData(cls):
        from apps.legal.test_support import prepare_policies
        cls.policy_publication, cls.policy_publisher = prepare_policies()

    def setUp(self):
        """Create two independent identities and browser sessions."""
        self.owner = User.objects.create_user('owner', 'owner@example.com', PASSWORD, display_name='Owner')
        self.other = User.objects.create_user('other', 'other@example.com', PASSWORD, display_name='Other')
        self.browser = Client()

    def call(self, query, variables=None, client=None):
        """POST an operation and return its JSON response."""
        if "register(" in query:
            query = query.replace("register(", 'register(legalPublicationId:"'+self.policy_publication["id"]+'",', 1)
        return (client or self.browser).post('/graphql/', {'query': query, 'variables': variables or {}},
                                             content_type='application/json').json()

    def login(self, client=None, remember=False):
        """Authenticate through GraphQL rather than force-login."""
        result = self.call('mutation($p:String!,$r:Boolean!){login(identifier:"OWNER@EXAMPLE.COM",password:$p,rememberMe:$r){ok errors{code}}}',
                           {'p': PASSWORD, 'r': remember}, client)
        self.assertTrue(result['data']['login']['ok'], result)

    def proof(self):
        """Extract test-only proof from captured email, never from an API response."""
        return mail.outbox[-1].body.split('Confirmation code: ')[1].splitlines()[0]

    def test_registration_requires_consent_and_ignores_no_roles(self):
        query = 'mutation($yes:Boolean!){register(username:"newbuyer",displayName:"New Buyer",password:"New-Safe-Password#2026",email:"new@example.com",acceptTerms:$yes,acceptPrivacy:true){ok user{role emailVerified} errors{code field}}}'
        self.assertFalse(self.call(query, {'yes': False})['data']['register']['ok'])
        result = self.call(query, {'yes': True})['data']['register']
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['user'], {'role': 'CUSTOMER', 'emailVerified': False})
        user = User.objects.get(username='newbuyer')
        self.assertTrue(user.terms_accepted_at and user.privacy_accepted_at)
        self.assertFalse(user.is_staff)
        self.assertFalse(self.call('{me{id}}')['data']['me'])
        bad = self.call('mutation{register(username:"hack",displayName:"Hack",password:"Any-Password#2026",email:"hack@example.com",acceptTerms:true,acceptPrivacy:true,role:"ADMIN"){ok}}')
        self.assertEqual(bad['errors'][0]['extensions']['code'], 'PARAMETER_UNKNOWN')

    def test_phone_signup_and_missing_contact(self):
        base = 'mutation{register(username:"phoneuser",displayName:"Phone User",password:"New-Safe-Password#2026",acceptTerms:true,acceptPrivacy:true%s){ok user{phoneNumber phoneVerified} errors{code}}}'
        self.assertFalse(self.call(base % '')['data']['register']['ok'])
        result = self.call(base % ',phoneNumber:"+84901234567"')['data']['register']
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['user']['phoneVerified'])

    def test_login_expiry_logout_and_replay(self):
        self.login(remember=True)
        key = self.browser.session.session_key
        remaining = self.browser.session.get_expiry_age()
        self.assertTrue(1209500 < remaining <= 1209600)
        self.assertEqual(self.call('{me{username}}')['data']['me']['username'], 'owner')
        self.assertTrue(self.call('mutation{logout{ok}}')['data']['logout']['ok'])
        self.assertFalse(Session.objects.filter(session_key=key).exists())
        replay = Client(HTTP_COOKIE='sessionid=' + key)
        self.assertIsNone(self.call('{me{id}}', client=replay)['data']['me'])
        self.login()
        self.assertTrue(86300 < self.browser.session.get_expiry_age() <= 86400)

    def test_invalid_credentials_and_inactive_account(self):
        query = 'mutation($i:String!){login(identifier:$i,password:"Incorrect#Password"){ok errors{code message}}}'
        known = self.call(query, {'i': 'owner@example.com'})['data']['login']
        unknown = self.call(query, {'i': 'missing@example.com'})['data']['login']
        self.assertEqual(known, unknown)
        self.owner.is_active = False
        self.owner.save()
        result = self.call('mutation($p:String!){login(identifier:"owner",password:$p){ok errors{code}}}', {'p': PASSWORD})
        self.assertFalse(result['data']['login']['ok'])

    def test_profile_patch_is_private_and_cannot_set_role(self):
        query = 'mutation{updateProfile(bio:"Collector"){ok user{bio displayName} errors{code}}}'
        self.assertEqual(self.call(query)['data']['updateProfile']['errors'][0]['code'], 'AUTH_REQUIRED')
        self.login()
        result = self.call(query)['data']['updateProfile']
        self.assertEqual(result['user']['displayName'], 'Owner')
        self.other.refresh_from_db()
        self.assertEqual(self.other.bio, '')
        self.assertIn('errors', self.call('mutation{updateProfile(role:"ADMIN"){ok}}'))
        null = self.call('mutation{updateProfile(bio:null){ok errors{code}}}')
        self.assertFalse(null['data']['updateProfile']['ok'])

    def test_email_proof_is_hashed_single_use_and_owner_bound(self):
        self.login()
        result = self.call('mutation{requestEmailVerification{ok errors{code}}}')
        self.assertTrue(result['data']['requestEmailVerification']['ok'], result)
        token = self.proof()
        self.assertNotIn(token, json.dumps(result))
        self.assertNotEqual(ContactToken.objects.get().digest, token)
        foreign = Client(); foreign.force_login(self.other)
        query = 'mutation($t:String!){verifyEmail(token:$t){ok errors{code}}}'
        self.assertFalse(self.call(query, {'t': token}, foreign)['data']['verifyEmail']['ok'])
        self.assertTrue(self.call(query, {'t': token})['data']['verifyEmail']['ok'])
        self.assertFalse(self.call(query, {'t': token})['data']['verifyEmail']['ok'])
        self.owner.refresh_from_db(); self.assertTrue(self.owner.email_verified)

    def test_email_failure_rolls_back_and_expired_proof_rejected(self):
        self.login()
        with patch('apps.accounts.services.send_mail', side_effect=OSError('smtp-secret')):
            result = self.call('mutation{requestEmailVerification{ok errors{code message}}}')
        self.assertEqual(result['data']['requestEmailVerification']['errors'][0]['code'], 'PROVIDER_UNAVAILABLE')
        self.assertNotIn('smtp-secret', str(result))
        self.assertFalse(ContactToken.objects.exists())
        self.call('mutation{requestEmailVerification{ok}}'); token = self.proof()
        ContactToken.objects.update(expires_at=timezone.now() - timedelta(seconds=1))
        result = self.call('mutation($t:String!){verifyEmail(token:$t){ok}}', {'t': token})
        self.assertFalse(result['data']['verifyEmail']['ok'])

    def test_reset_password_invalidates_sessions_and_token_replay(self):
        self.login()
        query = 'mutation($e:String!){requestPasswordRecovery(email:$e){ok errors{code}}}'
        known = self.call(query, {'e':'owner@example.com'})['data']['requestPasswordRecovery']
        token = self.proof()
        unknown = self.call(query, {'e':'unknown@example.com'})['data']['requestPasswordRecovery']
        self.assertEqual(known, unknown)
        reset = 'mutation($t:String!){resetPassword(token:$t,newPassword:"Replacement-Password#2026"){ok errors{code}}}'
        outsider = Client()
        self.assertTrue(self.call(reset, {'t':token}, outsider)['data']['resetPassword']['ok'])
        self.assertIsNone(self.call('{me{id}}')['data']['me'])
        self.assertFalse(self.call(reset, {'t':token}, outsider)['data']['resetPassword']['ok'])
        self.owner.refresh_from_db(); self.assertTrue(self.owner.check_password('Replacement-Password#2026'))

    def test_change_password_requires_old_and_revokes_other_sessions(self):
        self.login(); second = Client(); self.login(second)
        query = 'mutation($p:String!){changePassword(currentPassword:$p,newPassword:"Changed-Password#2026"){ok errors{code}}}'
        self.assertFalse(self.call(query, {'p':'bad'})['data']['changePassword']['ok'])
        self.assertTrue(self.call(query, {'p':PASSWORD})['data']['changePassword']['ok'])
        self.assertIsNotNone(self.call('{me{id}}')['data']['me'])
        self.assertIsNone(self.call('{me{id}}', client=second)['data']['me'])

    @override_settings(AUTH_RATE_LIMIT=1)
    def test_login_rate_budget_is_enforced(self):
        query = 'mutation{login(identifier:"missing",password:"Wrong-Password#2026"){ok errors{code}}}'
        self.call(query)
        self.assertEqual(self.call(query)['data']['login']['errors'][0]['code'], 'RATE_LIMITED')

    def test_address_defaults_owner_isolation_and_rollback(self):
        self.login()
        query = 'mutation($name:String!){saveAddress(input:{recipient:$name,streetLine1:"12 Main Street",city:"Bangkok",country:"TH",isDefault:true}){ok errors{code}}}'
        self.assertTrue(self.call(query, {'name':'First'})['data']['saveAddress']['ok'])
        self.assertTrue(self.call(query, {'name':'Second'})['data']['saveAddress']['ok'])
        self.assertEqual(Address.objects.filter(is_default=True).count(), 1)
        before = Address.objects.get(is_default=True)
        self.assertFalse(self.call(query, {'name':''})['data']['saveAddress']['ok'])
        self.assertEqual(Address.objects.get(is_default=True).pk, before.pk)
        foreign = Client(); foreign.force_login(self.other)
        self.assertEqual(self.call('{addresses{id}}', client=foreign)['data']['addresses'], [])
        result = self.call('mutation($id:Int!){deleteAddress(id:$id){ok errors{code}}}', {'id':before.pk}, foreign)
        self.assertEqual(result['data']['deleteAddress']['errors'][0]['code'], 'NOT_FOUND')
        self.assertTrue(Address.objects.filter(pk=before.pk).exists())

    def test_seller_workflow_requires_review_permission_and_no_self_review(self):
        self.login()
        query = 'mutation{submitSellerApplication(input:{storeName:"Card Shop",legalName:"Owner Name"}){ok errors{code}}}'
        self.assertTrue(self.call(query)['data']['submitSellerApplication']['ok'])
        application = SellerApplication.objects.get(user=self.owner)
        review = 'mutation($id:Int!,$decision:String!,$reason:String!){reviewSellerApplication(id:$id,decision:$decision,reason:$reason){ok errors{code}}}'
        args = {'id':application.pk,'decision':'APPROVED','reason':''}
        self.assertFalse(self.call(review,args)['data']['reviewSellerApplication']['ok'])
        self.other.user_permissions.add(Permission.objects.get(codename='review_sellerapplication'))
        reviewer = Client(); reviewer.force_login(self.other)
        args.update(decision='NEEDS_INFO',reason='Please supply identity evidence.')
        self.assertTrue(self.call(review,args,reviewer)['data']['reviewSellerApplication']['ok'])
        self.assertTrue(self.call(query)['data']['submitSellerApplication']['ok'])
        args.update(decision='APPROVED',reason='Identity reviewed.')
        self.assertTrue(self.call(review,args,reviewer)['data']['reviewSellerApplication']['ok'])
        self.owner.refresh_from_db(); self.assertEqual(self.owner.role,'SELLER')
        self.assertFalse(self.call(review,args,reviewer)['data']['reviewSellerApplication']['ok'])

    def test_csrf_on_login_and_activity_placeholder_collects_nothing(self):
        browser = Client(enforce_csrf_checks=True)
        query = {'query':'mutation{logout{ok}}'}
        rejected = browser.post('/graphql/',query,content_type='application/json')
        self.assertEqual(rejected.status_code,403)
        self.assertEqual(rejected.json()['error']['code'],'CSRF_FAILED')
        token = browser.get('/auth/csrf/').json()['csrfToken']
        self.assertEqual(browser.post('/graphql/',query,content_type='application/json',HTTP_X_CSRFTOKEN=token).status_code,200)
        self.assertEqual(self.browser.get('/api/activity/').status_code,501)

    def test_missing_and_wrong_type_arguments_have_distinct_codes(self):
        result = self.call('mutation{login(identifier:"owner"){ok}}')
        self.assertEqual(result['errors'][0]['extensions']['code'],'VALIDATION_REQUIRED')
        result = self.call('mutation{login(identifier:123,password:"password"){ok}}')
        self.assertEqual(result['errors'][0]['extensions']['code'],'PARAMETER_TYPE')

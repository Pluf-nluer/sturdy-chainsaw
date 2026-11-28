# SPDX-License-Identifier: AGPL-3.0-only
"""Account-access regressions: pre-login email proof and guarded password recovery."""
import copy
from unittest.mock import patch
from django.conf import settings
from django.core import mail
from django.test import Client, TestCase, override_settings
from django.utils import timezone
from datetime import timedelta
from apps.accounts.models import ContactToken, User, RateBucket
from apps.accounts import services
from apps.fuzcake.models import Persona

PASSWORD = 'Access-original-password-537!'


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend', AUTH_RATE_LIMIT=100,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AccountAccessTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user('avery_stone','avery.stone@fuzcake.set',PASSWORD,display_name='Avery Stone')
        self.other = User.objects.create_user('riley_hayes','riley.hayes@fuzcake.set',PASSWORD,display_name='Riley Hayes')
        self.browser = Client()

    def call(self, operation, variables=None, browser=None):
        return (browser or self.browser).post('/graphql/', {'query':operation,'variables':variables or {}},content_type='application/json').json()['data']

    def send(self, **values):
        return self.call('mutation($i:String!,$p:String!){requestSignInEmailVerification(identifier:$i,password:$p){ok errors{code field message}}}',{'i':values.get('identifier','avery_stone'),'p':values.get('password',PASSWORD)})['requestSignInEmailVerification']

    def confirm(self, token, **values):
        return self.call('mutation($i:String!,$p:String!,$t:String!){confirmSignInEmailVerification(identifier:$i,password:$p,token:$t){ok errors{code field}}}',{'i':values.get('identifier','avery_stone'),'p':values.get('password',PASSWORD),'t':token})['confirmSignInEmailVerification']

    def code(self):
        return mail.outbox[-1].body.split('Confirmation code: ')[1].splitlines()[0]

    def recovery(self, email='avery.stone@fuzcake.set'):
        return self.call('mutation($e:String!){requestPasswordRecovery(email:$e){ok errors{code field message}}}',{'e':email})['requestPasswordRecovery']

    def reset(self, token, password='Access-replacement-password-573!'):
        return self.call('mutation($t:String!,$p:String!){resetPassword(token:$t,newPassword:$p){ok errors{code field}}}',{'t':token,'p':password})['resetPassword']

    def test_email_required_login_can_be_unblocked_without_a_session(self):
        policy=copy.deepcopy(settings.POLICY);policy['accounts']['registration']['email_verification_required']=True
        with override_settings(POLICY=policy):
            login='mutation{login(identifier:"avery_stone",password:"'+PASSWORD+'"){ok errors{code}}}'
            self.assertEqual(self.call(login)['login']['errors'][0]['code'],'AUTH_FORBIDDEN')
            self.assertTrue(self.send()['ok']);code=self.code()
            self.assertNotIn(code,str(ContactToken.objects.values().first()))
            self.assertTrue(self.confirm(code)['ok'])
            self.assertIsNone(self.call('{me{id}}')['me'])
            self.assertTrue(self.call(login)['login']['ok'])
        self.owner.refresh_from_db();self.assertTrue(self.owner.email_verified)
        self.assertFalse(self.owner.phone_verified);self.assertEqual(self.owner.role,'CUSTOMER')

    def test_wrong_credentials_foreign_owner_and_wrong_purpose_never_verify(self):
        known=self.send(password='Incorrect-password')
        unknown=self.send(identifier='not_registered',password='Incorrect-password')
        self.assertEqual(known,unknown);self.assertEqual(len(mail.outbox),0)
        self.send();code=self.code()
        self.assertFalse(self.confirm(code,identifier='riley_hayes')['ok'])
        self.assertFalse(self.confirm(code,password='Incorrect-password')['ok'])
        self.assertFalse(self.reset(code)['ok'])
        self.owner.refresh_from_db();self.assertFalse(self.owner.email_verified)
        self.assertTrue(self.confirm(code)['ok']);self.assertFalse(self.confirm(code)['ok'])

    def test_resend_replaces_proof_and_expired_proof_is_rejected(self):
        self.send();old=self.code();self.send();new=self.code()
        self.assertFalse(self.confirm(old)['ok'])
        ContactToken.objects.filter(consumed_at=None).update(expires_at=timezone.now()-timedelta(seconds=1))
        self.assertFalse(self.confirm(new)['ok'])
        self.assertEqual(ContactToken.objects.filter(consumed_at=None).count(),1)

    def test_smtp_failure_preserves_the_previous_valid_code(self):
        self.send();old=self.code()
        with patch('apps.accounts.services.send_mail',side_effect=OSError('private-smtp-detail')):
            result=self.send()
        self.assertEqual(result['errors'][0]['code'],'PROVIDER_UNAVAILABLE')
        self.assertNotIn('private-smtp-detail',str(result))
        self.assertEqual(ContactToken.objects.count(),1);self.assertTrue(self.confirm(old)['ok'])

    def test_verified_account_request_is_noop_and_email_copy_is_actionable(self):
        self.send();message=mail.outbox[-1]
        self.assertIn(settings.EXPERIENCE['PLATFORM_NAME'],message.subject)
        self.assertIn('Verify email',message.body);self.assertIn('30 minutes',message.body)
        self.assertNotIn('VERIFY_EMAIL',message.body)
        self.confirm(self.code());self.send()
        self.assertEqual(len(mail.outbox),1)

    def test_reset_is_private_validates_password_and_does_not_verify_email(self):
        result=self.recovery();code=self.code()
        self.assertEqual(self.recovery('unknown.person@fuzcake.set'),result)
        self.assertEqual(self.recovery('not-an-email')['errors'][0]['field'],'email')
        self.assertFalse(self.reset(code,'short')['ok'])
        self.assertIsNone(ContactToken.objects.get().consumed_at)
        self.assertTrue(self.reset(code)['ok']);self.assertFalse(self.reset(code)['ok'])
        self.owner.refresh_from_db();self.assertFalse(self.owner.email_verified)
        self.assertTrue(self.owner.check_password('Access-replacement-password-573!'))
        self.assertIsNone(self.call('{me{id}}')['me'])

    def test_local_profile_and_active_guards_apply_to_send_and_consumption(self):
        self.send();verification=self.code();self.recovery();recovery=self.code()
        Persona.objects.create(user=self.owner,index=1)
        with override_settings(FUZCAKE_ENABLED=False):
            self.assertFalse(self.send()['ok']);self.assertFalse(self.confirm(verification)['ok'])
            before=len(mail.outbox);self.assertTrue(self.recovery()['ok']);self.assertEqual(len(mail.outbox),before)
            self.assertFalse(self.reset(recovery)['ok'])
        Persona.objects.filter(user=self.owner).delete()
        User.objects.filter(pk=self.owner.pk).update(is_local_admin=True)
        with override_settings(FUZZY_PANCAKE_ENVIRONMENT='production',DEBUG=False):
            self.assertFalse(self.send()['ok']);self.assertFalse(self.reset(recovery)['ok'])
        User.objects.filter(pk=self.owner.pk).update(is_local_admin=False,is_active=False)
        self.assertFalse(self.send()['ok']);self.assertFalse(self.reset(recovery)['ok'])

    def test_current_password_snapshot_cannot_verify_after_a_password_change(self):
        self.send();code=self.code();snapshot=User.objects.get(pk=self.owner.pk)
        self.owner.set_password('Changed-before-proof-573!');self.owner.save()
        from django.test import RequestFactory
        request=RequestFactory().post('/graphql/')
        from apps.core.errors import DomainError
        with self.assertRaises(DomainError):services.consume_token(request,code,'VERIFY_EMAIL',credential_owner=snapshot)
        self.assertIsNone(ContactToken.objects.get().consumed_at)

    @override_settings(AUTH_RATE_LIMIT=2)
    def test_failed_verification_attempts_consume_a_shared_signin_budget(self):
        self.send();code=self.code()
        self.assertFalse(self.confirm('incorrect-code')['ok'])
        self.assertEqual(self.confirm(code)['errors'][0]['code'],'RATE_LIMITED')
        self.owner.refresh_from_db();self.assertFalse(self.owner.email_verified)
        self.assertGreaterEqual(RateBucket.objects.count(),2)

    def test_owner_scope_change_does_not_change_another_accounts_password(self):
        self.browser.force_login(self.other)
        result=self.call('mutation($id:ID!){changePassword(currentPassword:"'+PASSWORD+'",newPassword:"Access-new-password-537!",expectedAccountId:$id){ok errors{code field}}}',{'id':str(self.owner.pk)})['changePassword']
        self.assertEqual(result['errors'][0]['field'],'expectedAccountId')
        self.other.refresh_from_db();self.assertTrue(self.other.check_password(PASSWORD))

    def test_changing_password_revokes_a_previously_mailed_reset_code(self):
        self.recovery();old=self.code();self.browser.force_login(self.owner)
        result=self.call('mutation{changePassword(currentPassword:"'+PASSWORD+'",newPassword:"Access-new-password-537!"){ok}}')['changePassword']
        self.assertTrue(result['ok']);self.assertFalse(self.reset(old)['ok'])
        self.owner.refresh_from_db();self.assertTrue(self.owner.check_password('Access-new-password-537!'))

    def test_verification_mutations_require_csrf_and_do_not_accept_role(self):
        browser=Client(enforce_csrf_checks=True)
        query='mutation{requestSignInEmailVerification(identifier:"avery_stone",password:"'+PASSWORD+'"){ok}}'
        self.assertEqual(browser.post('/graphql/',{'query':query},content_type='application/json').status_code,403)
        csrf=browser.get('/auth/csrf/').json()['csrfToken']
        result=browser.post('/graphql/',{'query':query},content_type='application/json',HTTP_X_CSRFTOKEN=csrf).json()
        self.assertTrue(result['data']['requestSignInEmailVerification']['ok'])
        injected=query.replace('password:', 'role:"ADMIN",password:')
        self.assertIn('errors',browser.post('/graphql/',{'query':injected},content_type='application/json',HTTP_X_CSRFTOKEN=csrf).json())

    def test_email_required_signup_rejects_missing_email_before_creating_any_account(self):
        from django.test import RequestFactory
        from apps.core.errors import DomainError
        policy=copy.deepcopy(settings.POLICY);policy['accounts']['registration']['email_verification_required']=True
        with override_settings(POLICY=policy):
            with self.assertRaises(DomainError) as error:
                services.register(RequestFactory().post('/graphql/'),username='new_account',display_name='Avery Stone',password=PASSWORD,accept_terms=True,accept_privacy=True,phone_number='+84901234567')
        self.assertEqual(error.exception.field,'email');self.assertFalse(User.objects.filter(username='new_account').exists())

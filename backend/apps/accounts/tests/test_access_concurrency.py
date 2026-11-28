# SPDX-License-Identifier: AGPL-3.0-only
"""Password reset proof must be consumed once across PostgreSQL connections."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from django.core import mail
from django.db import connection, connections
from django.test import Client, TransactionTestCase, override_settings
from apps.accounts.models import User, ContactToken
from apps.accounts.services import issue_email_token

@skipUnless(connection.vendor=='postgresql','PostgreSQL row locks are required.')
@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',AUTH_RATE_LIMIT=100,
                   PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class AccountProofConcurrencyTests(TransactionTestCase):
    def test_only_one_reset_can_consume_the_same_code(self):
        owner=User.objects.create_user('concurrent_access','avery.stone@fuzcake.set','Access-original-password-537!',display_name='Avery Stone')
        issue_email_token(owner,'RESET_PASSWORD')
        code=mail.outbox[-1].body.split('Confirmation code: ')[1].splitlines()[0]
        barrier=Barrier(2)
        def reset(number):
            try:
                browser=Client(REMOTE_ADDR=f'127.0.0.{number+1}')
                barrier.wait(timeout=10)
                password=f'Concurrent-replacement-password-{number}-537!'
                result=browser.post('/graphql/',{'query':'mutation($t:String!,$p:String!){resetPassword(token:$t,newPassword:$p){ok errors{code}}}','variables':{'t':code,'p':password}},content_type='application/json').json()['data']['resetPassword']
                return result['ok'],password
            finally:connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(reset,[1,2]))
        self.assertEqual(sum(ok for ok,_ in results),1)
        owner.refresh_from_db();winner=next(password for ok,password in results if ok)
        self.assertTrue(owner.check_password(winner));self.assertFalse(owner.email_verified)
        self.assertIsNotNone(ContactToken.objects.get().consumed_at)

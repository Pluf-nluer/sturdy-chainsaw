# SPDX-License-Identifier: AGPL-3.0-only
"""Real browser and SMTP against an explicitly selected, isolated Mailpit inbox."""
import copy
import json
import os
import re
import signal
import subprocess
import time
from threading import Timer
from urllib.request import urlopen
from unittest import skipUnless
from django.conf import settings
from django.test import LiveServerTestCase, override_settings
from apps.accounts.models import User, ContactToken
from apps.legal.test_support import prepare_policies

@skipUnless(os.environ.get('RUN_FUZCAKE_ACCESS_BROWSER')=='1','Enable the isolated access browser suite explicitly.')
@override_settings(FUZCAKE_ENABLED=True,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',
                   EMAIL_HOST='127.0.0.1',EMAIL_PORT=18541,EMAIL_USE_TLS=False,EMAIL_USE_SSL=False,EMAIL_HOST_USER='',EMAIL_HOST_PASSWORD='',
                   CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:5179'],ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'])
class AccountAccessBrowserTests(LiveServerTestCase):
    def test_signup_verification_password_change_and_reset_with_lost_response(self):
        prepare_policies('FUZCAKE')
        directory=settings.BASE_DIR.parent/'frontend-fuzcake-v1'
        policy=copy.deepcopy(settings.POLICY);policy['accounts']['registration']['email_verification_required']=True
        log=open('/tmp/fuzcake-v39-access-vite.log','w');self.addCleanup(log.close)
        vite=subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port','5179'],cwd=directory,
             env={**os.environ,'FUZCAKE_API_TARGET':self.live_server_url},stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        self.addCleanup(lambda:self.stop_process(vite))
        for _ in range(100):
            if vite.poll() is not None:self.fail('The isolated access frontend did not start.')
            try:
                with urlopen('http://127.0.0.1:5179/verify-email',timeout=1) as response:
                    if response.status==200:break
            except OSError:time.sleep(.1)
        else:self.fail('The isolated access frontend did not become ready.')
        browser=subprocess.Popen(['node','tests/security-browser.mjs'],cwd=directory,
               env={**os.environ,'ACCESS_UI_URL':'http://127.0.0.1:5179'},stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,start_new_session=True)
        self.addCleanup(lambda:self.stop_process(browser))
        watchdog=Timer(150,lambda:self.stop_process(browser));watchdog.daemon=True;watchdog.start();self.addCleanup(watchdog.cancel)
        output=[]
        with override_settings(POLICY=policy):
            for line in browser.stdout:
                if line.strip() in ('READ_VERIFICATION_CODE','READ_RESET_CODE'):
                    match='verify your email' if line.strip()=='READ_VERIFICATION_CODE' else 'reset your password'
                    browser.stdin.write(self.mail_code(match)+'\n');browser.stdin.flush()
                else:output.append(line)
        self.assertEqual(browser.wait(timeout=10),0,''.join(output))
        owner=User.objects.get(username='avery_stone')
        self.assertTrue(owner.email_verified);self.assertFalse(owner.phone_verified)
        self.assertTrue(owner.check_password('Access-final-password-537!'))
        self.assertEqual(owner.role,'CUSTOMER');self.assertEqual(ContactToken.objects.filter(user=owner,consumed_at=None).count(),0)
        print(''.join(output))

    @staticmethod
    def mail_code(subject):
        # Only a loopback Mailpit inbox dedicated to this test is read. No token
        # is returned by a product endpoint, written to logs or put in a URL.
        with urlopen('http://127.0.0.1:18540/api/v1/messages',timeout=5) as response:messages=json.load(response)['messages']
        for message in messages:
            if subject in message['Subject'].lower() and any(row['Address']=='avery.stone@fuzcake.set' for row in message['To']):
                with urlopen('http://127.0.0.1:18540/api/v1/message/'+message['ID'],timeout=5) as response:body=json.load(response)['Text']
                return re.search(r'Confirmation code: ([A-Za-z0-9_-]+)',body)[1]
        raise AssertionError('The expected email was not received by the isolated inbox.')

    @staticmethod
    def stop_process(process):
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:return
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=5)

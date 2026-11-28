# SPDX-License-Identifier: AGPL-3.0-only
"""Real public pages and registration against isolated Django/Vite servers."""
import os
import signal
import subprocess
import time
from threading import Timer
import urllib.request
from unittest import skipUnless
from django.conf import settings
from django.test import LiveServerTestCase,override_settings
from apps.accounts.models import User
from .models import RegistrationAcceptance
from .services import publish
from .test_support import prepare_policies,policy_collection


@skipUnless(os.environ.get('RUN_FUZCAKE_POLICY_BROWSER')=='1','Enable the isolated policy browser suite explicitly.')
@override_settings(FUZCAKE_ENABLED=True,PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:5178'],ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'])
class PolicyBrowserTests(LiveServerTestCase):
    def test_policies_registration_stale_choice_and_saved_text(self):
        initial,actor=prepare_policies('FUZCAKE')
        directory=settings.BASE_DIR.parent/'frontend-fuzcake-v1'
        log=open('/tmp/fuzcake-v38-vite.log','w');self.addCleanup(log.close)
        vite=subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port','5178'],cwd=directory,
                env={**os.environ,'FUZCAKE_API_TARGET':self.live_server_url},stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
        self.addCleanup(lambda:self.stop_process(vite))
        for _ in range(100):
            if vite.poll() is not None:self.fail('The isolated Vite process could not start.')
            try:
                with urllib.request.urlopen('http://127.0.0.1:5178/policies',timeout=1) as response:
                    if response.status==200:break
            except OSError:time.sleep(.1)
        else:self.fail('The isolated policy frontend did not become ready.')
        browser=subprocess.Popen(['node','tests/policies-browser.mjs'],cwd=directory,
                    env={**os.environ,'POLICY_UI_URL':'http://127.0.0.1:5178','POLICY_TEST_PASSWORD':'Registration-browser-password-537!'},
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,bufsize=1,start_new_session=True)
        self.addCleanup(lambda:self.stop_process(browser))
        watchdog=Timer(180,lambda:self.stop_process(browser));watchdog.daemon=True;watchdog.start();self.addCleanup(watchdog.cancel)
        output=[];activated=False
        for line in browser.stdout:
            output.append(line)
            if line.strip()=='ACTIVATE_NEXT_POLICY':
                values=policy_collection('FUZCAKE')
                for doc in values['documents']:
                    if doc['slug']=='terms':
                        doc['version']='2026.11.22-v2'
                        doc['sections'][0]['paragraphs'].append('This edition explains the saved registration choices in additional detail.')
                publish(actor,values,'FUZCAKE',1);activated=True
        code=browser.wait(timeout=10)
        self.assertEqual(code,0,''.join(output));self.assertTrue(activated)
        user=User.objects.get(username='june_baker')
        self.assertEqual(user.role,'CUSTOMER');self.assertFalse(user.email_verified)
        self.assertEqual(User.objects.filter(username='june_baker').count(),1)
        acceptance=RegistrationAcceptance.objects.get(user=user)
        self.assertEqual(acceptance.terms.version,'2026.11.22-v2')
        self.assertNotEqual(str(acceptance.publication_id),initial['id'])
        self.assertEqual(RegistrationAcceptance.objects.count(),1)
        print(''.join(output))

    @staticmethod
    def stop_process(process):
        try:os.killpg(process.pid,signal.SIGTERM)
        except ProcessLookupError:return
        try:process.wait(timeout=5)
        except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait(timeout=5)

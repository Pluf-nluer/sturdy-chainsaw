# SPDX-License-Identifier: AGPL-3.0-only
"""Optional Chromium checks against a real Django test server and isolated data."""
import os
import signal
from pathlib import Path
import subprocess
import time
import urllib.request
from unittest import skipUnless

from django.conf import settings
from django.test import LiveServerTestCase, override_settings
from apps.accounts.models import User
from .models import Persona, Wallet, WalletEntry, WalletTopup
from .test_wallet import configuration


@skipUnless(os.environ.get('RUN_FUZCAKE_WALLET_BROWSER') == '1', 'Enable the isolated browser suite explicitly.')
@override_settings(FUZCAKE_ENABLED=True, PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'],
                   CSRF_TRUSTED_ORIGINS=['http://127.0.0.1:5177'], ALLOWED_HOSTS=['localhost','127.0.0.1','testserver'])
class WalletBrowserTests(LiveServerTestCase):
    def test_complete_topup_flow_and_lost_response_recovery(self):
        directory = settings.BASE_DIR.parent/'frontend-fuzcake-v1'
        password = 'Wallet-browser-password-537!'
        user = User.objects.create_user('wallet_browser', 'john.atkinson@fuzcake.set', password,
                                        display_name='John Atkinson', email_verified=True, phone_verified=True)
        Persona.objects.create(user=user, index=1)
        wallet = Wallet.objects.create(user=user, balance=10000000, held_balance=1250000)
        WalletEntry.objects.create(wallet=wallet, reference='opening-credit', amount=wallet.balance)
        other = User.objects.create_user('wallet_browser_other', 'alex.bennett@fuzcake.set', password,
                                         display_name='Alex Bennett', email_verified=True, phone_verified=True)
        Persona.objects.create(user=other, index=2)
        other_wallet = Wallet.objects.create(user=other, balance=10000000)
        WalletEntry.objects.create(wallet=other_wallet, reference='opening-credit', amount=other_wallet.balance)
        log = open('/tmp/fuzcake-v37-wallet-vite.log', 'w')
        self.addCleanup(log.close)
        process = subprocess.Popen(['npm','run','dev','--','--host','127.0.0.1','--port','5177'], cwd=directory,
                    env={**os.environ, 'FUZCAKE_API_TARGET':self.live_server_url}, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.addCleanup(lambda: self.stop_process(process))
        for _ in range(100):
            if process.poll() is not None:
                self.fail('The isolated Vite process could not start. Check its test log.')
            try:
                with urllib.request.urlopen('http://127.0.0.1:5177/wallet', timeout=1) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(.1)
        else:
            self.fail('The isolated Vite process did not become ready.')
        with override_settings(EXPERIENCE=configuration()):
            result = subprocess.run(['node','tests/wallet-browser.mjs'], cwd=directory,
                        env={**os.environ, 'WALLET_UI_URL':'http://127.0.0.1:5177/wallet', 'WALLET_TEST_PASSWORD':password},
                        capture_output=True, text=True, timeout=150)
        self.assertEqual(result.returncode, 0, result.stdout+'\n'+result.stderr)
        wallet.refresh_from_db()
        self.assertEqual(wallet.balance, 10500000)
        self.assertEqual(wallet.held_balance, 1250000)
        self.assertEqual(wallet.entries.count(), 2)
        other_wallet.refresh_from_db(); self.assertEqual(other_wallet.balance, 10000000)
        self.assertEqual(WalletTopup.objects.filter(state='COMPLETED').count(), 1)
        self.assertEqual(WalletTopup.objects.filter(state='CANCELLED').count(), 1)
        print(result.stdout)

    @staticmethod
    def stop_process(process):
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill(); process.wait(timeout=5)

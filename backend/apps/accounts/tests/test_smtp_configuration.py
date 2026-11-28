# SPDX-License-Identifier: AGPL-3.0-only
"""Resolve real Django SMTP configuration in a fresh process without sending mail."""
import os
import subprocess
import sys
from django.conf import settings
from django.test import SimpleTestCase

class SmtpConfigurationTests(SimpleTestCase):
    def test_secure_smtp_flags_resolve_and_conflicting_or_invalid_flags_stop_startup(self):
        for tls,ssl,valid in [('false','false',True),('true','false',True),('false','true',True),('true','true',False),('sometimes','false',False)]:
            with self.subTest(tls=tls,ssl=ssl):
                environment={**os.environ,'DJANGO_SETTINGS_MODULE':'config.settings','FUZZY_PANCAKE_ENV_FILE':str(settings.BASE_DIR.parent/'.env.template'),
                             'DJANGO_SECRET_KEY':'smtp-configuration-test-only','DJANGO_TEST_SQLITE':'1','EMAIL_USE_TLS':tls,'EMAIL_USE_SSL':ssl}
                result=subprocess.run([sys.executable,'-c','import django; django.setup(); from django.core.mail import get_connection; c=get_connection(); assert c.use_tls == '+str(tls=='true')+'; assert c.use_ssl == '+str(ssl=='true')],
                                      cwd=settings.BASE_DIR,env=environment,capture_output=True,text=True,timeout=20)
                self.assertEqual(result.returncode==0,valid)

# SPDX-License-Identifier: AGPL-3.0-only
"""Legacy local-only identities remain blocked outside local development."""
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.accounts.backends import LocalAwareBackend


class LegacyAccountSafetyTests(TestCase):
    def test_old_local_admin_is_not_exposed_by_configuration_rename(self):
        user=User.objects.create_user('legacy_admin','legacy@example.test','Preserved-password-1234',
            display_name='Legacy Administrator',role='ADMIN',is_staff=True,is_superuser=True,is_local_admin=True)
        with override_settings(DEBUG=False,FUZZY_PANCAKE_ENVIRONMENT='production',NGROK_ENDPOINT=''):
            self.assertFalse(LocalAwareBackend().user_can_authenticate(user))

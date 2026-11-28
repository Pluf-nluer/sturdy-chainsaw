# SPDX-License-Identifier: AGPL-3.0-only
"""Check feature policy, account isolation, browser sign-in and no fake metrics."""
from copy import deepcopy
from django.conf import settings
from django.test import TestCase, Client, override_settings
from apps.accounts.models import User


class ActivityTests(TestCase):
    """Exercise API and server-rendered UI without introducing activity records."""

    databases = {'default', 'activity'}

    def setUp(self):
        """Use a regular buyer, not an administrator or a staff impersonation."""
        from apps.activity.models import ActivityNamespace
        ActivityNamespace.objects.create(pk=1, value=settings.ACTIVITY_ACCOUNT_NAMESPACE)
        self.user = User.objects.create_user('reader', 'reader@example.test', 'Example-password-1234', display_name='Reader')

    def api(self):
        """Read the current account's statistics through the GraphQL envelope."""
        return self.client.post('/graphql/', {'query': '{myActivityStatistics{ok metrics{searchCount productViewCount} errors{code severity}}}'}, content_type='application/json').json()['data']['myActivityStatistics']

    def policy(self, enabled=True, roles='CUSTOMER'):
        """Create a test module policy without mutating global settings."""
        policy = deepcopy(settings.POLICY)
        policy['activity'].update(statistics_enabled=enabled, statistics_allowed_roles=roles)
        return policy

    def test_guests_cannot_read_statistics_or_dashboard(self):
        """Unauthenticated access produces no metrics and redirects HTML to sign-in."""
        self.assertEqual(self.api()['errors'][0]['code'], 'AUTH_REQUIRED')
        self.assertEqual(self.client.get('/activity/').status_code, 302)

    def test_default_disabled_and_role_gate_are_independent(self):
        """Both module enablement and an allowed account role are required."""
        self.client.force_login(self.user)
        with override_settings(POLICY=self.policy(enabled=False)):
            self.assertEqual(self.api()['errors'][0]['code'], 'FEATURE_DISABLED')
            self.assertContains(self.client.get('/activity/'), 'This feature is disabled', status_code=403)
        with override_settings(POLICY=self.policy(roles='SELLER,ADMIN')):
            self.assertEqual(self.api()['errors'][0]['code'], 'AUTH_FORBIDDEN')
            self.assertEqual(self.client.get('/activity/').status_code, 403)

    def test_eligible_user_gets_unavailable_not_fake_zeroes(self):
        """Enabling the interface does not enable collection or return successful stats."""
        self.client.force_login(self.user)
        with override_settings(POLICY=self.policy()):
            result = self.api()
            self.assertFalse(result['ok'])
            self.assertIsNone(result['metrics'])
            self.assertEqual(result['errors'][0]['code'], 'ACTIVITY_DATA_UNAVAILABLE')
            response = self.client.get('/activity/')
            self.assertContains(response, 'No activity data is available')
            self.assertIn('no-store', response['Cache-Control'])
            self.assertIn('private', response['Cache-Control'])
            capabilities = self.client.post('/graphql/', {'query': '{myActivityAccess{allowed collectionEnabled statisticsAvailable role}}'}, content_type='application/json').json()
            self.assertEqual(capabilities['data']['myActivityAccess'], {'allowed': True, 'collectionEnabled': False, 'statisticsAvailable': False, 'role': 'CUSTOMER'})

    def test_collection_endpoint_stays_unimplemented(self):
        """Feature enablement never converts the collection placeholder into a sink."""
        self.client.force_login(self.user)
        with override_settings(POLICY=self.policy()):
            result = self.client.post('/api/activity/', {'event': 'product_view'})
        self.assertEqual(result.status_code, 501)
        self.assertEqual(result.json()['error']['code'], 'FEATURE_UNAVAILABLE')

    def test_browser_login_keeps_csrf_and_rejects_external_redirects(self):
        """Django's login form requires CSRF and validates the next destination."""
        browser = Client(enforce_csrf_checks=True)
        response = browser.get('/activity/login/')
        self.assertEqual(response.status_code, 200)
        credentials = {'username': 'reader', 'password': 'Example-password-1234', 'next': 'https://attacker.example.test/'}
        self.assertEqual(browser.post('/activity/login/', credentials).status_code, 403)
        credentials['csrfmiddlewaretoken'] = browser.cookies['csrftoken'].value
        response = browser.post('/activity/login/', credentials)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], '/activity/')
        self.assertEqual(browser.get('/activity/logout/').status_code, 405)

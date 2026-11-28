# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the browser Host/Origin contract used by the loopback workbench proxy."""
import json
from django.test import Client, SimpleTestCase, override_settings


@override_settings(ALLOWED_HOSTS=['127.0.0.1'], CSRF_TRUSTED_ORIGINS=[], NGROK_HOST='', DEBUG=False)
class FrontendProxyCsrfTests(SimpleTestCase):
    def setUp(self):
        self.browser = Client(enforce_csrf_checks=True)
        self.host = '127.0.0.1:49171'
        self.token = self.browser.get('/auth/csrf/', HTTP_HOST=self.host).json()['csrfToken']

    def request(self, origin, token=True):
        headers = {'HTTP_HOST': self.host, 'HTTP_ORIGIN': origin}
        if token:
            headers['HTTP_X_CSRFTOKEN'] = self.token
        return self.browser.post('/graphql/', json.dumps({'query': '{ publicConfig { username { maxLength } } }'}),
                                 content_type='application/json', **headers)

    def test_browser_authority_with_dynamic_port_passes_without_widening_trusted_origins(self):
        response = self.request('http://' + self.host)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn('errors', response.json())

    def test_foreign_origin_and_missing_token_still_fail(self):
        self.assertEqual(self.request('http://attacker.example.test').status_code, 403)
        self.assertEqual(self.request('http://' + self.host, token=False).status_code, 403)

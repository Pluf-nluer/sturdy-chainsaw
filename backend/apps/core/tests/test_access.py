# SPDX-License-Identifier: AGPL-3.0-only
"""Optional ngrok configuration, HTTPS forwarding and CSRF isolation."""
import io
import json
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.http import JsonResponse
from django.test import Client, RequestFactory, SimpleTestCase, override_settings
from config.access import configure_access, parse_endpoint
from apps.core.access import TunnelAccessMiddleware


class AccessConfigTests(SimpleTestCase):
    """One endpoint derives exact host, origin, cookie and debug settings."""

    def base(self):
        """Return an isolated namespace matching ordinary local defaults."""
        return {'ALLOWED_HOSTS': ['localhost', 'api'], 'CSRF_TRUSTED_ORIGINS': [],
                'SESSION_COOKIE_SECURE': False, 'CSRF_COOKIE_SECURE': False, 'DEBUG': True}

    def test_disabled_by_default(self):
        """Empty endpoint does not widen hosts or enable proxy trust."""
        state = self.base()
        configure_access(state, {})
        self.assertEqual(state['NGROK_ENDPOINT'], '')
        self.assertEqual(state['ALLOWED_HOSTS'], ['localhost', 'api'])
        self.assertFalse(state['SESSION_COOKIE_SECURE'])
        self.assertTrue(state['DEBUG'])
        self.assertIsNone(state['SECURE_PROXY_SSL_HEADER'])

    def test_exact_origin_and_secure_defaults(self):
        """Accept ngrok/custom DNS origins and normalize only an optional root slash."""
        state = self.base()
        configure_access(state, {'NGROK_ENDPOINT': 'https://Example.ngrok-free.app:443/'})
        self.assertEqual(state['NGROK_ENDPOINT'], 'https://example.ngrok-free.app')
        self.assertIn('example.ngrok-free.app', state['ALLOWED_HOSTS'])
        self.assertEqual(state['CSRF_TRUSTED_ORIGINS'], ['https://example.ngrok-free.app'])
        self.assertTrue(state['SESSION_COOKIE_SECURE'])
        self.assertTrue(state['CSRF_COOKIE_SECURE'])
        self.assertFalse(state['DEBUG'])
        self.assertFalse(state['USE_X_FORWARDED_HOST'])
        self.assertEqual(parse_endpoint('https://tunnel.example.com')[1], 'tunnel.example.com')

    def test_invalid_endpoint_and_wildcard_settings_fail_closed(self):
        """Never accept wildcard origins, local IPs, credentials or URL payload paths."""
        for url in ['http://x.ngrok.app', 'https://localhost', 'https://127.0.0.1', 'https://[::1]',
                    'https://user:password@x.ngrok.app', 'https://x.ngrok.app/graphql/',
                    'https://x.ngrok.app?secret=1', 'https://x.ngrok.app#fragment',
                    'https://*.ngrok.app', 'https://x.ngrok.app:8443', ' https://x.ngrok.app',
                    'https://x.local', 'https://x.ngrok.app?', 'https://x.ngrok.app#']:
            with self.subTest(url=url), self.assertRaises(ImproperlyConfigured):
                parse_endpoint(url)
        for key, value in [('ALLOWED_HOSTS', ['*']), ('CSRF_TRUSTED_ORIGINS', ['https://*.ngrok.app'])]:
            state = self.base()
            state[key] = value
            with self.assertRaises(ImproperlyConfigured):
                configure_access(state, {'NGROK_ENDPOINT': 'https://x.ngrok.app'})


@override_settings(NGROK_HOST='example.ngrok-free.app', NGROK_ENDPOINT='https://example.ngrok-free.app',
                   ALLOWED_HOSTS=['example.ngrok-free.app', 'localhost', 'testserver'],
                   CSRF_TRUSTED_ORIGINS=['https://example.ngrok-free.app'],
                   SESSION_COOKIE_SECURE=True, CSRF_COOKIE_SECURE=True, DEBUG=False)
class TunnelRequestTests(SimpleTestCase):
    """A test tunnel must keep CSRF and use the last ngrok protocol value."""

    def test_protocol_is_scoped_and_last_value_wins(self):
        """Ignore forged forwarding headers for localhost; reject HTTP tunnel input."""
        middleware = TunnelAccessMiddleware(lambda request: JsonResponse({'secure': request.is_secure()}))
        factory = RequestFactory()
        for host, protocol, expected in [('localhost', 'https', False), ('example.ngrok-free.app', 'http, https', True)]:
            request = factory.get('/', HTTP_HOST=host, HTTP_X_FORWARDED_PROTO=protocol)
            self.assertEqual(json.loads(middleware(request).content)['secure'], expected)
        for value in ('https, http', '', 'http'):
            request = factory.get('/', HTTP_HOST='example.ngrok-free.app', HTTP_X_FORWARDED_PROTO=value)
            response = middleware(request)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(json.loads(response.content)['error']['code'], 'TUNNEL_HTTPS_REQUIRED')

    def test_csrf_origin_checks_and_secure_cookie_survive_tunnel(self):
        """Require token and correct origin even when tunnel handling is enabled."""
        client = Client(enforce_csrf_checks=True)
        headers = {'HTTP_HOST': 'example.ngrok-free.app', 'HTTP_X_FORWARDED_PROTO': 'https'}
        token = client.get('/auth/csrf/', **headers).json()['csrfToken']
        self.assertTrue(client.cookies['csrftoken']['secure'])
        query = {'query': '{publicConfig{version}}'}
        self.assertEqual(client.post('/graphql/', query, content_type='application/json', **headers).status_code, 403)
        good = {**headers, 'HTTP_X_CSRFTOKEN': token, 'HTTP_ORIGIN': 'https://example.ngrok-free.app'}
        result = client.post('/graphql/', query, content_type='application/json', **good)
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('errors', result.json())
        good['HTTP_ORIGIN'] = 'https://attacker.ngrok-free.app'
        self.assertEqual(client.post('/graphql/', query, content_type='application/json', **good).status_code, 403)

    def test_forwarded_host_does_not_bypass_allowlist(self):
        """The actual Host remains authoritative; another ngrok subdomain is rejected."""
        response = Client().get('/auth/csrf/', HTTP_HOST='attacker.ngrok-free.app',
                              HTTP_X_FORWARDED_HOST='example.ngrok-free.app', HTTP_X_FORWARDED_PROTO='https')
        self.assertEqual(response.status_code, 400)

    def test_access_info_contains_only_nonsecret_values(self):
        """Operator output provides effective URLs and cookie/debug state."""
        output = io.StringIO()
        call_command('access_info', stdout=output)
        result = json.loads(output.getvalue())
        self.assertEqual(result['csrfUrl'], 'https://example.ngrok-free.app/auth/csrf/')
        self.assertFalse(result['debug'])
        self.assertNotIn('SECRET', output.getvalue())

# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the live-smoke protocol with explicit API and native responses."""
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import re
import runpy
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


class Response(io.BytesIO):
    status = 200

    def __init__(self, payload):
        super().__init__(json.dumps(payload).encode())


class SmokeTests(unittest.TestCase):
    def execute(self, reported, override='', api_errors=False, native_errors=False):
        """Run the actual smoke script; replace transport and the tested version loader only."""
        requests = []
        version = ModuleType('config.version')
        version.software_version = lambda: ROOT.joinpath('VERSION').read_text().strip()

        def validate(value):
            if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', value):
                raise ValueError('Invalid deployment version')
            return value

        version.validate_version = validate

        def open_request(request, **kwargs):
            requests.append(request)
            url = request if isinstance(request, str) else request.full_url
            if url.endswith('/health/live/') or url.endswith('/health/ready/'):
                return Response({'status': 'ok'})
            if url.endswith('/auth/csrf/'):
                return Response({'csrfToken': 'isolated-smoke-token'})
            if url == 'http://api:18471/graphql/':
                self.assertEqual(request.get_header('X-csrftoken'), 'isolated-smoke-token')
                self.assertIn('serviceVersion', json.loads(request.data)['query'])
                return Response({'errors': ['API failed']} if api_errors else {'data': {'serviceVersion': reported}})
            self.assertEqual(url, 'http://native.test/graphql/')
            return Response({'errors': ['Native failed']} if native_errors else {'data': {'__typename': 'Query'}})

        modules = {'config': ModuleType('config'), 'config.version': version}
        env = {'SERVICE_VERSION': override, 'SALEOR_API_URL': 'http://native.test/graphql/'}
        with patch.dict(os.environ, env), patch.dict(sys.modules, modules), patch(
                'urllib.request.build_opener', return_value=SimpleNamespace(open=open_request)), redirect_stdout(io.StringIO()):
            runpy.run_path(str(ROOT/'backend/smoke.py'), run_name='__main__')
        self.assertEqual(len(requests), 5)

    def test_packaged_version_and_empty_override(self):
        self.execute(ROOT.joinpath('VERSION').read_text().strip())

    def test_explicit_deployment_override(self):
        self.execute('42.3.1', override='42.3.1')

    def test_stale_foundation_version_is_rejected(self):
        with self.assertRaises(AssertionError):
            self.execute('0.1.0-foundation')

    def test_invalid_override_is_rejected(self):
        with self.assertRaises(ValueError):
            self.execute('8.0.1-guess', override='8.0.1-guess')

    def test_backend_graphql_errors_are_not_a_successful_smoke(self):
        with self.assertRaises(AssertionError):
            self.execute('42.3.1', override='42.3.1', api_errors=True)

    def test_native_graphql_errors_are_not_a_successful_smoke(self):
        with self.assertRaises(AssertionError):
            self.execute('42.3.1', override='42.3.1', native_errors=True)


if __name__ == '__main__':
    unittest.main()

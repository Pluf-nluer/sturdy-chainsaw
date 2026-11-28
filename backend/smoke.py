# SPDX-License-Identifier: AGPL-3.0-only
"""Live integration checks. Run after bootstrap using devctl smoke."""
import json
import os
import urllib.request
from http.cookiejar import CookieJar
from config.version import software_version, validate_version

expected_version = validate_version(os.environ.get('SERVICE_VERSION') or software_version())
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))
base = 'http://api:18471'
for endpoint in ('/health/live/', '/health/ready/'):
    with opener.open(base + endpoint, timeout=10) as response:
        assert response.status == 200, endpoint
with opener.open(base + '/auth/csrf/', timeout=10) as response:
    token = json.load(response)['csrfToken']
request = urllib.request.Request(base + '/graphql/',
    data=json.dumps({'query': '{serviceVersion publicConfig { version username { minLength maxLength } }}'}).encode(),
    headers={'Content-Type': 'application/json', 'X-CSRFToken': token})
with opener.open(request, timeout=10) as response:
    body = json.load(response)
    assert not body.get('errors'), body
    assert body['data']['serviceVersion'] == expected_version, body
request = urllib.request.Request(os.environ.get('SALEOR_API_URL', 'http://saleor:18472/graphql/'),
    data=b'{"query":"{ __typename }"}', headers={'Content-Type': 'application/json'})
with opener.open(request, timeout=20) as response:
    body = json.load(response)
    assert not body.get('errors') and body.get('data'), body
print('PASS: Django liveness/readiness, CSRF + GraphQL, PostgreSQL/cache, Saleor GraphQL')

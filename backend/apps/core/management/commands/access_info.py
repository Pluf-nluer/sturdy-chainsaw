# SPDX-License-Identifier: AGPL-3.0-only
"""Print non-secret application access configuration for deployer verification."""
import json
from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    """Expose effective tunnel mode and URL paths without credentials."""

    help = 'Show effective public access settings without secrets.'

    def handle(self, *args, **options):
        """Output JSON with tunnel state, URLs and effective cookie/debug settings."""
        origin = settings.NGROK_ENDPOINT
        self.stdout.write(json.dumps({'tunnelEnabled': bool(origin), 'endpoint': origin or None,
            'graphqlUrl': origin + '/graphql/' if origin else None,
            'csrfUrl': origin + '/auth/csrf/' if origin else None,
            'secureCookies': settings.SESSION_COOKIE_SECURE, 'debug': settings.DEBUG}, indent=2))

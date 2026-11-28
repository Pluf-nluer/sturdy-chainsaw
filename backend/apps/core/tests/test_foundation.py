# SPDX-License-Identifier: AGPL-3.0-only
import copy
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.db import IntegrityError, transaction
from django.test import Client, TestCase, SimpleTestCase
from apps.core.policy import load_policy
from apps.core.schema import SafeGraphQLView
from graphql import GraphQLError

class PolicyTests(SimpleTestCase):
    def test_bad_bounds_unknown_keys_and_wrong_types_are_rejected(self):
        import os
        for key, value in (
            ('POLICY_ACCOUNTS_DISPLAY_NAME_MIN_LENGTH', '101'),
            ('POLICY_ACCOUNTS_USERNAME_MAX_LENGTH', '31'),
            ('POLICY_AUTH_SESSION_SECONDS', 'true'),
            ('POLICY_AUTH_REMEMBERED_SESSION_SECONDS', '99999999'),
            ('POLICY_ACCOUNTS_USERNAME_PRESETS', 'NUMBER_ONLY,EN_CHARACTERS_ONLY'),
            ('POLICY_MODERATION_DETAILS_MAX_LENGTH', '5001'),
            ('POLICY_MODERATION_REPORTS_PER_WINDOW', '101'),
            ('POLICY_MODERATION_WINDOW_SECONDS', '86401'),
            ('POLICY_MODERATION_RETENTION_DAYS', '3651'),
            ('POLICY_MODERATION_REPORTS_PER_WINDOW', '0'),
            ('POLICY_MODERATION_ENABLED', 'sometimes'),
            ('POLICY_STORES_LOGO_UPLOADS_ENABLED', 'sometimes'),
            ('POLICY_STORES_LOGO_INPUT_MAX_BYTES', '5242881'),
            ('POLICY_STORES_LOGO_MAX_PIXELS', '16000001'),
            ('POLICY_STORES_LOGO_MAX_SIDE', '15'),
            ('POLICY_STORES_LOGO_MAX_SIDE', '1025'),
            ('POLICY_STORES_LOGO_MAX_BYTES', '1048577'),
            ('POLICY_STORES_LOGO_ALT_MAX_LENGTH', '181'),
            ('POLICY_ACTIVITY_RETENTION_DAYS', '366'),
            ('POLICY_ACTIVITY_REQUEST_MAX_BYTES', '9000'),
            ('POLICY_ACTIVITY_EVENTS_PER_MINUTE', '601'),
            ('POLICY_ACTIVITY_DURATION_MAX_MS', '60001'),
            ('POLICY_ACTIVITY_COLLECTION_ALLOWED_ROLES', 'ANONYMOUS'),
            ('POLICY_ACTIVITY_SEARCH_HISTORY_ENABLED', 'sometimes'),
            ('POLICY_CHECKOUT_EMAIL_MAX_LENGTH', '255'),
            ('POLICY_CHECKOUT_NAME_MAX_LENGTH', '151'),
            ('POLICY_CHECKOUT_MAX_DELIVERY_OPTIONS', '101'),
        ):
            with self.subTest(key=key), patch.dict(os.environ, {key: value}):
                with self.assertRaises(ImproperlyConfigured):
                    load_policy()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'invalid.toml'
            path.write_text('unknown = "POLICY_VERSION"')
            with self.assertRaises(ImproperlyConfigured):
                load_policy(path)

    def test_password_policy_is_enforced(self):
        with self.assertRaises(ValidationError):
            validate_password('short')
        with self.assertRaises(ValidationError):
            validate_password('x' * 129)

    def test_email_verification_requires_an_enabled_email_registration_field(self):
        import os
        with patch.dict(os.environ, {'POLICY_ACCOUNTS_REGISTRATION_EMAIL_ENABLED':'false',
                                     'POLICY_ACCOUNTS_REGISTRATION_EMAIL_VERIFICATION_REQUIRED':'true'}):
            with self.assertRaises(ImproperlyConfigured):load_policy()

    def test_internal_graphql_errors_are_sanitized(self):
        error = GraphQLError('password=secret SQL stack', original_error=RuntimeError('secret'))
        with self.assertLogs('apps.core.schema', level='ERROR'):
            formatted = SafeGraphQLView.format_error(error)
        self.assertNotIn('secret', json.dumps(formatted))
        self.assertEqual(formatted['extensions']['code'], 'INTERNAL_ERROR')

class AccountTests(TestCase):
    def make(self, username, **kwargs):
        return get_user_model().objects.create_user(username=username, display_name='Test User', password='Example-Password-1234', **kwargs)

    def test_email_or_phone_signup_is_supported_without_verification(self):
        email = self.make('email_user', email='USER@Example.com')
        phone = self.make('phone_user', phone_number='+84901234567')
        self.assertEqual(email.email, 'user@example.com')
        self.assertFalse(email.email_verified)
        self.assertFalse(phone.phone_verified)
        self.assertIsNone(phone.email)
        self.assertEqual(phone.role, 'CUSTOMER')

    def test_no_contact_and_invalid_phone_are_rejected(self):
        with self.assertRaises(ValidationError):
            self.make('no_contact')
        with self.assertRaises(ValidationError):
            self.make('bad_phone', phone_number='0901234567')

    def test_case_insensitive_uniqueness_survives_bypassing_model_validation(self):
        self.make('UniqueName', email='unique@example.com')
        User = get_user_model()
        for fields in (
            {'username':'uniquename', 'email':'other@example.com'},
            {'username':'other_name', 'email':'UNIQUE@EXAMPLE.COM'},
        ):
            with self.subTest(fields=fields), self.assertRaises(IntegrityError), transaction.atomic():
                User.objects.create(display_name='Other', **fields)

class EndpointTests(TestCase):
    def test_csrf_required_for_graphql_post(self):
        client = Client(enforce_csrf_checks=True)
        query = {'query':'{publicConfig {version username {minLength maxLength}}}'}
        self.assertEqual(client.post('/graphql/', query, content_type='application/json').status_code, 403)
        token = client.get('/auth/csrf/').json()['csrfToken']
        response = client.post('/graphql/', query, content_type='application/json', HTTP_X_CSRFTOKEN=token)
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertNotIn('errors', body)
        self.assertEqual(body['data']['publicConfig']['username']['maxLength'], 30)
        self.assertNotIn('SECRET', json.dumps(body))
        self.assertIn('X-Request-ID', response)

    def test_ready_fails_closed_on_dependency_failure(self):
        with patch('apps.core.views.Redis.from_url', side_effect=OSError('redis secret')):
            response = self.client.get('/health/ready/')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('secret', response.content.decode())
        self.assertEqual(self.client.get('/health/live/').status_code, 200)

    def test_unknown_field_returns_machine_code(self):
        response = self.client.post('/graphql/', {'query':'{doesNotExist}'}, content_type='application/json')
        self.assertEqual(response.json()['errors'][0]['extensions']['code'], 'VALIDATION_INVALID')

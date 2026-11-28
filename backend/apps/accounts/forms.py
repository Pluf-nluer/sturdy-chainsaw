# SPDX-License-Identifier: AGPL-3.0-only
"""Browser authentication follows the same verification policy as GraphQL login."""
from django import forms
from django.conf import settings
from django.contrib.auth.forms import AuthenticationForm


class PlatformAuthenticationForm(AuthenticationForm):
    """Preserve Django active-user checks and platform contact verification rules."""

    def clean(self):
        """Bound plaintext password size consistently with the GraphQL login API."""
        password = self.cleaned_data.get('password', '')
        if len(password) > settings.POLICY['accounts']['password']['max_length']:
            raise forms.ValidationError('The login details are incorrect.', code='invalid_login')
        return super().clean()

    def confirm_login_allowed(self, user):
        """Do not let the browser form bypass mandatory email/phone verification."""
        super().confirm_login_allowed(user)
        policy = settings.POLICY['accounts']['registration']
        if ((policy['email_verification_required'] and not user.email_verified)
                or (policy['phone_verification_required'] and not user.phone_verified)):
            raise forms.ValidationError('This account does not satisfy the sign-in requirements.', code='verification_required')

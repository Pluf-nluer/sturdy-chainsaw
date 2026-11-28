# SPDX-License-Identifier: AGPL-3.0-only
"""Browser sign-in for private server-rendered account interfaces."""
from django.contrib.auth.views import LoginView
from django.http import JsonResponse
from django.utils import timezone
from apps.core.errors import DomainError
from .services import throttle
from .forms import PlatformAuthenticationForm
from django.conf import settings


class RateLimitedLoginView(LoginView):
    """Django login with the same IP/user rate budgets and fixed session window."""

    authentication_form = PlatformAuthenticationForm

    def post(self, request, *args, **kwargs):
        """Limit credential attempts before Django validates the authentication form."""
        try:
            throttle('login-ip:' + request.META.get('REMOTE_ADDR', ''))
            throttle('login:' + request.POST.get('username', '').strip().lower())
        except DomainError as error:
            return JsonResponse({'error': error.as_dict()}, status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        """Use Django's session rotation and the platform's fixed login expiry."""
        from datetime import timedelta
        response = super().form_valid(form)
        self.request.session.set_expiry(timezone.now() + timedelta(seconds=settings.POLICY['auth']['session_seconds']))
        return response

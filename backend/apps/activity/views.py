# SPDX-License-Identifier: AGPL-3.0-only
"""Server-rendered private activity dashboard; no analytics or tracking scripts."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from .services import access_for, statistics_for
from apps.core.errors import DomainError


@never_cache
@login_required(login_url='/activity/login/')
def dashboard(request):
    """Show eligibility and an honest metrics or unavailable state; never query another user."""
    access = access_for(request, probe=False)
    metrics, message = None, ''
    if access['allowed']:
        try:
            metrics = statistics_for(request)
        except DomainError as error:
            message = error.message
    return render(request, 'activity/dashboard.html', {'access': access, 'metrics': metrics, 'error_message': message}, status=200 if access['allowed'] else 403)

# SPDX-License-Identifier: AGPL-3.0-only
"""Django authentication with explicit local administrator isolation."""
from django.conf import settings
from django.contrib.auth.backends import ModelBackend


def local_provisioning_allowed():
    """Allow development provisioning only in local DEBUG mode without a tunnel."""
    return settings.FUZZY_PANCAKE_ENVIRONMENT == 'local' and settings.DEBUG and not settings.NGROK_ENDPOINT


class LocalAwareBackend(ModelBackend):
    """Prevent local-only admins from authenticating or restoring sessions remotely."""

    def user_can_authenticate(self, user):
        """Honor Django active status and reject local admins outside local mode."""
        if not super().user_can_authenticate(user) or (user.is_local_admin and not local_provisioning_allowed()):
            return False
        if not settings.FUZCAKE_ENABLED:
            from apps.fuzcake.models import Persona
            if Persona.objects.filter(user=user).exists():
                return False
        return True

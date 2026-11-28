# SPDX-License-Identifier: AGPL-3.0-only
from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    name = 'apps.notifications'

    def ready(self):
        from . import signals  # noqa: F401

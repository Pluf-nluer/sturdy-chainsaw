# SPDX-License-Identifier: AGPL-3.0-only
from django.conf import settings
from django.core.exceptions import ValidationError

class PolicyPasswordValidator:
    """Enforce server-controlled password bounds in all Django validators."""
    def validate(self, password, user=None):
        bounds = settings.POLICY["accounts"]["password"]
        if not bounds["min_length"] <= len(password) <= bounds["max_length"]:
            raise ValidationError(self.get_help_text(), code="PASSWORD_LENGTH_INVALID")

    def get_help_text(self):
        p = settings.POLICY["accounts"]["password"]
        return f"Password must contain between {p['min_length']} and {p['max_length']} characters."

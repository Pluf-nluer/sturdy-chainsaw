# SPDX-License-Identifier: AGPL-3.0-only
"""Validated deployment defaults for the reusable marketplace interface."""
import os
from django.core.exceptions import ImproperlyConfigured


def load_experience(environ=None):
    """Reject invalid operator configuration before starting the application."""
    env = os.environ if environ is None else environ
    bounds = {
        'MARKETPLACE_AUCTION_MAX_DAYS': (30, 1, 3650),
        'COMMUNITY_POSTS_PER_HOUR': (20, 1, 10000),
        'COMMUNITY_COMMENTS_PER_HOUR': (60, 1, 10000),
        'DEFAULT_LOW_STOCK_THRESHOLD': (10, 1, 1000000),
        'PRODUCT_REVIEW_WINDOW_DAYS': (14, 1, 3650),
        'MEDIA_MAX_FILE_SIZE_MB': (50, 1, 1024),
        'MESSAGE_MEDIA_RETENTION_DAYS': (14, 1, 3650),
        'FUZCAKE_WALLET_TOPUP_MAX_AMOUNT': (50000000, 1, 999999999999999999),
        'FUZCAKE_WALLET_TOPUPS_PER_HOUR': (60, 1, 10000),
        'FUZCAKE_WALLET_STATEMENT_PAGE_SIZE': (50, 1, 100),
    }
    result = {}
    for name, (default, minimum, maximum) in bounds.items():
        try:
            value = int(env.get(name, default))
            if not minimum <= value <= maximum:
                raise ValueError()
        except (ValueError, TypeError):
            raise ImproperlyConfigured(f'{name} must be an integer between {minimum} and {maximum}.') from None
        result[name] = value
    brand = env.get('PLATFORM_NAME', 'Fuzzy Pancake').strip()
    if not brand or len(brand) > 100 or any(ord(c) < 32 for c in brand):
        raise ImproperlyConfigured('PLATFORM_NAME must contain 1 to 100 display characters.')
    result['PLATFORM_NAME'] = brand
    enabled = env.get('FUZCAKE_WALLET_TOPUP_ENABLED', 'false').strip().lower()
    if enabled not in ('true', 'false'):
        raise ImproperlyConfigured('FUZCAKE_WALLET_TOPUP_ENABLED must be true or false.')
    result['FUZCAKE_WALLET_TOPUP_ENABLED'] = enabled == 'true'
    return result

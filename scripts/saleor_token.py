# SPDX-License-Identifier: AGPL-3.0-only
"""Cryptographically generated raw app tokens for pinned native Saleor."""
import secrets
import string

APP_TOKEN_LENGTH=30


def generate_app_token():
    return ''.join(secrets.choice(string.ascii_letters+string.digits) for _ in range(APP_TOKEN_LENGTH))

# SPDX-License-Identifier: AGPL-3.0-only
"""Shared builtin customer names and guarded catalog fixture utilities."""
from django.core.management.base import CommandError
from .backends import local_provisioning_allowed

CUSTOMER_NAMES = (
    'Amber Collector', 'Blake Collector', 'Cameron Collector', 'Drew Collector',
    'Ellis Collector', 'Finley Collector', 'Gray Collector', 'Harper Collector',
    'Indigo Collector', 'Jordan Collector', 'Kai Collector', 'Logan Collector',
    'Morgan Collector', 'Noel Collector', 'Oakley Collector', 'Parker Collector',
    'Quinn Collector', 'Riley Collector', 'Sage Collector', 'Taylor Collector',
)


def require_local():
    if not local_provisioning_allowed():
        raise CommandError('Catalog fixture utilities require local DEBUG mode without a tunnel. Use builtin-setup for managed active data.')

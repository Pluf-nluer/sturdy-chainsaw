# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded cleanup of old simulated challenges, preserving unexpired proof references."""
from django.core.management.base import BaseCommand
from apps.accounts.phone_demo import prune


class Command(BaseCommand):
    help='Remove a bounded batch of old simulated phone challenges and expired associated demo proofs.'

    def handle(self,*args,**options):
        self.stdout.write(f'Demo phone challenges removed: {prune()}.')

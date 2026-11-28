# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.grading.returns import prune


class Command(BaseCommand):
    help = 'Redact one bounded batch of expired terminal demo grading-return addresses and timeline text.'

    def handle(self, *args, **options):
        self.stdout.write(f'Demo grading returns redacted: {prune()}.')

# SPDX-License-Identifier: AGPL-3.0-only
"""Remove expired GradeSubmit note/evidence details without changing workflow state."""
from django.core.management.base import BaseCommand
from apps.grading.journey import prune_events


class Command(BaseCommand):
    help = 'Redact one configured batch of expired GradeSubmit event text and evidence.'

    def handle(self, *args, **options):
        self.stdout.write(str(prune_events()))

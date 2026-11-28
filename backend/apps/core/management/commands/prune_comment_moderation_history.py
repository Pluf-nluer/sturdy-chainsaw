# SPDX-License-Identifier: AGPL-3.0-only
"""Run comment-decision retention cleanup synchronously without a task broker."""
from django.core.management.base import BaseCommand
from apps.core.tasks import prune_comment_moderation_history


class Command(BaseCommand):
    help = 'Delete comment moderation events older than the configured retention window.'

    def handle(self, *args, **options):
        count = prune_comment_moderation_history.run()
        self.stdout.write(f'Expired comment moderation events removed: {count}.')

# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.auctions.previews import prune_follows


class Command(BaseCommand):
    help='Remove one bounded batch of expired unfollowed demo auction-preview preferences.'
    def handle(self,*args,**options):
        self.stdout.write(f'Inactive auction preview follows removed: {prune_follows()}.')

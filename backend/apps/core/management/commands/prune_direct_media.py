# SPDX-License-Identifier: AGPL-3.0-only
"""Run one bounded private-message media maintenance batch."""
from django.core.management.base import BaseCommand
from apps.conversations.direct_files import prune

class Command(BaseCommand):
    help = 'Expire and delete one batch of private message attachments.'
    def handle(self,*args,**options):
        result=prune()
        self.stdout.write(' '.join(key+'='+str(value) for key,value in result.items()))

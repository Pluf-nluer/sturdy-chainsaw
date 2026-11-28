# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit operator publication; never run by ordinary bootstrap automatically."""
from django.core.management.base import BaseCommand, CommandError
from apps.accounts.models import User
from apps.core.errors import DomainError
from apps.legal.content import load
from apps.legal.services import publish


class Command(BaseCommand):
    help = 'Publish a reviewed policy collection and activate it at the expected revision.'

    def add_arguments(self, parser):
        parser.add_argument('--source', required=True)
        parser.add_argument('--scope', choices=['DEPLOYMENT','FUZCAKE'], required=True)
        parser.add_argument('--actor', required=True)
        parser.add_argument('--expected-revision', type=int, required=True)
        parser.add_argument('--yes', action='store_true')

    def handle(self, *args, **options):
        if not options['yes']:
            raise CommandError('Review the full collection and pass --yes to confirm publishing these customer-facing policies.')
        try:
            actor = User.objects.get(username=options['actor'])
            docs = load(options['source'],options['scope'])
            view, revision, changed = publish(actor, {'schemaVersion':1,'scope':options['scope'],'documents':docs},options['scope'],options['expected_revision'])
        except (OSError, ValueError, TypeError, User.DoesNotExist, DomainError) as error:
            raise CommandError(str(error)) from None
        self.stdout.write(f'Policy collection {view["id"]}, revision {revision}: {"activated" if changed else "already active"}. No user acceptance was created.')

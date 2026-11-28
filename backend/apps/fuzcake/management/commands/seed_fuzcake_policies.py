# SPDX-License-Identifier: AGPL-3.0-only
"""Initialize fictional experience policies once; preserve the operator's collection."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from apps.core.errors import DomainError
from apps.fuzcake.models import Persona
from apps.legal.content import load
from apps.legal.models import Registry
from apps.legal.services import publish, current


class Command(BaseCommand):
    help = 'Prepare the eight Fuzcake experience policies without accepting them for any account.'

    def add_arguments(self, parser):
        parser.add_argument('--yes', action='store_true')

    def handle(self, *args, **options):
        if not options['yes'] or not settings.FUZCAKE_ENABLED:
            raise CommandError('Enable the Fuzcake profile and pass --yes to initialize its fictional experience policies.')
        # Existing publications, including customized ones, are never reset by setup.
        registry = Registry.objects.filter(scope='FUZCAKE').first()
        if registry and registry.current_id:
            try:current()
            except DomainError as error:raise CommandError(str(error)) from None
            self.stdout.write('Fuzcake policies already exist; the active collection and all acceptance records were preserved.')
            return
        operator = Persona.objects.select_related('user').filter(index=200,user__is_active=True,user__role='ADMIN').first()
        if not operator:
            raise CommandError('Prepare the active Fuzcake administrator before its policies.')
        root = settings.BASE_DIR/'fuzcake-data'
        if not root.is_dir():root = settings.BASE_DIR.parent/'fuzcake-data'
        try:
            docs = load(root/'catalog/policies.json','FUZCAKE')
            publish(operator.user,{'schemaVersion':1,'scope':'FUZCAKE','documents':docs},'FUZCAKE',registry.revision if registry else 0,origin='FUZCAKE_SETUP')
        except (OSError, ValueError, TypeError, DomainError) as error:
            raise CommandError(str(error)) from None
        self.stdout.write('Eight Fuzcake policies prepared. No existing account was marked as accepting them.')

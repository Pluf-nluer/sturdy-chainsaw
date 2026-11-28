# SPDX-License-Identifier: AGPL-3.0-only
"""Explicit bounded redaction of expired terminal warehouse private data."""
from django.core.management.base import BaseCommand
from apps.warehouse.services import prune


class Command(BaseCommand):
    help='Redact private data on expired terminal storage holdings; never delete active custody.'
    def handle(self,*args,**options):self.stdout.write(f'Storage holdings redacted: {prune()}.')

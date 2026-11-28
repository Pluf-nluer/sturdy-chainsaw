# SPDX-License-Identifier: AGPL-3.0-only
"""Bounded redaction of expired terminal grading listing inquiries."""
from django.core.management.base import BaseCommand
from apps.grading.listings import prune


class Command(BaseCommand):
    help='Redact expired terminal grading listing requests; preserve product linkage and duplicate-card tombstones.'
    def handle(self,*args,**options):self.stdout.write(f'Grading listing requests redacted: {prune()}.')

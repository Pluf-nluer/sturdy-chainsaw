# SPDX-License-Identifier: AGPL-3.0-only
from django.core.management.base import BaseCommand
from apps.notifications import tasks


class Command(BaseCommand):
    help='Run one bounded notification maintenance pass. Upstream observation only reads orders/catalog.'

    def add_arguments(self,parser):
        parser.add_argument('--observe',action='store_true',help='Also perform bounded read-only native order/product polling.')

    def handle(self,*args,**options):
        tasks.advance_notification_auctions()
        if options['observe']:
            tasks.observe_notification_orders();tasks.observe_notification_products()
        count=tasks.deliver_notifications()
        self.stdout.write(f'Notification delivery processed: {count}.')

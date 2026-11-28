# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='BuyingRequest',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField(default=uuid.uuid4)),
                ('title', models.CharField(max_length=180)),
                ('body', models.TextField()),
                ('status', models.CharField(choices=[('OPEN', 'Open'), ('CLOSED', 'Closed')], default='OPEN', max_length=10)),
                ('revision', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('owner', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='SellerProposal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('body', models.TextField()),
                ('status', models.CharField(choices=[('ACTIVE', 'Active'), ('WITHDRAWN', 'Withdrawn')], default='ACTIVE', max_length=12)),
                ('revision', models.PositiveIntegerField(default=0)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('request', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='proposals', to='buying_requests.buyingrequest')),
                ('store', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='stores.store')),
            ],
        ),
        migrations.AddIndex(
            model_name='buyingrequest',
            index=models.Index(fields=['status', '-id'], name='buy_request_public_page'),
        ),
        migrations.AddConstraint(
            model_name='buyingrequest',
            constraint=models.UniqueConstraint(fields=('owner', 'client_reference'), name='buy_request_owner_reference'),
        ),
        migrations.AddConstraint(
            model_name='buyingrequest',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['OPEN', 'CLOSED'])), name='buy_request_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='sellerproposal',
            constraint=models.UniqueConstraint(fields=('request', 'store'), name='buy_proposal_store_request'),
        ),
        migrations.AddConstraint(
            model_name='sellerproposal',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['ACTIVE', 'WITHDRAWN'])), name='buy_proposal_valid_status'),
        ),
    ]

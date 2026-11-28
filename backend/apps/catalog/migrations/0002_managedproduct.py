# SPDX-License-Identifier: AGPL-3.0-only
"""Install storefront ownership and managed product state with Django migrations."""

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0001_initial'),
        ('stores', '0002_store'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ManagedProduct',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('saleor_id', models.CharField(blank=True, max_length=255, null=True, unique=True)),
                ('variant_id', models.CharField(blank=True, max_length=255)),
                ('name', models.CharField(max_length=250)),
                ('slug', models.SlugField(max_length=255, unique=True)),
                ('description', models.TextField(blank=True)),
                ('product_type_id', models.CharField(max_length=255)),
                ('category_id', models.CharField(blank=True, max_length=255)),
                ('sku', models.CharField(max_length=255, unique=True)),
                ('price', models.DecimalField(decimal_places=3, max_digits=16)),
                ('kind', models.CharField(default='SINGLE', max_length=20)),
                ('condition', models.CharField(default='NEAR_MINT', max_length=20)),
                ('language', models.CharField(default='ENGLISH', max_length=20)),
                ('tags', models.JSONField(blank=True, default=list)),
                ('desired_published', models.BooleanField(default=False)),
                ('sync_status', models.CharField(default='PENDING', max_length=20)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='created_managed_products', to=settings.AUTH_USER_MODEL)),
                ('store', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='managed_products', to='stores.store')),
                ('updated_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='updated_managed_products', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'permissions': [('manage_all_products', 'Manage all platform products')],
            },
        ),
    ]

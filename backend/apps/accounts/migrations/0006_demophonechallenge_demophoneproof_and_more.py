# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0005_alter_user_options_user_session_version_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='DemoPhoneChallenge',
            fields=[
                ('reference', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('client_reference', models.UUIDField()),
                ('phone_snapshot', models.CharField(max_length=16)),
                ('security_stamp', models.CharField(max_length=64)),
                ('key_tag', models.CharField(max_length=64)),
                ('code_digest', models.CharField(max_length=64)),
                ('digits', models.PositiveSmallIntegerField()),
                ('max_attempts', models.PositiveSmallIntegerField()),
                ('attempts', models.PositiveSmallIntegerField(default=0)),
                ('status', models.CharField(default='PENDING', max_length=16)),
                ('expires_at', models.DateTimeField()),
                ('verified_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('user', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='demo_phone_challenges', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name='DemoPhoneProof',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('phone_snapshot', models.CharField(max_length=16)),
                ('verified_at', models.DateTimeField()),
                ('expires_at', models.DateTimeField()),
                ('challenge', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='proof', to='accounts.demophonechallenge')),
                ('user', models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='demo_phone_proof', to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.AddIndex(
            model_name='demophonechallenge',
            index=models.Index(fields=['created_at'], name='demo_phone_retention'),
        ),
        migrations.AddConstraint(
            model_name='demophonechallenge',
            constraint=models.UniqueConstraint(fields=('user', 'client_reference'), name='demo_phone_owner_reference'),
        ),
        migrations.AddConstraint(
            model_name='demophonechallenge',
            constraint=models.UniqueConstraint(condition=models.Q(('status', 'PENDING')), fields=('user',), name='demo_phone_one_pending'),
        ),
        migrations.AddConstraint(
            model_name='demophonechallenge',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PENDING', 'VERIFIED', 'LOCKED', 'SUPERSEDED', 'EXPIRED', 'INVALIDATED'])), name='demo_phone_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='demophonechallenge',
            constraint=models.CheckConstraint(condition=models.Q(('attempts__lte', models.F('max_attempts'))), name='demo_phone_attempt_bound'),
        ),
    ]

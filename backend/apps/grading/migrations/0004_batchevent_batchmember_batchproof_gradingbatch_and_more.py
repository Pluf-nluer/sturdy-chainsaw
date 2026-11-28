# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('grading', '0003_intakeimage_intakereceipt_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='BatchEvent',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('status', models.CharField(max_length=16)),
                ('observed_at', models.DateTimeField()),
                ('public_message', models.TextField(blank=True)),
                ('internal_note', models.TextField(blank=True)),
                ('revision', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name='BatchMember',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('cards', models.JSONField()),
                ('active', models.BooleanField(default=True)),
            ],
        ),
        migrations.CreateModel(
            name='BatchProof',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('client_reference', models.UUIDField()),
                ('digest', models.CharField(max_length=64)),
                ('owner_visible', models.BooleanField(default=False)),
                ('size', models.PositiveIntegerField()),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
        ),
        migrations.CreateModel(
            name='GradingBatch',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.SlugField(max_length=64, unique=True)),
                ('package_snapshot', models.JSONField()),
                ('card_count', models.PositiveIntegerField()),
                ('status', models.CharField(default='DRAFT', max_length=16)),
                ('revision', models.PositiveIntegerField(default=1)),
                ('carrier', models.CharField(blank=True, max_length=100)),
                ('tracking_number', models.CharField(blank=True, max_length=100)),
                ('destination', models.TextField(blank=True)),
                ('handover_note', models.TextField(blank=True)),
                ('dispatched_at', models.DateTimeField(blank=True, null=True)),
                ('last_observed_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
            ],
            options={
                'permissions': [('manage_grading_batches', 'Create outbound grading manifests, hand over shipments and report progress')],
            },
        ),
        migrations.RemoveConstraint(
            model_name='submission',
            name='grading_submission_valid_status',
        ),
        migrations.AddConstraint(
            model_name='submission',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['SUBMITTED', 'IN_REVIEW', 'READY_TO_SEND', 'REJECTED', 'CANCELLED', 'RECEIPT_REVIEW', 'RECEIPT_DISPUTED', 'RECEIPT_CONFIRMED', 'BATCHED', 'SENT_TO_GRADER', 'AT_GRADER'])), name='grading_submission_valid_status'),
        ),
        migrations.AddField(
            model_name='batchevent',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='batchmember',
            name='receipt',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='grading.intakereceipt'),
        ),
        migrations.AddField(
            model_name='batchmember',
            name='submission',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='batch_members', to='grading.submission'),
        ),
        migrations.CreateModel(
            name='BatchProofContent',
            fields=[
                ('proof', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, primary_key=True, related_name='blob', serialize=False, to='grading.batchproof')),
                ('content', models.BinaryField()),
            ],
        ),
        migrations.AddField(
            model_name='batchproof',
            name='uploaded_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='gradingbatch',
            name='created_by',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='gradingbatch',
            name='proof',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='dispatched_batches', to='grading.batchproof'),
        ),
        migrations.AddField(
            model_name='batchproof',
            name='batch',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='proofs', to='grading.gradingbatch'),
        ),
        migrations.AddField(
            model_name='batchmember',
            name='batch',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='members', to='grading.gradingbatch'),
        ),
        migrations.AddField(
            model_name='batchevent',
            name='batch',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='grading.gradingbatch'),
        ),
        migrations.AddField(
            model_name='submissionevent',
            name='batch',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='grading.gradingbatch'),
        ),
        migrations.AddConstraint(
            model_name='gradingbatch',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['DRAFT', 'DISPATCHED', 'IN_TRANSIT', 'DELAYED', 'DELIVERED', 'CANCELLED'])), name='grading_batch_valid_status'),
        ),
        migrations.AddConstraint(
            model_name='gradingbatch',
            constraint=models.CheckConstraint(condition=models.Q(('card_count__gte', 1)), name='grading_batch_card_count'),
        ),
        migrations.AddConstraint(
            model_name='batchproof',
            constraint=models.UniqueConstraint(fields=('batch', 'client_reference'), name='grading_batch_proof_reference'),
        ),
        migrations.AddConstraint(
            model_name='batchmember',
            constraint=models.UniqueConstraint(condition=models.Q(('active', True)), fields=('submission',), name='grading_one_active_allocation'),
        ),
        migrations.AddConstraint(
            model_name='batchmember',
            constraint=models.UniqueConstraint(fields=('batch', 'submission'), name='grading_batch_submission_unique'),
        ),
        migrations.AddConstraint(
            model_name='batchevent',
            constraint=models.UniqueConstraint(fields=('batch', 'client_reference'), name='grading_batch_event_reference'),
        ),
        migrations.AddConstraint(
            model_name='batchevent',
            constraint=models.UniqueConstraint(fields=('batch', 'revision'), name='grading_batch_event_revision'),
        ),
    ]

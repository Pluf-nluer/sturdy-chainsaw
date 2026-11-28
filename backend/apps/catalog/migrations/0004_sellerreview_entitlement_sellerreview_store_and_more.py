# SPDX-License-Identifier: AGPL-3.0-only

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('catalog', '0003_sellerreviewevent_sellerreviewreply_sellerreview'),
        ('commerce', '0005_orderplacement_seller_snapshot_and_more'),
        ('stores', '0003_storelogo_store_logo_alt_store_logo_digest_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='sellerreview',
            name='entitlement',
            field=models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='seller_review', to='commerce.ordersellerentitlement'),
        ),
        migrations.AddField(
            model_name='sellerreview',
            name='store',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='seller_reviews', to='stores.store'),
        ),
        migrations.AddField(
            model_name='sellerreviewevent',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='sellerreviewevent',
            name='review',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='events', to='catalog.sellerreview'),
        ),
        migrations.AddField(
            model_name='sellerreviewreply',
            name='actor',
            field=models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name='sellerreviewreply',
            name='review',
            field=models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name='seller_reply', to='catalog.sellerreview'),
        ),
        migrations.AddConstraint(
            model_name='sellerreview',
            constraint=models.UniqueConstraint(fields=('author', 'client_reference'), name='seller_review_author_reference'),
        ),
        migrations.AddConstraint(
            model_name='sellerreview',
            constraint=models.CheckConstraint(condition=models.Q(('stars__gte', 1), ('stars__lte', 5)), name='seller_review_stars'),
        ),
        migrations.AddConstraint(
            model_name='sellerreview',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PENDING', 'PUBLISHED', 'HIDDEN', 'WITHDRAWN'])), name='seller_review_status'),
        ),
        migrations.AddConstraint(
            model_name='sellerreviewevent',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='seller_review_event_reference'),
        ),
        migrations.AddConstraint(
            model_name='sellerreviewevent',
            constraint=models.UniqueConstraint(fields=('review', 'revision'), name='seller_review_event_revision'),
        ),
        migrations.AddConstraint(
            model_name='sellerreviewreply',
            constraint=models.UniqueConstraint(fields=('actor', 'client_reference'), name='seller_reply_actor_reference'),
        ),
        migrations.AddConstraint(
            model_name='sellerreviewreply',
            constraint=models.CheckConstraint(condition=models.Q(('status__in', ['PENDING', 'PUBLISHED', 'HIDDEN', 'WITHDRAWN'])), name='seller_reply_status'),
        ),
    ]

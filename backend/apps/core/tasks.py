# SPDX-License-Identifier: AGPL-3.0-only
from celery import shared_task
@shared_task
def ping():
    return "pong"


@shared_task
def prune_activity_history():
    """Maintenance only; never create events or infer activity from another task."""
    from apps.activity.collector import prune
    return prune()


@shared_task
def prune_violation_reports():
    """Remove expired private cases and decisions; no activity collection."""
    from apps.moderation.services import prune
    return prune()


@shared_task
def prune_account_status_history():
    """Delete expired minimal account-status history; never collect activity data."""
    from datetime import timedelta
    from django.conf import settings
    from django.utils import timezone
    from apps.accounts.models import AccountStatusEvent
    cutoff = timezone.now() - timedelta(days=settings.POLICY['account_admin']['audit_retention_days'])
    deleted, _ = AccountStatusEvent.objects.filter(created_at__lt=cutoff).delete()
    return deleted


@shared_task
def prune_comment_moderation_history():
    """Delete expired decisions without deleting comments or collecting activity."""
    from datetime import timedelta
    from django.conf import settings
    from django.utils import timezone
    from apps.conversations.models import CommentModerationEvent
    cutoff = timezone.now() - timedelta(days=settings.POLICY['comments']['audit_retention_days'])
    deleted, _ = CommentModerationEvent.objects.filter(created_at__lt=cutoff).delete()
    return deleted


@shared_task
def prune_grading_cases():
    """Delete expired closed inquiries only; never change physical grading state or collect activity."""
    from apps.grading.cases import prune
    return prune()


@shared_task
def settle_fuzcake_wallet_orders():
    """Release only eligible order-bound test credits; never create buyer consent."""
    from apps.commerce.wallet_payments import settle_due
    return settle_due()


@shared_task
def prune_direct_media():
    """Delete expired private message files without removing message text or activity."""
    from apps.conversations.direct_files import prune
    return prune()


@shared_task
def advance_credit_auction_deadlines():
    """Advance credit auction deadlines and record obligations requiring review."""
    from apps.auctions.credit_deadlines import advance_due
    return advance_due()


@shared_task
def maintain_product_media():
    from apps.stores.closure import process
    from apps.catalog.product_assets import prune
    return dict(closures=process(), files=prune())


@shared_task
def prune_gradesubmit_events():
    """Redact one bounded GradeSubmit detail batch without changing any source workflow."""
    from apps.grading.journey import prune_events
    return prune_events()

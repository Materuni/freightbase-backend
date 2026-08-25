from datetime import timedelta

from celery import shared_task
from django.utils import timezone
from django_tenants.utils import schema_context

WARN_WITHIN_DAYS = 3
RECENT_WARNING_HOURS = 20


def _tenant_billing_recipients(tenant):
    from apps.accounts.models import Membership

    return Membership.objects.filter(
        tenant=tenant,
        role__in=["owner", "admin"],
        status="active",
    ).select_related("user")


@shared_task
def expire_ended_trials() -> int:
    """Flip trialing subscriptions whose window has closed to 'limited'."""
    from apps.billing.models import Subscription
    from apps.billing.services import expire_trial
    from apps.notifications.services import notify

    now = timezone.now()
    ended = Subscription.objects.filter(
        status="trialing",
        trial_ends_at__lt=now,
    ).select_related("tenant")

    count = 0
    for subscription in ended:
        tenant = subscription.tenant
        expire_trial(subscription)
        count += 1

        with schema_context(tenant.schema_name):
            for membership in _tenant_billing_recipients(tenant):
                notify(
                    membership.user,
                    "Your trial has ended",
                    f"Your trial for {tenant.name} has ended. Choose a plan in Billing to restore full access.",
                    level="warning",
                    link="/billing",
                    notification_type="trial_expired",
                )
    return count


@shared_task
def notify_trials_expiring_soon() -> int:
    """Warn owners/admins when a trial ends within WARN_WITHIN_DAYS."""
    from apps.billing.models import Subscription
    from apps.notifications.models import NotificationMessage
    from apps.notifications.services import notify

    now = timezone.now()
    soon = now + timedelta(days=WARN_WITHIN_DAYS)
    due = Subscription.objects.filter(
        status="trialing",
        trial_ends_at__isnull=False,
        trial_ends_at__lte=soon,
        trial_ends_at__gt=now,
    ).select_related("tenant")

    sent = 0
    for sub in due:
        tenant = sub.tenant
        days_left = (sub.trial_ends_at - now).days
        with schema_context(tenant.schema_name):
            for membership in _tenant_billing_recipients(tenant):
                recently_notified = NotificationMessage.objects.filter(
                    recipient=membership.user,
                    title__startswith="Your trial ends",
                    created_at__gte=now - timedelta(hours=RECENT_WARNING_HOURS),
                ).exists()
                if recently_notified:
                    continue
                notify(
                    membership.user,
                    f"Your trial ends in {days_left} day{'s' if days_left != 1 else ''}",
                    "Choose a plan in Billing to keep full access without interruption.",
                    level="warning",
                    link="/billing",
                    notification_type="trial_expiring",
                )
                sent += 1
    return sent

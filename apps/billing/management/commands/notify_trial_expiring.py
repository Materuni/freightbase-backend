from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import schema_context


class Command(BaseCommand):
    """Notify each trialing tenant's owners/admins once as their trial nears
    its end. Meant to run daily (cron/celery-beat) — safe to run more than
    once a day since it skips anyone already notified in the last 20 hours."""

    help = "Create a notification for tenants whose trial ends within 3 days."
    WARN_WITHIN_DAYS = 3

    def handle(self, *args, **options):
        from apps.billing.models import Subscription
        from apps.accounts.models import Membership
        from apps.notifications.services import notify

        now = timezone.now()
        soon = now + timedelta(days=self.WARN_WITHIN_DAYS)
        due = Subscription.objects.filter(
            status="trialing", trial_ends_at__isnull=False, trial_ends_at__lte=soon, trial_ends_at__gt=now,
        ).select_related("tenant")

        sent = 0
        for sub in due:
            tenant = sub.tenant
            days_left = (sub.trial_ends_at - now).days
            recipients = Membership.objects.filter(
                tenant=tenant, role__in=["owner", "admin"], status="active"
            ).select_related("user")

            with schema_context(tenant.schema_name):
                from apps.notifications.models import Notification

                for m in recipients:
                    recently_notified = Notification.objects.filter(
                        recipient=m.user, title__startswith="Your trial ends",
                        created_at__gte=now - timedelta(hours=20),
                    ).exists()
                    if recently_notified:
                        continue
                    notify(
                        m.user,
                        f"Your trial ends in {days_left} day{'s' if days_left != 1 else ''}",
                        "Choose a plan in Billing to keep full access without interruption.",
                        level="warning", link="/billing",
                    )
                    sent += 1

        self.stdout.write(self.style.SUCCESS(f"Sent {sent} trial-expiry notification(s) across {due.count()} tenant(s)."))

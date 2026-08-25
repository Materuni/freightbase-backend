from django.core.management.base import BaseCommand

from apps.billing.tasks.trial_expiry import notify_trials_expiring_soon


class Command(BaseCommand):
    help = "Create notifications for tenants whose trial ends within 3 days."

    def handle(self, *args, **options):
        sent = notify_trials_expiring_soon()
        self.stdout.write(self.style.SUCCESS(f"Sent {sent} trial-expiry warning notification(s)."))

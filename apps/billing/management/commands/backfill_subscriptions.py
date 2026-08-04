from django.core.management.base import BaseCommand
from apps.tenants.models import Tenant
from apps.billing.models import Plan, Subscription
from apps.billing.services import start_trial, record_payment


class Command(BaseCommand):
    """One-off fix-up for tenants created before the billing app existed —
    they have a legacy Tenant.plan label but no real Subscription row, which
    left their in-app Billing page with nothing to show. Gives each one a
    real, paid Subscription against the Plan matching that legacy label, so
    demo/seeded tenants read as established paying customers rather than
    fresh trials."""

    help = "Create a Subscription for any tenant that doesn't have one yet."

    def handle(self, *args, **options):
        default_plan = Plan.objects.filter(code="starter").first()
        created = 0
        for tenant in Tenant.objects.exclude(schema_name="public"):
            if Subscription.objects.filter(tenant=tenant).exists():
                continue
            plan = Plan.objects.filter(code=getattr(tenant, "plan", "")).first() or default_plan
            if plan is None:
                self.stderr.write(f"No plans seeded — run seed_plans first. Skipping {tenant.schema_name}.")
                continue
            subscription = start_trial(tenant, plan)
            record_payment(subscription, method="bank_transfer", reference="backfill")
            created += 1
            self.stdout.write(f"{tenant.schema_name}: active on {plan.code}")
        self.stdout.write(self.style.SUCCESS(f"Backfilled {created} subscription(s)."))

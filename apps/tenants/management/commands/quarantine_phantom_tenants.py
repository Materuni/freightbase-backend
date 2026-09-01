from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone
from django_tenants.utils import get_public_schema_name, get_tenant_model, schema_exists


class Command(BaseCommand):
    help = (
        "Suspend active Tenant rows whose Postgres schema does not exist, so "
        "migrate_schemas --tenant cannot crash a deploy on them.\n\n"
        "Same class of outage as kezmak-real-estate 2026-08-05: retried or "
        "interrupted registrations leave Tenant rows with schema_status still "
        "'pending' (or 'failed') and no schema. migrate_schemas iterates "
        "Tenant.objects (active only) and SET search_path unconditionally, so "
        "one phantom row raises ProgrammingError and stops every later tenant.\n\n"
        "Suspension is the quarantine, not deletion: suspended tenants drop "
        "out of the default StatusModel manager that migrate_schemas reads, "
        "and suspended → active is a legal rescue (provision the schema, then "
        "activate). schema_status is set to failed so the product UI does not "
        "treat them as still provisioning. The age guard avoids racing a "
        "legitimate in-flight signup — only rows older than --min-age-minutes "
        "(default 30) are touched."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--min-age-minutes", type=int, default=30,
            help="Only quarantine tenants created at least this many minutes ago.",
        )

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(minutes=options["min_age_minutes"])
        TenantModel = get_tenant_model()
        candidates = TenantModel.objects.exclude(
            schema_name=get_public_schema_name()
        ).filter(created_at__lt=cutoff)

        quarantined = 0
        for tenant in candidates:
            if schema_exists(tenant.schema_name):
                continue
            tenant.schema_status = "failed"
            tenant.suspend(extra_fields=["schema_status"])
            quarantined += 1
            self.stdout.write(
                self.style.WARNING(
                    f"quarantined phantom tenant '{tenant.schema_name}' "
                    f"({tenant.name}, created {tenant.created_at:%Y-%m-%d %H:%M}): "
                    f"schema does not exist"
                )
            )

        self.stdout.write(
            self.style.SUCCESS(f"quarantine_phantom_tenants: done ({quarantined} quarantined)")
        )

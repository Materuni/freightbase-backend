from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify


class Command(BaseCommand):
    help = "Provision a new tenant: create the company, its schema, and a domain."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True)
        parser.add_argument("--schema", required=True)
        parser.add_argument("--plan", default="starter")
        parser.add_argument("--domain", default="")

    def handle(self, *args, **options):
        from django_tenants.utils import schema_context
        from apps.tenants.models import Tenant, Domain

        schema = slugify(options["schema"]).replace("-", "_")
        if Tenant.objects.filter(schema_name=schema).exists():
            raise CommandError(f"Tenant with schema '{schema}' already exists.")

        tenant = Tenant(name=options["name"], schema_name=schema, plan=options["plan"], schema_status="pending")
        tenant.create_schema(check_if_exists=True, verbosity=0)
        tenant.schema_status = "ready"
        tenant.save(update_fields=["schema_status"])

        domain = options["domain"] or f"{schema.replace(chr(95), chr(45))}.localhost"
        Domain.objects.create(domain=domain, tenant=tenant, is_primary=True)

        with schema_context(schema):
            from apps.cash.models import CashSystemConfiguration
            CashSystemConfiguration.get_or_create_default()

        self.stdout.write(self.style.SUCCESS(
            f"\nTenant '{tenant.name}' provisioned.\n"
            f"Schema: {tenant.schema_name}\nDomain: {domain}\nId: {tenant.id}\n"
        ))

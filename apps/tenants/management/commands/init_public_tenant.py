from django.conf import settings
from django.core.management.base import BaseCommand
from django_tenants.utils import get_public_schema_name


class Command(BaseCommand):
    help = "Ensure the public tenant + apex domain exist (idempotent)."

    def handle(self, *args, **options):
        from apps.tenants.models import Tenant, Domain

        public_schema = get_public_schema_name()
        tenant, created = Tenant.objects.get_or_create(
            schema_name=public_schema,
            defaults={"name": "Public", "plan": "enterprise"},
        )
        apex = settings.BASE_DOMAIN
        Domain.objects.get_or_create(domain=apex, defaults={"tenant": tenant, "is_primary": True})
        self.stdout.write(self.style.SUCCESS(
            f"Public tenant {'created' if created else 'present'}; apex domain '{apex}' ensured."))

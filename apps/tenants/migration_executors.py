"""Migration executor that skips tenant schemas that were never created.

django-tenants' StandardExecutor SET search_path to every Tenant.objects row
unconditionally, then MigrationRecorder.ensure_schema() tries to CREATE
django_migrations. A pending/failed signup whose Postgres schema does not
exist raises ProgrammingError: "no schema has been selected to create in"
and aborts the rest of the migrate — one phantom row kills a production
deploy. Same failure as kezmak-real-estate (2026-08-05 Roberson ghosts).
"""

from django_tenants.migration_executors.standard import StandardExecutor
from django_tenants.utils import schema_exists


class SkipMissingSchemaExecutor(StandardExecutor):
    def run_migrations(self, tenants=None):
        super().run_migrations(tenants=self._keep_existing(tenants or []))

    def run_multi_type_migrations(self, tenants):
        super().run_multi_type_migrations(self._keep_existing(tenants or []))

    def _keep_existing(self, tenants):
        kept = []
        for item in tenants:
            name = item[0] if isinstance(item, (tuple, list)) else item
            if name == self.PUBLIC_SCHEMA_NAME or schema_exists(name):
                kept.append(item)
                continue
            print(
                f"Skipping tenant schema '{name}': Postgres schema does not exist "
                f"(pending or failed provisioning). "
                f"Stale rows: python manage.py quarantine_phantom_tenants"
            )
        return kept


def get_executor(codename=None):
    return SkipMissingSchemaExecutor

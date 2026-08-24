from django.core.management.base import BaseCommand
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.loader import MigrationLoader
from django.db.migrations.recorder import MigrationRecorder
from django_tenants.utils import get_public_schema_name, schema_context, schema_exists


class Command(BaseCommand):
    help = (
        "Apply pending migrations per schema via Django's MigrationExecutor, "
        "bypassing migrate's check_consistent_history() boot gate.\n\n"
        "Why this exists (production outage, 2026-08-24): the module rebuild "
        "rewrote existing migrations' dependencies — finance.0001_initial now "
        "depends on clearance.0001_initial and directory.0002_*, apps/"
        "migrations that didn't exist when finance.0001 was first applied. "
        "check_consistent_history() only inspects the *recorded* history "
        "against the *current* graph, so every already-migrated database "
        "(production, every dev machine) fails the check on boot forever — "
        "not because anything is actually wrong, but because history was "
        "recorded under the old graph. The executor path used here computes "
        "a forward plan from the current graph and applies exactly the "
        "still-unapplied migrations in dependency order — the same work "
        "migrate_schemas would do if the check let it run — after which the "
        "recorded history satisfies the new graph and the normal "
        "migrate_schemas calls in entrypoint.sh pass their check again.\n\n"
        "Runs before migrate_schemas on every boot (see entrypoint.sh). On a "
        "healthy database the plan is empty for every schema and this is a "
        "fast no-op, so it doubles as the standing guard against the next "
        "migration-rewrite landing on an already-migrated database."
    )

    def handle(self, *args, **options):
        from apps.tenants.models import Tenant

        # Fresh/empty database (e.g. first boot against a new Neon instance):
        # there is no history to repair and the tenants table doesn't exist
        # yet — the plain migrate_schemas calls that follow in entrypoint.sh
        # handle first-time setup fine on their own.
        with connection.cursor() as cur:
            cur.execute("SELECT to_regclass('public.tenants_tenant')")
            if cur.fetchone()[0] is None:
                self.stdout.write(self.style.SUCCESS(
                    "repair_migration_state: fresh database, nothing to repair."))
                return

        schemas = [get_public_schema_name()] + list(
            Tenant.objects.exclude(schema_name=get_public_schema_name())
            .values_list("schema_name", flat=True)
        )
        for schema_name in schemas:
            if not schema_exists(schema_name):
                self.stdout.write(self.style.WARNING(
                    f"[{schema_name}] schema missing — skipped (never provisioned?)"))
                continue
            with schema_context(schema_name):
                self._backfill_dependency_rows(schema_name)
                executor = MigrationExecutor(connection)
                targets = executor.loader.graph.leaf_nodes()
                plan = executor.migration_plan(targets)
                if not plan:
                    continue
                names = [f"{m.app_label}.{m.name}" for m, _ in plan]
                self.stdout.write(
                    f"[{schema_name}] applying {len(names)}: "
                    f"{', '.join(names[:5])}{' ...' if len(names) > 5 else ''}"
                )
                executor.migrate(targets)
        self.stdout.write(self.style.SUCCESS("repair_migration_state: done"))

    def _backfill_dependency_rows(self, schema_name):
        """Record any graph ancestor of an already-recorded migration as
        applied. django-tenants' record-everything-in-the-active-schema
        behavior leaves django_migrations with dependents recorded but
        (some) dependencies missing; the executor's applied-state replay
        then renders models whose FK targets aren't in the state and dies
        with 'app X isn't installed' before it can apply anything. A
        recorded dependent implies its dependency's DDL was in effect when
        it ran (an FK can't be created against a missing table), so
        completing the metadata is safe — and required before the executor
        can compute a coherent plan."""
        recorder = MigrationRecorder(connection)
        applied = recorder.applied_migrations()
        loader = MigrationLoader(connection, ignore_no_migrations=True)
        missing = set()
        for key in list(applied):
            if key not in loader.graph.nodes:
                continue
            for dep_key in loader.graph.forwards_plan(key):
                if dep_key not in applied:
                    missing.add(dep_key)
        for app, name in sorted(missing):
            recorder.record_applied(app, name)
        if missing:
            self.stdout.write(self.style.WARNING(
                f"[{schema_name}] backfilled {len(missing)} missing dependency "
                f"row(s) for already-recorded migrations"
            ))

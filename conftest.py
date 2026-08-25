"""Clone a single migrated tenant schema instead of re-running migrations per test.

django-tenants' Tenant.objects.create() otherwise calls migrate_schemas for every
new schema. This suite creates a tenant in almost every test, which is why CI
used to take ~2 hours. One template schema is migrated once per session; later
tenants copy tables with CREATE TABLE … LIKE (django-tenants' clone_schema()
breaks on truncated index names in this project).
"""

import pytest
from django.db import connection
from django_tenants.models import TenantMixin
from django_tenants.postgresql_backend.base import _check_schema_name

TEMPLATE_SCHEMA = "test_template"


def _q(name: str) -> str:
    return connection.ops.quote_name(name)


def _drop_schema(name: str) -> None:
    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {_q(name)} CASCADE")


def _clone_schema(source: str, dest: str) -> None:
    """Copy tables + rows + sequence state from source schema to dest."""
    q_src, q_dst = _q(source), _q(dest)
    with connection.cursor() as cursor:
        cursor.execute(f"DROP SCHEMA IF EXISTS {q_dst} CASCADE")
        cursor.execute(f"CREATE SCHEMA {q_dst}")
        cursor.execute(
            "SELECT tablename FROM pg_catalog.pg_tables WHERE schemaname = %s ORDER BY tablename",
            [source],
        )
        tables = [row[0] for row in cursor.fetchall()]
        for table in tables:
            q_tbl = _q(table)
            cursor.execute(
                f"CREATE TABLE {q_dst}.{q_tbl} (LIKE {q_src}.{q_tbl} INCLUDING ALL)"
            )
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1 FROM pg_attribute a
                    JOIN pg_class c ON c.oid = a.attrelid
                    JOIN pg_namespace n ON n.oid = c.relnamespace
                    WHERE n.nspname = %s AND c.relname = %s AND a.attidentity <> ''
                )
                """,
                [dest, table],
            )
            has_identity = cursor.fetchone()[0]
            if has_identity:
                cursor.execute(
                    f"INSERT INTO {q_dst}.{q_tbl} OVERRIDING SYSTEM VALUE SELECT * FROM {q_src}.{q_tbl}"
                )
            else:
                cursor.execute(
                    f"INSERT INTO {q_dst}.{q_tbl} SELECT * FROM {q_src}.{q_tbl}"
                )

        cursor.execute(
            """
            SELECT c.relname, a.attname
            FROM pg_class c
            JOIN pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
            WHERE n.nspname = %s AND c.relkind = 'r'
            """,
            [dest],
        )
        for table, column in cursor.fetchall():
            cursor.execute(
                "SELECT pg_get_serial_sequence(%s, %s)",
                [f"{dest}.{table}", column],
            )
            seq = cursor.fetchone()[0]
            if not seq:
                continue
            cursor.execute(
                f"SELECT COALESCE(MAX({_q(column)}), 0) FROM {_q(dest)}.{_q(table)}"
            )
            max_id = cursor.fetchone()[0]
            if max_id:
                cursor.execute("SELECT setval(%s, %s, true)", [seq, max_id])


def _template_is_seeded() -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT EXISTS (
                SELECT 1 FROM pg_catalog.pg_tables
                WHERE schemaname = %s AND tablename = 'departments_department'
            )
            """,
            [TEMPLATE_SCHEMA],
        )
        if not cursor.fetchone()[0]:
            return False
        cursor.execute(f"SELECT COUNT(*) FROM {_q(TEMPLATE_SCHEMA)}.departments_department")
        return cursor.fetchone()[0] > 0


def _seed_template(original_create_schema):
    """Migrate the template schema once. Tenant.auto_create_schema is False
    (async signup), so .save() no longer runs migrations — call it explicitly."""
    from apps.tenants.models import Tenant

    if _template_is_seeded():
        return
    _drop_schema(TEMPLATE_SCHEMA)
    Tenant.objects.filter(schema_name=TEMPLATE_SCHEMA).delete()
    template = Tenant(schema_name=TEMPLATE_SCHEMA, name="Test template", schema_status="ready")
    template.save(verbosity=0)
    original_create_schema(template, check_if_exists=True, verbosity=0)
    connection.set_schema_to_public()


@pytest.fixture(scope="session", autouse=True)
def _tenant_schema_template(django_db_setup, django_db_blocker):
    original_create_schema = TenantMixin.create_schema

    def create_schema(self, check_if_exists=False, sync_schema=True, verbosity=1):
        _check_schema_name(self.schema_name)
        if not sync_schema:
            return original_create_schema(
                self, check_if_exists=check_if_exists, sync_schema=sync_schema, verbosity=verbosity
            )
        if not _template_is_seeded():
            TenantMixin.create_schema = original_create_schema
            _seed_template(original_create_schema)
            TenantMixin.create_schema = create_schema
        _clone_schema(TEMPLATE_SCHEMA, self.schema_name)
        connection.set_schema_to_public()
        from apps.tenants.models import Tenant
        Tenant.objects.filter(pk=self.pk).update(schema_status="ready")
        return True

    from apps.tenants.models import Tenant
    from django_tenants.utils import get_public_schema_name

    original_save = Tenant.save

    with django_db_blocker.unblock():
        _seed_template(original_create_schema)
        TenantMixin.create_schema = create_schema

        # Tests historically created tenants as already-provisioned workspaces.
        # Registration still passes schema_status="pending" explicitly, which
        # skips the clone below so onboarding tests keep their pending path.
        Tenant._meta.get_field("schema_status").default = "ready"
        public_schema = get_public_schema_name()

        def save(self, verbosity=1, *args, **kwargs):
            is_new = self._state.adding
            original_save(self, verbosity=verbosity, *args, **kwargs)
            if (
                is_new
                and self.schema_name not in (public_schema, TEMPLATE_SCHEMA)
                and self.schema_status != "pending"
            ):
                self.create_schema(check_if_exists=True, verbosity=0)

        Tenant.save = save

    yield

    TenantMixin.create_schema = original_create_schema
    Tenant.save = original_save
    Tenant._meta.get_field("schema_status").default = "pending"

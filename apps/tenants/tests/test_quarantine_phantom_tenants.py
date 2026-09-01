from datetime import timedelta

import pytest
from django.core.management import call_command
from django.utils import timezone
from django_tenants.utils import schema_exists

from apps.tenants.migration_executors import SkipMissingSchemaExecutor
from apps.tenants.models import Tenant


def _age(tenant, minutes):
    Tenant.objects.filter(pk=tenant.pk).update(
        created_at=timezone.now() - timedelta(minutes=minutes)
    )


@pytest.mark.django_db
def test_quarantine_suspends_old_tenant_with_missing_schema():
    tenant = Tenant.objects.create(
        name="Phantom Co", schema_name="phantom_ws_test", schema_status="pending",
    )
    _age(tenant, minutes=60)
    assert not schema_exists(tenant.schema_name)
    try:
        call_command("quarantine_phantom_tenants")
        tenant.refresh_from_db()
        assert tenant.status == "suspended"
        assert tenant.schema_status == "failed"
        assert not Tenant.objects.filter(pk=tenant.pk).exists()
    finally:
        Tenant.all_objects.filter(pk=tenant.pk).delete()


@pytest.mark.django_db
def test_quarantine_leaves_fresh_unprovisioned_tenant_alone():
    tenant = Tenant.objects.create(
        name="In-Flight Co", schema_name="inflight_ws_test", schema_status="pending",
    )
    try:
        call_command("quarantine_phantom_tenants")
        tenant.refresh_from_db()
        assert tenant.status == "active"
        assert tenant.schema_status == "pending"
    finally:
        Tenant.all_objects.filter(pk=tenant.pk).delete()


@pytest.mark.django_db
def test_quarantine_leaves_provisioned_tenant_alone():
    tenant = Tenant.objects.create(
        name="Ready Co", schema_name="ready_ws_test", schema_status="ready",
    )
    _age(tenant, minutes=60)
    try:
        assert schema_exists(tenant.schema_name)
        call_command("quarantine_phantom_tenants")
        tenant.refresh_from_db()
        assert tenant.status == "active"
        assert tenant.schema_status == "ready"
    finally:
        Tenant.all_objects.filter(pk=tenant.pk).delete()


def test_executor_skips_missing_schema_names(monkeypatch):
    executor = SkipMissingSchemaExecutor(args=[], options={})
    monkeypatch.setattr(
        "apps.tenants.migration_executors.schema_exists",
        lambda name: name in {"public", "alive"},
    )
    kept = executor._keep_existing(["public", "alive", "ghost_pending"])
    assert kept == ["public", "alive"]

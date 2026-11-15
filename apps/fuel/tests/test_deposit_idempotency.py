"""Fuel provider deposits are recorded once per attempt, with or without a source branch."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context

from apps.accounts.models import Membership, User
from apps.fuel.models import FuelProvider, SettlementLedgerEntry
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def test_deposit_without_branch_is_recorded_once_per_key():
    tenant = Tenant.objects.create(schema_name="t_fuel_dep_idem", name="t_fuel_dep_idem")
    with schema_context(tenant.schema_name):
        user = User.objects.create_user(username="fd_user", email="fd@example.com", password="x")
        Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")
        provider = FuelProvider.objects.create(name="Puma Dar")
        provider.deposit_cash(amount=Decimal("500"), processed_by=user, idempotency_key="dep-1")
        FuelProvider.objects.get(pk=provider.pk).deposit_cash(amount=Decimal("500"), processed_by=user, idempotency_key="dep-1")
        provider.refresh_from_db()
        assert provider.cached_cash_balance == Decimal("500")
        assert SettlementLedgerEntry.objects.filter(provider=provider).count() == 1
        provider.deposit_cash(amount=Decimal("200"), processed_by=user, idempotency_key="dep-2")
        provider.refresh_from_db()
        assert provider.cached_cash_balance == Decimal("700")

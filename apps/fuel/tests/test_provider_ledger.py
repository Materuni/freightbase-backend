"""Module 6 / Phase B -- provider financial accounts: cash + credit only
(tire-barter deferred to Module 13, see rules.md). Matches Thosmamis's
live `SettlementLedgerService`/`FuelOrderService.issue_fuel()` for the
cash/credit paths (read in full against thosmamis_backend, the correct
reference repo)."""
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.fuel.models import FuelOrder, FuelProvider, SettlementLedgerEntry
from apps.fuel.views.fuel_orders import FuelOrderViewSet
from apps.fuel.views.providers import FuelProviderViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_provider(**kwargs):
    defaults = dict(name=f"Provider {FuelProvider.objects.count() + 1}")
    defaults.update(kwargs)
    return FuelProvider.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- deposit-cash --------------------------------------------------------

def test_hod_can_deposit_cash_no_branch():
    tenant = make_tenant("t_pl_deposit_no_branch")
    hod = make_user("pl_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider()
        resp = call(FuelProviderViewSet, {"post": "deposit_cash"}, hod, tenant, pk=provider.id, data={"amount": "500000"})
        assert resp.status_code == 200, resp.data
        assert Decimal(resp.data["cached_cash_balance"]) == Decimal("500000.00")
        assert SettlementLedgerEntry.objects.filter(provider=provider, entry_type="deposit").count() == 1


def test_deposit_cash_with_branch_debits_it():
    tenant = make_tenant("t_pl_deposit_branch")
    hod = make_user("pl_hod2", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PLHQ1", balance_tzs=Decimal("10000000"))
        provider = make_provider()
        resp = call(FuelProviderViewSet, {"post": "deposit_cash"}, hod, tenant, pk=provider.id, data={
            "amount": "500000", "source_branch": str(branch.id),
        })
        assert resp.status_code == 200, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9500000")
        provider.refresh_from_db()
        assert provider.cached_cash_balance == Decimal("500000.00")


def test_deposit_cash_insufficient_branch_balance_rejected():
    tenant = make_tenant("t_pl_deposit_insufficient")
    hod = make_user("pl_hod3", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PLHQ2", balance_tzs=Decimal("100"))
        provider = make_provider()
        resp = call(FuelProviderViewSet, {"post": "deposit_cash"}, hod, tenant, pk=provider.id, data={
            "amount": "500000", "source_branch": str(branch.id),
        })
        assert resp.status_code == 400
        provider.refresh_from_db()
        assert provider.cached_cash_balance == Decimal("0.00")


def test_regular_staff_cannot_deposit_cash():
    tenant = make_tenant("t_pl_deposit_denied")
    staff = make_user("pl_staff1", tenant)
    with schema_context(tenant.schema_name):
        provider = make_provider()
        resp = call(FuelProviderViewSet, {"post": "deposit_cash"}, staff, tenant, pk=provider.id, data={"amount": "500000"})
        assert resp.status_code == 403


# -- repay-credit ----------------------------------------------------------

def test_repay_credit_reduces_amount_owed():
    tenant = make_tenant("t_pl_repay")
    finance_user = make_user("pl_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        provider = make_provider(cached_amount_owed=Decimal("200000"))
        resp = call(FuelProviderViewSet, {"post": "repay_credit"}, finance_user, tenant, pk=provider.id, data={"amount": "150000"})
        assert resp.status_code == 200, resp.data
        assert Decimal(resp.data["cached_amount_owed"]) == Decimal("50000.00")


def test_repay_credit_cannot_exceed_amount_owed():
    tenant = make_tenant("t_pl_repay_exceed")
    finance_user = make_user("pl_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        provider = make_provider(cached_amount_owed=Decimal("100"))
        resp = call(FuelProviderViewSet, {"post": "repay_credit"}, finance_user, tenant, pk=provider.id, data={"amount": "500"})
        assert resp.status_code == 400


def test_repay_credit_with_branch_debits_it():
    tenant = make_tenant("t_pl_repay_branch")
    finance_user = make_user("pl_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PLHQ3", balance_tzs=Decimal("10000000"))
        provider = make_provider(cached_amount_owed=Decimal("200000"))
        resp = call(FuelProviderViewSet, {"post": "repay_credit"}, finance_user, tenant, pk=provider.id, data={
            "amount": "150000", "source_branch": str(branch.id),
        })
        assert resp.status_code == 200, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9850000")


# -- FuelOrder.issue() credit/cash accrual -----------------------------------

def test_issue_with_credit_accrues_amount_owed():
    tenant = make_tenant("t_pl_issue_credit")
    hod = make_user("pl_hod4", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider(allows_credit=True, credit_limit=Decimal("1000000"))
        requester = make_user("pl_req1", tenant)
        order = FuelOrder.objects.create(
            provider=provider, requested_by=requester, liters_requested=Decimal("100"),
            unit_price=Decimal("2500"), payment_type="credit",
        )
        order.approve(hod)

        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id, data={"liters_issued": "100"})
        assert resp.status_code == 200, resp.data
        provider.refresh_from_db()
        assert provider.cached_amount_owed == Decimal("250000.00")
        assert SettlementLedgerEntry.objects.filter(provider=provider, entry_type="credit_purchase", fuel_order=order).count() == 1


def test_issue_with_credit_rejects_when_provider_disallows_credit():
    tenant = make_tenant("t_pl_issue_credit_disallowed")
    hod = make_user("pl_hod5", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider(allows_credit=False)
        requester = make_user("pl_req2", tenant)
        order = FuelOrder.objects.create(
            provider=provider, requested_by=requester, liters_requested=Decimal("100"),
            unit_price=Decimal("2500"), payment_type="credit",
        )
        order.approve(hod)
        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id)
        assert resp.status_code == 400
        order.refresh_from_db()
        assert order.order_status == "approved"


def test_issue_with_credit_enforces_credit_limit():
    tenant = make_tenant("t_pl_issue_credit_limit")
    hod = make_user("pl_hod6", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider(allows_credit=True, credit_limit=Decimal("100000"), cached_amount_owed=Decimal("0"))
        requester = make_user("pl_req3", tenant)
        order = FuelOrder.objects.create(
            provider=provider, requested_by=requester, liters_requested=Decimal("100"),
            unit_price=Decimal("2500"), payment_type="credit",
        )
        order.approve(hod)
        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id)
        assert resp.status_code == 400
        provider.refresh_from_db()
        assert provider.cached_amount_owed == Decimal("0.00")


def test_issue_with_deposit_draws_down_cash_balance():
    tenant = make_tenant("t_pl_issue_cash")
    hod = make_user("pl_hod7", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider(cached_cash_balance=Decimal("1000000"))
        requester = make_user("pl_req4", tenant)
        order = FuelOrder.objects.create(
            provider=provider, requested_by=requester, liters_requested=Decimal("100"),
            unit_price=Decimal("2500"), payment_type="deposit",
        )
        order.approve(hod)

        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id, data={"liters_issued": "100"})
        assert resp.status_code == 200, resp.data
        provider.refresh_from_db()
        assert provider.cached_cash_balance == Decimal("750000.00")
        assert SettlementLedgerEntry.objects.filter(provider=provider, entry_type="withdrawal", fuel_order=order).count() == 1


def test_issue_with_deposit_insufficient_cash_rejected_and_order_stays_approved():
    tenant = make_tenant("t_pl_issue_cash_insufficient")
    hod = make_user("pl_hod8", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider(cached_cash_balance=Decimal("100"))
        requester = make_user("pl_req5", tenant)
        order = FuelOrder.objects.create(
            provider=provider, requested_by=requester, liters_requested=Decimal("100"),
            unit_price=Decimal("2500"), payment_type="deposit",
        )
        order.approve(hod)
        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id)
        assert resp.status_code == 400
        order.refresh_from_db()
        assert order.order_status == "approved"
        assert order.liters_issued is None


# -- balances report -----------------------------------------------------

def test_balances_report():
    tenant = make_tenant("t_pl_balances")
    staff = make_user("pl_staff2", tenant)
    with schema_context(tenant.schema_name):
        make_provider(name="A", cached_cash_balance=Decimal("100"), cached_amount_owed=Decimal("50"))
        make_provider(name="B", cached_cash_balance=Decimal("200"))

        resp = call(FuelProviderViewSet, {"get": "balances"}, staff, tenant)
        assert resp.status_code == 200, resp.data
        assert len(resp.data) == 2


# -- cross-tenant isolation ---------------------------------------------------

def test_settlement_ledger_isolated_across_tenants():
    tenant_a = make_tenant("t_pl_iso_a")
    tenant_b = make_tenant("t_pl_iso_b")
    hod = make_user("pl_iso_hod_a", tenant_a, archetype="hod")
    with schema_context(tenant_a.schema_name):
        provider = make_provider()
        call(FuelProviderViewSet, {"post": "deposit_cash"}, hod, tenant_a, pk=provider.id, data={"amount": "100"})
        assert SettlementLedgerEntry.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert SettlementLedgerEntry.objects.count() == 0
        assert FuelProvider.objects.count() == 0

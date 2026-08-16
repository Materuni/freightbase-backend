"""Module 6 / Phase C -- truck fuel ledger: persistent per-vehicle balance,
issuance/consumption/adjustment/reset, statistics/statement reports.
Matches Thosmamis's live `TruckFuelBalance`/`TruckFuelTransaction`/
`TruckFuelResetLog`/`TruckFuelService` (read in full against
thosmamis_backend, the correct reference repo) for the cash-fuel paths;
checkpoint-driven consumption is deliberately not ported (Phase D)."""
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.fleet.models import Vehicle
from apps.fuel.models import FuelOrder, FuelProvider, TruckFuelBalance, TruckFuelTransaction
from apps.fuel.views.fuel_orders import FuelOrderViewSet
from apps.fuel.views.truck_fuel import TruckFuelBalanceViewSet, TruckFuelTransactionViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_vehicle(**kwargs):
    defaults = dict(name="Truck", plate_number=f"T{Vehicle.objects.count() + 1:03d}ABC", vehicle_type="truck")
    defaults.update(kwargs)
    return Vehicle.objects.create(**defaults)


def make_provider(**kwargs):
    defaults = dict(name=f"Provider {FuelProvider.objects.count() + 1}")
    defaults.update(kwargs)
    return FuelProvider.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None, query=None):
    http_method = list(method_map)[0]
    path = "/"
    if query:
        path += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    req = getattr(APIRequestFactory(), http_method)(path, data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- FuelOrder.issue() wiring -------------------------------------------

def test_issue_with_vehicle_records_truck_issuance():
    tenant = make_tenant("t_tf_issue")
    hod = make_user("tf_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        provider = make_provider(cached_cash_balance=Decimal("1000000"))
        requester = make_user("tf_req1", tenant)
        order = FuelOrder.objects.create(
            provider=provider, vehicle=vehicle, requested_by=requester,
            liters_requested=Decimal("100"), unit_price=Decimal("2500"), payment_type="deposit",
        )
        order.approve(hod)
        order.issue(hod, liters_issued=Decimal("100"))

        balance = TruckFuelBalance.objects.get(vehicle=vehicle)
        assert balance.current_liters == Decimal("100.00")
        txn = TruckFuelTransaction.objects.get(vehicle=vehicle, transaction_type="issuance")
        assert txn.fuel_order == order
        assert txn.liters == Decimal("100.00")


def test_issue_without_vehicle_or_assignment_creates_no_truck_transaction():
    tenant = make_tenant("t_tf_issue_novehicle")
    hod = make_user("tf_hod2", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        provider = make_provider(cached_cash_balance=Decimal("1000000"))
        requester = make_user("tf_req2", tenant)
        order = FuelOrder.objects.create(
            provider=provider, requested_by=requester,
            liters_requested=Decimal("50"), unit_price=Decimal("2000"), payment_type="deposit",
        )
        order.approve(hod)
        order.issue(hod, liters_issued=Decimal("50"))

        assert TruckFuelTransaction.objects.count() == 0
        assert TruckFuelBalance.objects.count() == 0


# -- record-consumption ---------------------------------------------------

def test_record_consumption_draws_down_balance():
    tenant = make_tenant("t_tf_consume")
    staff = make_user("tf_staff1", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("200"))
        resp = call(
            TruckFuelBalanceViewSet, {"post": "record_consumption"}, staff, tenant, pk=balance.id,
            data={"liters": "60", "odometer_reading": "1000"},
        )
        assert resp.status_code == 201, resp.data
        balance.refresh_from_db()
        assert balance.current_liters == Decimal("140.00")


def test_record_consumption_insufficient_balance_rejected():
    tenant = make_tenant("t_tf_consume_insufficient")
    staff = make_user("tf_staff2", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("10"))
        resp = call(
            TruckFuelBalanceViewSet, {"post": "record_consumption"}, staff, tenant, pk=balance.id,
            data={"liters": "60"},
        )
        assert resp.status_code == 400
        balance.refresh_from_db()
        assert balance.current_liters == Decimal("10")


# -- adjust ----------------------------------------------------------------

def test_adjust_requires_manager_role():
    tenant = make_tenant("t_tf_adjust_denied")
    staff = make_user("tf_staff3", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle)
        resp = call(
            TruckFuelBalanceViewSet, {"post": "adjust"}, staff, tenant, pk=balance.id,
            data={"liters": "10", "notes": "correction"},
        )
        assert resp.status_code == 403


def test_adjust_negative_result_rejected():
    tenant = make_tenant("t_tf_adjust_negative")
    hod = make_user("tf_hod3", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("5"))
        resp = call(
            TruckFuelBalanceViewSet, {"post": "adjust"}, hod, tenant, pk=balance.id,
            data={"liters": "-10", "notes": "correction"},
        )
        assert resp.status_code == 400
        balance.refresh_from_db()
        assert balance.current_liters == Decimal("5")


def test_adjust_positive_applies():
    tenant = make_tenant("t_tf_adjust_positive")
    hod = make_user("tf_hod4", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("5"))
        resp = call(
            TruckFuelBalanceViewSet, {"post": "adjust"}, hod, tenant, pk=balance.id,
            data={"liters": "15", "notes": "correction"},
        )
        assert resp.status_code == 201, resp.data
        balance.refresh_from_db()
        assert balance.current_liters == Decimal("20.00")


# -- reset -------------------------------------------------------------

def test_reset_fuel_counter_sets_baseline_and_logs():
    tenant = make_tenant("t_tf_reset")
    hod = make_user("tf_hod5", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("30"))
        resp = call(
            TruckFuelBalanceViewSet, {"post": "reset"}, hod, tenant, pk=balance.id,
            data={"opening_liters": "500", "notes": "physical dip reading"},
        )
        assert resp.status_code == 200, resp.data
        balance.refresh_from_db()
        assert balance.current_liters == Decimal("500.00")
        assert balance.reset_opening_liters == Decimal("500.00")
        from apps.fuel.models import TruckFuelResetLog
        log = TruckFuelResetLog.objects.get(vehicle=vehicle)
        assert log.previous_balance == Decimal("30")


def test_reset_requires_manager_role():
    tenant = make_tenant("t_tf_reset_denied")
    staff = make_user("tf_staff4", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle)
        resp = call(
            TruckFuelBalanceViewSet, {"post": "reset"}, staff, tenant, pk=balance.id,
            data={"opening_liters": "500"},
        )
        assert resp.status_code == 403


# -- recalculate ----------------------------------------------------------

def test_recalculate_rebuilds_from_transactions():
    tenant = make_tenant("t_tf_recalc")
    staff = make_user("tf_staff5", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle)
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="issuance", liters=Decimal("100"))
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="consumption", liters=Decimal("30"))
        balance.current_liters = Decimal("999")
        balance.save(update_fields=["current_liters"])

        resp = call(TruckFuelBalanceViewSet, {"post": "recalculate"}, staff, tenant, pk=balance.id)
        assert resp.status_code == 200, resp.data
        assert Decimal(resp.data["new_balance"]) == Decimal("70.00")


# -- statistics / statement ----------------------------------------------

def test_statistics_report():
    tenant = make_tenant("t_tf_stats")
    staff = make_user("tf_staff6", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle)
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="issuance", liters=Decimal("100"))
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="consumption", liters=Decimal("40"))

        resp = call(TruckFuelBalanceViewSet, {"get": "statistics"}, staff, tenant, pk=balance.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["total_issued"] == "100.00"
        assert resp.data["total_consumed"] == "40.00"
        assert resp.data["current_balance"] == "60.00"


def test_statement_report_running_balance():
    tenant = make_tenant("t_tf_statement")
    staff = make_user("tf_staff7", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        balance = TruckFuelBalance.objects.create(vehicle=vehicle)
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="issuance", liters=Decimal("100"))
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="consumption", liters=Decimal("30"))

        resp = call(TruckFuelBalanceViewSet, {"get": "statement"}, staff, tenant, pk=balance.id)
        assert resp.status_code == 200, resp.data
        assert len(resp.data["rows"]) == 2
        assert resp.data["closing_balance"] == "70.00"
        assert resp.data["opening_balance"] == "0.00"


# -- transaction list ----------------------------------------------------

def test_transaction_list_filterable_by_type():
    tenant = make_tenant("t_tf_list")
    staff = make_user("tf_staff8", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="issuance", liters=Decimal("100"))
        TruckFuelTransaction.objects.create(vehicle=vehicle, transaction_type="consumption", liters=Decimal("30"))

        resp = call(TruckFuelTransactionViewSet, {"get": "list"}, staff, tenant)
        assert resp.status_code == 200, resp.data
        assert len(resp.data["results"]) == 2 if isinstance(resp.data, dict) and "results" in resp.data else len(resp.data) == 2


# -- cross-tenant isolation -----------------------------------------------

def test_truck_fuel_isolated_across_tenants():
    tenant_a = make_tenant("t_tf_iso_a")
    tenant_b = make_tenant("t_tf_iso_b")
    with schema_context(tenant_a.schema_name):
        vehicle = make_vehicle()
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("100"))
        assert TruckFuelBalance.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert TruckFuelBalance.objects.count() == 0
        assert Vehicle.objects.count() == 0

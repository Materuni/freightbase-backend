"""Module 6 / Phase A -- fuel order lifecycle: multi-level approval
(reusing apps.cash.CashSystemConfiguration directly), issue/cancel state
guards, lookup-by-trip/truck_assignment, stats-by-provider. Matches
Thosmamis's live `FuelOrder`/`FuelOrderApproval` (read in full against
thosmamis_backend, the correct reference repo)."""
import threading
import uuid
from decimal import Decimal

from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.cash.models import CashSystemConfiguration
from apps.fuel.models import FuelOrder, FuelProvider
from apps.fuel.views.fuel_orders import FuelOrderViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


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


def make_order(**kwargs):
    provider = kwargs.pop("provider", None) or make_provider()
    defaults = dict(provider=provider, liters_requested=Decimal("100"), unit_price=Decimal("2500"))
    defaults.update(kwargs)
    return FuelOrder.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def two_level_config(threshold=Decimal("100000")):
    return CashSystemConfiguration.objects.create(
        approval_levels=2, first_level_approver_role="hod", first_level_max_amount=threshold,
        second_level_approver_role="finance",
    )


# -- order_number + total_cost --------------------------------------------

def test_order_number_auto_generated_and_total_cost_computed():
    tenant = make_tenant("t_fo_number")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req1", tenant)
        order = make_order(requested_by=requester, liters_requested=Decimal("100"), unit_price=Decimal("2500"))
        assert order.order_number.startswith("FO-")
        assert order.total_cost == Decimal("250000.00")


# -- single-level approval (default config) ------------------------------

def test_single_level_hod_approves_order():
    tenant = make_tenant("t_fo_single")
    hod = make_user("fo_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req2", tenant)
        order = make_order(requested_by=requester)
        assert order.required_approval_levels == 1

        resp = call(FuelOrderViewSet, {"post": "approve"}, hod, tenant, pk=order.id, data={"liters_approved": "100"})
        assert resp.status_code == 200, resp.data
        order.refresh_from_db()
        assert order.order_status == "approved"
        assert order.liters_approved == Decimal("100")


def test_regular_staff_cannot_approve():
    tenant = make_tenant("t_fo_denied")
    staff = make_user("fo_staff1", tenant)
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req3", tenant)
        order = make_order(requested_by=requester)
        resp = call(FuelOrderViewSet, {"post": "approve"}, staff, tenant, pk=order.id)
        assert resp.status_code == 403


def test_reject_sets_real_distinct_status():
    """Fixes a real Thosmamis gap: order_status must actually reflect
    rejection, not stay stuck at pending. See rules.md."""
    tenant = make_tenant("t_fo_reject")
    hod = make_user("fo_hod2", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req4", tenant)
        order = make_order(requested_by=requester)
        resp = call(FuelOrderViewSet, {"post": "reject"}, hod, tenant, pk=order.id, data={"notes": "No budget"})
        assert resp.status_code == 200, resp.data
        order.refresh_from_db()
        assert order.order_status == "rejected"


def test_cannot_approve_already_decided_order():
    tenant = make_tenant("t_fo_double_decide")
    hod = make_user("fo_hod3", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req5", tenant)
        order = make_order(requested_by=requester)
        call(FuelOrderViewSet, {"post": "approve"}, hod, tenant, pk=order.id)
        resp = call(FuelOrderViewSet, {"post": "approve"}, hod, tenant, pk=order.id)
        assert resp.status_code == 400


# -- two-level approval (reused CashSystemConfiguration) ---------------------

def test_two_level_chain_hod_then_finance():
    tenant = make_tenant("t_fo_two_level")
    hod = make_user("fo_hod4", tenant, archetype="hod")
    finance_user = make_user("fo_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        two_level_config(threshold=Decimal("100000"))
        requester = make_user("fo_req6", tenant)
        order = make_order(requested_by=requester, liters_requested=Decimal("100"), unit_price=Decimal("2500"))
        assert order.required_approval_levels == 2

        r1 = call(FuelOrderViewSet, {"post": "approve"}, hod, tenant, pk=order.id)
        assert r1.status_code == 200, r1.data
        order.refresh_from_db()
        assert order.order_status == "pending"

        r2 = call(FuelOrderViewSet, {"post": "approve"}, finance_user, tenant, pk=order.id)
        assert r2.status_code == 200, r2.data
        order.refresh_from_db()
        assert order.order_status == "approved"
        assert order.approvals.count() == 2


def test_hod_cannot_skip_to_level_two():
    tenant = make_tenant("t_fo_skip_level")
    finance_user = make_user("fo_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        two_level_config(threshold=Decimal("100000"))
        requester = make_user("fo_req7", tenant)
        order = make_order(requested_by=requester, liters_requested=Decimal("100"), unit_price=Decimal("2500"))
        resp = call(FuelOrderViewSet, {"post": "approve"}, finance_user, tenant, pk=order.id)
        assert resp.status_code == 403


# -- issue / cancel -------------------------------------------------------

def test_issue_requires_approved_status():
    tenant = make_tenant("t_fo_issue_unapproved")
    hod = make_user("fo_hod5", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req8", tenant)
        order = make_order(requested_by=requester)
        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id, data={"liters_issued": "100"})
        assert resp.status_code == 400


def test_issue_approved_order():
    tenant = make_tenant("t_fo_issue")
    hod = make_user("fo_hod6", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req9", tenant)
        order = make_order(requested_by=requester, liters_requested=Decimal("100"), unit_price=Decimal("2500"))
        order.provider.cached_cash_balance = Decimal("10000000")
        order.provider.save()
        order.approve(hod, liters_approved=Decimal("90"))

        resp = call(FuelOrderViewSet, {"post": "issue"}, hod, tenant, pk=order.id, data={"liters_issued": "85"})
        assert resp.status_code == 200, resp.data
        order.refresh_from_db()
        assert order.order_status == "issued"
        assert order.liters_issued == Decimal("85")
        assert order.total_cost == Decimal("212500.00")
        assert order.issued_by_id == hod.id


def test_regular_staff_cannot_issue():
    tenant = make_tenant("t_fo_issue_denied")
    hod = make_user("fo_hod7", tenant, archetype="hod")
    staff = make_user("fo_staff2", tenant)
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req10", tenant)
        order = make_order(requested_by=requester)
        order.provider.cached_cash_balance = Decimal("10000000")
        order.provider.save()
        order.approve(hod)
        resp = call(FuelOrderViewSet, {"post": "issue"}, staff, tenant, pk=order.id)
        assert resp.status_code == 403


def test_cannot_cancel_issued_order():
    tenant = make_tenant("t_fo_cancel_issued")
    hod = make_user("fo_hod8", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req11", tenant)
        order = make_order(requested_by=requester)
        order.provider.cached_cash_balance = Decimal("10000000")
        order.provider.save()
        order.approve(hod)
        order.issue(hod)
        resp = call(FuelOrderViewSet, {"post": "cancel"}, hod, tenant, pk=order.id)
        assert resp.status_code == 400


def test_cancel_pending_order():
    tenant = make_tenant("t_fo_cancel_pending")
    hod = make_user("fo_hod9", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req12", tenant)
        order = make_order(requested_by=requester)
        resp = call(FuelOrderViewSet, {"post": "cancel"}, hod, tenant, pk=order.id, data={"reason": "Trip cancelled"})
        assert resp.status_code == 200, resp.data
        order.refresh_from_db()
        assert order.order_status == "cancelled"


# -- lookup + stats ---------------------------------------------------------

def test_stats_grouped_by_provider():
    tenant = make_tenant("t_fo_stats")
    hod = make_user("fo_hod10", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req13", tenant)
        provider_a = make_provider(name="Provider A")
        provider_b = make_provider(name="Provider B")
        make_order(requested_by=requester, provider=provider_a, liters_requested=Decimal("50"))
        make_order(requested_by=requester, provider=provider_a, liters_requested=Decimal("30"))
        make_order(requested_by=requester, provider=provider_b, liters_requested=Decimal("20"))

        resp = call(FuelOrderViewSet, {"get": "stats"}, hod, tenant)
        assert resp.status_code == 200, resp.data
        assert resp.data["overall"]["total_orders"] == 3
        by_provider = {row["provider__name"]: row for row in resp.data["by_provider"]}
        assert by_provider["Provider A"]["count"] == 2


def test_lookup_by_trip():
    from apps.directory.models import Client
    from apps.transportation.models import Trip

    tenant = make_tenant("t_fo_by_trip")
    hod = make_user("fo_hod11", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_req14", tenant)
        client = Client.objects.create(name="Test Client")
        trip = Trip.objects.create(reference="TRP-FO-1", client=client, origin="Dar", destination="Lusaka")
        make_order(requested_by=requester, trip=trip)
        make_order(requested_by=requester)

        resp = call(FuelOrderViewSet, {"get": "list"}, hod, tenant, data={"trip": str(trip.id)})
        results = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        assert len(results) == 1


# -- concurrency -------------------------------------------------------------

@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_order_creation_does_not_collide_on_order_number():
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_fo_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        requester = make_user(f"fo_conc_req_{suffix}", tenant)
        provider = make_provider(name=f"Concurrent Provider {suffix}")

    results = {}
    barrier = threading.Barrier(2)

    def worker(key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            order = FuelOrder.objects.create(provider=provider, liters_requested=Decimal("10"), requested_by=requester)
            results[key] = order.order_number
        connections.close_all()

    t1 = threading.Thread(target=worker, args=("t1",))
    t2 = threading.Thread(target=worker, args=("t2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert results["t1"] != results["t2"]
    with schema_context(tenant.schema_name):
        assert FuelOrder.objects.count() == 2


# -- cross-tenant isolation ---------------------------------------------------

def test_fuel_orders_isolated_across_tenants():
    tenant_a = make_tenant("t_fo_iso_a")
    tenant_b = make_tenant("t_fo_iso_b")
    with schema_context(tenant_a.schema_name):
        requester_a = make_user("fo_iso_req_a", tenant_a)
        make_order(requested_by=requester_a)
        assert FuelOrder.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert FuelOrder.objects.count() == 0

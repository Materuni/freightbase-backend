"""Fuel order list / detail pages: what the API returns so the pages can say
what an order is for (Thosmamis' "Fuel for": trip or file number, client,
truck), who may act on it, its approval steps, and the order-type filter and
wider search."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context

from apps.fuel.tests.test_fuel_order_lifecycle import call, make_order, make_provider, make_tenant, make_user
from apps.fuel.views.fuel_orders import FuelOrderViewSet

pytestmark = pytest.mark.django_db


def _results(resp):
    return resp.data["results"] if isinstance(resp.data, dict) else resp.data


def test_trip_order_shows_trip_reference_and_client():
    from apps.directory.models import Client
    from apps.transportation.models import Trip

    tenant = make_tenant("t_fo_disp_trip")
    hod = make_user("fo_disp_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_disp_req1", tenant)
        trip = Trip.objects.create(client=Client.objects.create(name="Saadani Logistics"), origin="Arusha", destination="Mbeya")
        order = make_order(requested_by=requester, trip=trip, order_source="cargo")

        resp = call(FuelOrderViewSet, {"get": "retrieve"}, hod, tenant, pk=order.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["trip_reference"] == trip.reference
        assert resp.data["client_name"] == "Saadani Logistics"
        assert resp.data["requested_by_name"] is not None


def test_pending_order_tells_an_eligible_approver_they_can_approve():
    tenant = make_tenant("t_fo_disp_perm")
    hod = make_user("fo_disp_hod2", tenant, archetype="hod")
    staff = make_user("fo_disp_staff2", tenant)
    with schema_context(tenant.schema_name):
        order = make_order(requested_by=make_user("fo_disp_req2", tenant))

        as_hod = call(FuelOrderViewSet, {"get": "retrieve"}, hod, tenant, pk=order.id).data
        as_staff = call(FuelOrderViewSet, {"get": "retrieve"}, staff, tenant, pk=order.id).data
        assert as_hod["next_approval_level"] == 1
        assert as_hod["can_approve"] is True and as_hod["can_manage"] is True
        assert as_staff["can_approve"] is False and as_staff["can_manage"] is False


def test_approve_response_includes_the_new_approval_step():
    tenant = make_tenant("t_fo_disp_steps")
    hod = make_user("fo_disp_hod3", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        order = make_order(requested_by=make_user("fo_disp_req3", tenant))
        resp = call(FuelOrderViewSet, {"post": "approve"}, hod, tenant, pk=order.id, data={"liters_approved": "90"})
        assert resp.status_code == 200, resp.data
        assert resp.data["order_status"] == "approved"
        assert len(resp.data["approvals"]) == 1
        assert resp.data["approvals"][0]["approved_liters"] == "90.00"
        assert resp.data["approved_by_name"] is not None
        assert resp.data["can_approve"] is False


def test_filter_by_order_type_and_search_by_trip_reference():
    from apps.directory.models import Client
    from apps.transportation.models import Trip

    tenant = make_tenant("t_fo_disp_filter")
    hod = make_user("fo_disp_hod4", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_disp_req4", tenant)
        provider = make_provider()
        trip = Trip.objects.create(client=Client.objects.create(name="Client X"), origin="Dar", destination="Lusaka")
        make_order(requested_by=requester, provider=provider, trip=trip, order_source="cargo")
        make_order(requested_by=requester, provider=provider, order_source="office", liters_requested=Decimal("20"))

        office = _results(call(FuelOrderViewSet, {"get": "list"}, hod, tenant, data={"order_source": "office"}))
        assert [o["order_source"] for o in office] == ["office"]

        found = _results(call(FuelOrderViewSet, {"get": "list"}, hod, tenant, data={"search": trip.reference}))
        assert len(found) == 1 and found[0]["trip_reference"] == trip.reference


def test_stats_follow_the_list_filters():
    tenant = make_tenant("t_fo_disp_stats")
    hod = make_user("fo_disp_hod5", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        requester = make_user("fo_disp_req5", tenant)
        make_order(requested_by=requester, order_source="office")
        make_order(requested_by=requester, order_source="cargo")
        make_order(requested_by=requester, order_source="cargo")

        resp = call(FuelOrderViewSet, {"get": "stats"}, hod, tenant, data={"order_source": "cargo"})
        assert resp.data["overall"]["total_orders"] == 2
        by_status = {row["order_status"]: row["count"] for row in resp.data["by_status"]}
        assert by_status == {"pending": 2}


def test_awaiting_me_lists_only_orders_the_user_can_decide():
    tenant = make_tenant("t_fo_disp_mine")
    hod = make_user("fo_disp_hod6", tenant, archetype="hod")
    staff = make_user("fo_disp_staff6", tenant)
    with schema_context(tenant.schema_name):
        requester = make_user("fo_disp_req6", tenant)
        pending = make_order(requested_by=requester)
        decided = make_order(requested_by=requester)
        call(FuelOrderViewSet, {"post": "approve"}, hod, tenant, pk=decided.id)

        mine = _results(call(FuelOrderViewSet, {"get": "list"}, hod, tenant, data={"awaiting_me": "true"}))
        assert [o["id"] for o in mine] == [str(pending.id)]
        assert _results(call(FuelOrderViewSet, {"get": "list"}, staff, tenant, data={"awaiting_me": "true"})) == []


def test_trip_order_without_a_truck_lists_every_truck_on_the_trip():
    from apps.directory.models import Client
    from apps.fleet.models import Driver, Vehicle
    from apps.transportation.models import Trip, TruckAssignment

    tenant = make_tenant("t_fo_disp_plates")
    hod = make_user("fo_disp_hod7", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        trip = Trip.objects.create(client=Client.objects.create(name="Client P"), origin="Dar", destination="Ndola")
        for plate in ("T 101 AAA", "T 202 BBB"):
            TruckAssignment.objects.create(
                trip=trip, vehicle=Vehicle.objects.create(name=plate, plate_number=plate, vehicle_type="truck"),
                driver=Driver.objects.create(full_name=f"Driver {plate}"),
            )
        order = make_order(requested_by=make_user("fo_disp_req7", tenant), trip=trip, order_source="cargo")

        data = call(FuelOrderViewSet, {"get": "retrieve"}, hod, tenant, pk=order.id).data
        assert sorted(data["truck_plates"]) == ["T 101 AAA", "T 202 BBB"]

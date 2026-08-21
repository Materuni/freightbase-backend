"""Module 6 / Phase D (checkpoints, chunk 3 of 3) -- checkpoint CRUD views,
bulk-create-per-trip, trip fuel summary, manual attribute-balance. The
model/service layer (chunks 1-2) already has its own dedicated test files;
this one is API-surface focused: routing, chaining via a real request,
bulk behavior, and the aggregation endpoints."""
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.fleet.models import Driver, Vehicle
from apps.fuel.models import FuelCheckpoint, FuelCheckpointCity, FuelConsumptionCheckpoint, TruckFuelBalance
from apps.fuel.views.fuel_checkpoint import (
    FuelCheckpointCityViewSet, FuelCheckpointViewSet, FuelConsumptionCheckpointViewSet,
)
from apps.tenants.models import Tenant
from apps.transportation.models import Trip, TruckAssignment
from apps.transportation.views.trips import TripViewSet

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_scenario(prefix, *, n_assignments=1):
    client = Client.objects.create(name="Client Co")
    trip = Trip.objects.create(reference=f"TRP-{prefix}", client=client, origin="A", destination="B")
    assignments = []
    for i in range(n_assignments):
        vehicle = Vehicle.objects.create(name="Truck", plate_number=f"{prefix}{i:02d}", vehicle_type="truck")
        driver = Driver.objects.create(full_name=f"Driver {i}")
        assignments.append(TruckAssignment.objects.create(trip=trip, vehicle=vehicle, driver=driver))
    return trip, assignments


def make_segment(prefix, *, ratio="0.30", distance="100.00"):
    city_a = FuelCheckpointCity.objects.create(city_name=f"{prefix}-A")
    city_b = FuelCheckpointCity.objects.create(city_name=f"{prefix}-B")
    return FuelCheckpoint.objects.create(
        from_location=city_a, to_location=city_b, fuel_ratio=ratio, truck_type="loaded",
        distance_km=Decimal(distance),
    )


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- FuelCheckpointCity / FuelCheckpoint CRUD ------------------------------

def test_create_checkpoint_city_and_segment():
    tenant = make_tenant("t_view_city")
    staff = make_user("view_city_staff", tenant)
    with schema_context(tenant.schema_name):
        resp = call(FuelCheckpointCityViewSet, {"post": "create"}, staff, tenant, data={"city_name": "Dar es Salaam"})
        assert resp.status_code == 201, resp.data
        city_id = resp.data["id"]
        resp2 = call(FuelCheckpointCityViewSet, {"post": "create"}, staff, tenant, data={"city_name": "Mbeya"})
        city2_id = resp2.data["id"]

        resp3 = call(FuelCheckpointViewSet, {"post": "create"}, staff, tenant, data={
            "from_location": city_id, "to_location": city2_id, "fuel_ratio": "0.35", "truck_type": "loaded",
            "distance_km": "820.00",
        })
        assert resp3.status_code == 201, resp3.data
        assert resp3.data["from_location_name"] == "Dar es Salaam"


# -- FuelConsumptionCheckpoint create via API (chaining) -------------------

def test_first_checkpoint_via_api_requires_from_odometer():
    tenant = make_tenant("t_view_first")
    staff = make_user("view_first_staff", tenant)
    with schema_context(tenant.schema_name):
        _, [assignment] = make_scenario("vf1")
        segment = make_segment("vf1")
        resp = call(FuelConsumptionCheckpointViewSet, {"post": "create"}, staff, tenant, data={
            "truck_assignment": str(assignment.id), "fuel_checkpoint": str(segment.id),
        })
        assert resp.status_code == 400


def test_second_checkpoint_via_api_chains_from_previous():
    tenant = make_tenant("t_view_chain")
    staff = make_user("view_chain_staff", tenant)
    with schema_context(tenant.schema_name):
        _, [assignment] = make_scenario("vch")
        segment = make_segment("vch")
        first = call(FuelConsumptionCheckpointViewSet, {"post": "create"}, staff, tenant, data={
            "truck_assignment": str(assignment.id), "fuel_checkpoint": str(segment.id),
            "from_odometer_reading": "0", "to_odometer_reading": "100",
        })
        assert first.status_code == 201, first.data

        second = call(FuelConsumptionCheckpointViewSet, {"post": "create"}, staff, tenant, data={
            "truck_assignment": str(assignment.id), "fuel_checkpoint": str(segment.id),
            "to_odometer_reading": "250",
        })
        assert second.status_code == 201, second.data
        assert second.data["from_odometer_reading"] == "100.00"
        assert second.data["total_distance"] == "150.00"


def test_update_checkpoint_odometer_via_api():
    tenant = make_tenant("t_view_update")
    staff = make_user("view_update_staff", tenant)
    with schema_context(tenant.schema_name):
        _, [assignment] = make_scenario("vup")
        segment = make_segment("vup")
        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment, from_odometer_reading=Decimal("0"),
        )
        resp = call(FuelConsumptionCheckpointViewSet, {"patch": "partial_update"}, staff, tenant, pk=cp.id, data={
            "to_odometer_reading": "50",
        })
        assert resp.status_code == 200, resp.data
        cp.refresh_from_db()
        assert cp.fuel_consumed_liters == Decimal("15.00")


# -- bulk-create-for-trip ---------------------------------------------------

def test_bulk_create_for_trip_covers_all_active_assignments():
    tenant = make_tenant("t_view_bulk")
    staff = make_user("view_bulk_staff", tenant)
    with schema_context(tenant.schema_name):
        trip, [a1, a2] = make_scenario("vbk", n_assignments=2)
        segment = make_segment("vbk")
        # seed a starting odometer for both so bulk-create can chain
        FuelConsumptionCheckpoint.objects.create(truck_assignment=a1, fuel_checkpoint=segment, from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("10"))
        FuelConsumptionCheckpoint.objects.create(truck_assignment=a2, fuel_checkpoint=segment, from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("20"))

        resp = call(FuelConsumptionCheckpointViewSet, {"post": "bulk_create_for_trip"}, staff, tenant, data={
            "trip": str(trip.id), "fuel_checkpoint": str(segment.id),
        })
        assert resp.status_code == 201, resp.data
        assert len(resp.data) == 2
        odos = sorted(row["from_odometer_reading"] for row in resp.data)
        assert odos == ["10.00", "20.00"]


def test_bulk_create_skips_assignments_with_open_row_by_default():
    tenant = make_tenant("t_view_bulk_skip")
    staff = make_user("view_bulk_skip_staff", tenant)
    with schema_context(tenant.schema_name):
        trip, [a1] = make_scenario("vbs", n_assignments=1)
        segment = make_segment("vbs")
        FuelConsumptionCheckpoint.objects.create(truck_assignment=a1, fuel_checkpoint=segment, from_odometer_reading=Decimal("0"))  # open

        resp = call(FuelConsumptionCheckpointViewSet, {"post": "bulk_create_for_trip"}, staff, tenant, data={
            "trip": str(trip.id), "fuel_checkpoint": str(segment.id),
        })
        assert resp.status_code == 201
        assert len(resp.data) == 0


# -- trip fuel summary / attribute-fuel-balance ----------------------------

def test_trip_fuel_summary_endpoint_aggregates_across_assignments():
    tenant = make_tenant("t_view_summary")
    staff = make_user("view_summary_staff", tenant)
    with schema_context(tenant.schema_name):
        trip, [a1, a2] = make_scenario("vsm", n_assignments=2)
        TruckFuelBalance.objects.create(vehicle=a1.vehicle, current_liters=Decimal("50"))
        TruckFuelBalance.objects.create(vehicle=a2.vehicle, current_liters=Decimal("30"))
        a1.attribute_balance_to_trip(staff)
        a2.attribute_balance_to_trip(staff)

        resp = call(TripViewSet, {"get": "fuel_summary"}, staff, tenant, pk=trip.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["total_total_issued_liters"] == "80.00"
        assert len(resp.data["assignments"]) == 2


def test_attribute_fuel_balance_endpoint():
    tenant = make_tenant("t_view_attribute")
    staff = make_user("view_attribute_staff", tenant)
    with schema_context(tenant.schema_name):
        trip, [assignment] = make_scenario("vat")
        TruckFuelBalance.objects.create(vehicle=assignment.vehicle, current_liters=Decimal("40"))

        resp = call(TripViewSet, {"post": "attribute_fuel_balance"}, staff, tenant, pk=trip.id, data={
            "assignment": str(assignment.id),
        })
        assert resp.status_code == 201, resp.data
        assert resp.data["liters"] == "40.00"


def test_attribute_fuel_balance_endpoint_nothing_to_attribute():
    tenant = make_tenant("t_view_attribute_none")
    staff = make_user("view_attribute_none_staff", tenant)
    with schema_context(tenant.schema_name):
        trip, [assignment] = make_scenario("van")
        resp = call(TripViewSet, {"post": "attribute_fuel_balance"}, staff, tenant, pk=trip.id, data={
            "assignment": str(assignment.id),
        })
        assert resp.status_code == 200
        assert resp.data["detail"] == "Nothing to attribute."


def test_recalculate_carryover_endpoint_rebuilds_attribution():
    tenant = make_tenant("t_view_recalc")
    staff = make_user("view_recalc_staff", tenant)
    with schema_context(tenant.schema_name):
        trip, [assignment] = make_scenario("vrc")
        TruckFuelBalance.objects.create(vehicle=assignment.vehicle, current_liters=Decimal("100"))
        assignment.attribute_balance_to_trip(staff)
        segment = make_segment("vrc", ratio="0.30")
        FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment,
            fuel_checkpoint=segment,
            from_odometer_reading=Decimal("0"),
            to_odometer_reading=Decimal("100"),
        )

        resp = call(TripViewSet, {"post": "recalculate_carryover"}, staff, tenant, pk=trip.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["message"] == "Carry-over recalculated"
        assert resp.data["summary"]["total_total_issued_liters"] is not None
        assert len(resp.data["recalculated"]) == 1


# -- cross-tenant isolation -------------------------------------------------

def test_checkpoint_list_isolated_across_tenants():
    tenant_a = make_tenant("t_view_iso_a")
    tenant_b = make_tenant("t_view_iso_b")
    staff_a = make_user("view_iso_staff_a", tenant_a)
    staff_b = make_user("view_iso_staff_b", tenant_b)
    def _rows(resp):
        return resp.data["results"] if isinstance(resp.data, dict) and "results" in resp.data else resp.data

    with schema_context(tenant_a.schema_name):
        make_segment("visa")
        resp = call(FuelCheckpointViewSet, {"get": "list"}, staff_a, tenant_a)
        assert len(_rows(resp)) == 1
    with schema_context(tenant_b.schema_name):
        resp = call(FuelCheckpointViewSet, {"get": "list"}, staff_b, tenant_b)
        assert len(_rows(resp)) == 0

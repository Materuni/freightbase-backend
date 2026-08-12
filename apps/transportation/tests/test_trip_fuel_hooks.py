"""Module 6 / Phase D (checkpoints, chunk 2 of 3) -- trip-lifecycle fuel
hooks: carry-over attribution on start_trip(), the fuel-completion gate
(with force_complete/override_reason) on complete_trip(). Matches
Thosmamis's TripStartView/TripCompleteView gate behavior, trimmed per the
chunk-1 scope decisions already documented in Module 6's rules.md
(no multi-cause diagnostic breakdown -- just the blocking checks)."""
from decimal import Decimal

from django_tenants.utils import schema_context
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.fleet.models import Driver, Vehicle
from apps.fuel.models import FuelCheckpoint, FuelCheckpointCity, FuelConsumptionCheckpoint, TruckFuelBalance, TruckFuelTransaction
from apps.tenants.models import Tenant
from apps.transportation.models import Trip, TruckAssignment
from apps.transportation.services import trip_lifecycle

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_scenario(prefix, *, trip_status="planned"):
    vehicle = Vehicle.objects.create(name="Truck", plate_number=f"{prefix}001", vehicle_type="truck")
    driver = Driver.objects.create(full_name="Driver One")
    client = Client.objects.create(name="Client Co")
    trip = Trip.objects.create(reference=f"TRP-{prefix}", client=client, origin="A", destination="B", trip_status=trip_status)
    assignment = TruckAssignment.objects.create(trip=trip, vehicle=vehicle, driver=driver, assignment_status="assigned" if trip_status == "planned" else "delivered")
    return vehicle, trip, assignment


def make_checkpoint_segment(prefix, *, ratio="0.30", distance="100.00"):
    city_a = FuelCheckpointCity.objects.create(city_name=f"{prefix}-A")
    city_b = FuelCheckpointCity.objects.create(city_name=f"{prefix}-B")
    return FuelCheckpoint.objects.create(
        from_location=city_a, to_location=city_b, fuel_ratio=ratio, truck_type="loaded",
        distance_km=Decimal(distance),
    )


# -- start_trip: carry-over attribution ------------------------------------

def test_start_trip_attributes_carryover_balance():
    tenant = make_tenant("t_start_attr")
    user = make_user("start_attr_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("sta")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("120"))

        trip_lifecycle.start_trip(trip, user=user)

        assert assignment.compute_from_balance_liters() == Decimal("120.00")
        # Physical balance unchanged -- attribution is ledger-only.
        assert TruckFuelBalance.objects.get(vehicle=vehicle).current_liters == Decimal("120.00")


def test_start_trip_without_user_skips_attribution_and_still_starts():
    tenant = make_tenant("t_start_no_user")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("stn")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("120"))

        trip_lifecycle.start_trip(trip)

        trip.refresh_from_db()
        assert trip.trip_status == "in_transit"
        assert assignment.compute_from_balance_liters() == Decimal("0.00")


def test_start_trip_with_zero_balance_creates_no_attribution_row():
    tenant = make_tenant("t_start_zero")
    user = make_user("start_zero_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("stz")

        trip_lifecycle.start_trip(trip, user=user)

        assert TruckFuelTransaction.objects.filter(truck_assignment=assignment).count() == 0


# -- complete_trip: fuel completion gate -----------------------------------

def test_complete_blocked_by_open_checkpoint():
    tenant = make_tenant("t_complete_open_cp")
    user = make_user("complete_open_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("cpo", trip_status="delivered")
        segment = make_checkpoint_segment("cpo")
        FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment, from_odometer_reading=Decimal("100"),
        )  # to_odometer_reading left unset -- an "open" row

        with pytest.raises(ValueError, match="fuel checkpoint"):
            trip_lifecycle.complete_trip(trip, user=user)

        trip.refresh_from_db()
        assert trip.trip_status == "delivered"


def test_complete_blocked_by_fuel_without_consumption():
    tenant = make_tenant("t_complete_no_consumption")
    user = make_user("complete_nc_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("nco", trip_status="delivered")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("100"))
        assignment.attribute_balance_to_trip(user)  # fuel attributed, zero consumption recorded

        with pytest.raises(ValueError, match="no consumption recorded"):
            trip_lifecycle.complete_trip(trip, user=user)


def test_complete_succeeds_with_no_fuel_activity():
    tenant = make_tenant("t_complete_no_fuel")
    user = make_user("complete_none_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("nof", trip_status="delivered")

        trip_lifecycle.complete_trip(trip, user=user)

        trip.refresh_from_db()
        assert trip.trip_status == "completed"


def test_complete_succeeds_when_consumption_matches_attribution():
    tenant = make_tenant("t_complete_matched")
    user = make_user("complete_matched_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("mtc", trip_status="delivered")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("100"))
        assignment.attribute_balance_to_trip(user)
        segment = make_checkpoint_segment("mtc", ratio="0.30")
        FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment,
            from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("100"),
        )

        trip_lifecycle.complete_trip(trip, user=user)

        trip.refresh_from_db()
        assert trip.trip_status == "completed"


def test_force_complete_requires_override_reason():
    tenant = make_tenant("t_force_no_reason")
    user = make_user("force_no_reason_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("fnr", trip_status="delivered")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("100"))
        assignment.attribute_balance_to_trip(user)

        with pytest.raises(ValueError, match="override_reason"):
            trip_lifecycle.complete_trip(trip, user=user, force_complete=True)


def test_force_complete_with_reason_completes_and_records_note():
    tenant = make_tenant("t_force_reason")
    user = make_user("force_reason_user", tenant)
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("frr", trip_status="delivered")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("100"))
        assignment.attribute_balance_to_trip(user)

        trip_lifecycle.complete_trip(trip, user=user, force_complete=True, override_reason="Driver confirmed by phone")

        trip.refresh_from_db()
        assert trip.trip_status == "completed"
        assert "Driver confirmed by phone" in trip.special_instructions
        assert "FUEL GATE OVERRIDE" in trip.special_instructions


def test_complete_still_rejects_wrong_status():
    tenant = make_tenant("t_complete_wrong_status")
    with schema_context(tenant.schema_name):
        _, trip, _ = make_scenario("wst", trip_status="planned")
        with pytest.raises(ValueError, match="Cannot complete"):
            trip_lifecycle.complete_trip(trip)


# -- cross-tenant isolation -------------------------------------------------

def test_fuel_hooks_isolated_across_tenants():
    tenant_a = make_tenant("t_hooks_iso_a")
    tenant_b = make_tenant("t_hooks_iso_b")
    user_a = make_user("hooks_iso_user_a", tenant_a)
    with schema_context(tenant_a.schema_name):
        vehicle, trip, assignment = make_scenario("hia")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("30"))
        trip_lifecycle.start_trip(trip, user=user_a)
        assert TruckFuelTransaction.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert TruckFuelTransaction.objects.count() == 0

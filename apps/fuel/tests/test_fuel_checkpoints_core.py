"""Module 6 / Phase D (checkpoints, chunk 1) -- checkpoint models, the
TruckFuelTransaction consumption_checkpoint/affects_balance extension, and
TruckAssignment's fuel-summary computation methods. This is the model/service
layer only -- no views/endpoints or trip-lifecycle hooks yet (deliberately
chunked, see rules.md). Matches Thosmamis's live `FuelConsumptionCheckpoint`/
`TruckFuelService.sync_consumption_checkpoint`/`record_trip_balance_attribution`/
`TruckAssignment` fuel-summary methods (read in full against thosmamis_backend,
the correct reference repo)."""
from decimal import Decimal

from django_tenants.utils import schema_context
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.fleet.models import Driver, Vehicle
from apps.fuel.models import (
    FuelCheckpoint, FuelCheckpointCity, FuelConsumptionCheckpoint, FuelOrder, FuelProvider,
    TripFuelCheckpoint, TruckFuelBalance, TruckFuelTransaction,
)
from apps.fuel.services.truck_fuel_service import TruckFuelService
from apps.tenants.models import Tenant
from apps.transportation.models import Trip, TruckAssignment

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_scenario(prefix):
    """One trip, one truck assignment, ready for fuel-summary tests."""
    vehicle = Vehicle.objects.create(name="Truck", plate_number=f"{prefix}001", vehicle_type="truck")
    driver = Driver.objects.create(full_name="Driver One")
    client = Client.objects.create(name="Client Co")
    trip = Trip.objects.create(reference=f"TRP-{prefix}", client=client, origin="A", destination="B")
    assignment = TruckAssignment.objects.create(trip=trip, vehicle=vehicle, driver=driver)
    return vehicle, trip, assignment


def make_checkpoint_segment(prefix, *, ratio="0.30", distance="100.00"):
    city_a = FuelCheckpointCity.objects.create(city_name=f"{prefix}-A")
    city_b = FuelCheckpointCity.objects.create(city_name=f"{prefix}-B")
    return FuelCheckpoint.objects.create(
        from_location=city_a, to_location=city_b, fuel_ratio=ratio, truck_type="loaded",
        distance_km=Decimal(distance),
    )


def make_provider(**kwargs):
    defaults = dict(name=f"Provider {FuelProvider.objects.count() + 1}")
    defaults.update(kwargs)
    return FuelProvider.objects.create(**defaults)


# -- FuelConsumptionCheckpoint: computed distance/consumption -------------

def test_checkpoint_computes_distance_and_consumption_from_ratio():
    tenant = make_tenant("t_cp_compute")
    with schema_context(tenant.schema_name):
        _, _, assignment = make_scenario("cpc")
        segment = make_checkpoint_segment("cpc", ratio="0.30")
        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment,
            from_odometer_reading=Decimal("1000"), to_odometer_reading=Decimal("1100"),
        )
        assert cp.total_distance == Decimal("100.00")
        assert cp.fuel_consumed_liters == Decimal("30.00")


def test_checkpoint_ratio_override_takes_precedence():
    tenant = make_tenant("t_cp_override")
    with schema_context(tenant.schema_name):
        _, _, assignment = make_scenario("cpo")
        segment = make_checkpoint_segment("cpo", ratio="0.30")
        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment, fuel_ratio_override=Decimal("0.50"),
            from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("100"),
        )
        assert cp.fuel_consumed_liters == Decimal("50.00")


def test_checkpoint_open_row_has_zero_distance_and_consumption():
    tenant = make_tenant("t_cp_open")
    with schema_context(tenant.schema_name):
        _, _, assignment = make_scenario("cpk")
        segment = make_checkpoint_segment("cpk")
        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment, from_odometer_reading=Decimal("1000"),
        )
        assert cp.total_distance == Decimal("0.00")
        assert cp.fuel_consumed_liters == Decimal("0.00")


# -- snapshot freeze --------------------------------------------------------

def test_before_after_snapshot_frozen_on_first_save_not_recomputed():
    tenant = make_tenant("t_cp_snapshot")
    hod = make_user("cps_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("cps")
        provider = make_provider(cached_cash_balance=Decimal("1000000"))
        requester = make_user("cps_req1", tenant)
        order = FuelOrder.objects.create(
            provider=provider, truck_assignment=assignment, requested_by=requester,
            liters_requested=Decimal("100"), unit_price=Decimal("2500"), payment_type="deposit",
        )
        order.approve(hod)
        order.issue(hod, liters_issued=Decimal("100"))

        segment = make_checkpoint_segment("cps", ratio="0.30")
        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment,
            from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("100"),
        )
        assert cp.before_fuel_liters == Decimal("100.00")
        assert cp.after_fuel_liters == Decimal("70.00")

        # Issue a second order after the checkpoint exists -- if the
        # snapshot recomputed on every save, editing this row afterwards
        # would drift; it must not.
        order2 = FuelOrder.objects.create(
            provider=provider, truck_assignment=assignment, requested_by=requester,
            liters_requested=Decimal("50"), unit_price=Decimal("2500"), payment_type="deposit",
        )
        order2.approve(hod)
        order2.issue(hod, liters_issued=Decimal("50"))

        cp.notes = "edited"
        cp.save()
        cp.refresh_from_db()
        assert cp.before_fuel_liters == Decimal("100.00")
        assert cp.after_fuel_liters == Decimal("70.00")


# -- sync to TruckFuelTransaction/TruckFuelBalance -------------------------

def test_checkpoint_save_creates_linked_consumption_transaction_and_drains_balance():
    tenant = make_tenant("t_cp_sync")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("cpy")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("200"))
        segment = make_checkpoint_segment("cpy", ratio="0.30")

        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment,
            from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("100"),
        )
        txn = TruckFuelTransaction.objects.get(consumption_checkpoint=cp)
        assert txn.transaction_type == "consumption"
        assert txn.liters == Decimal("30.00")

        balance = TruckFuelBalance.objects.get(vehicle=vehicle)
        assert balance.current_liters == Decimal("170.00")


def test_updating_checkpoint_odometer_updates_linked_transaction_and_balance():
    tenant = make_tenant("t_cp_sync_update")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("cpu")
        user = make_user("cpu_user", tenant)
        # Seed the starting balance through reset_fuel_counter() (the real
        # path that records a baseline recalculate_balance() can rebuild
        # from), not a direct TruckFuelBalance.create() -- the sync path
        # below recalculates on update, which only knows about the ledger
        # + reset_opening_liters, not an out-of-band current_liters.
        TruckFuelService.reset_fuel_counter(vehicle=vehicle, opening_liters=Decimal("200"), notes="seed", user=user)
        segment = make_checkpoint_segment("cpu", ratio="0.30")

        cp = FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment,
            from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("100"),
        )
        assert TruckFuelBalance.objects.get(vehicle=vehicle).current_liters == Decimal("170.00")

        cp.to_odometer_reading = Decimal("200")
        cp.save()

        txn = TruckFuelTransaction.objects.get(consumption_checkpoint=cp)
        assert txn.liters == Decimal("60.00")
        assert TruckFuelBalance.objects.get(vehicle=vehicle).current_liters == Decimal("140.00")


# -- record_trip_balance_attribution ---------------------------------------

def test_attribution_does_not_change_physical_balance():
    tenant = make_tenant("t_attr_no_change")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("atn")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("50"))
        user = make_user("atn_user", tenant)

        txn = TruckFuelService.record_trip_balance_attribution(
            vehicle=vehicle, liters=Decimal("50"), truck_assignment=assignment, user=user,
        )
        assert txn.affects_balance is False
        assert TruckFuelBalance.objects.get(vehicle=vehicle).current_liters == Decimal("50.00")
        assert assignment.compute_from_balance_liters() == Decimal("50.00")


def test_attribution_rejects_mismatched_vehicle():
    tenant = make_tenant("t_attr_mismatch")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("atm")
        other_vehicle = Vehicle.objects.create(name="Other", plate_number="ATM999", vehicle_type="truck")
        user = make_user("atm_user", tenant)
        with pytest.raises(ValueError):
            TruckFuelService.record_trip_balance_attribution(
                vehicle=other_vehicle, liters=Decimal("10"), truck_assignment=assignment, user=user,
            )


# -- TruckAssignment computation methods -----------------------------------

def test_compute_from_orders_liters_sums_issued_orders_only():
    tenant = make_tenant("t_orders_sum")
    hod = make_user("ord_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("ord")
        provider = make_provider(cached_cash_balance=Decimal("1000000"))
        requester = make_user("ord_req1", tenant)

        issued = FuelOrder.objects.create(
            provider=provider, truck_assignment=assignment, requested_by=requester,
            liters_requested=Decimal("40"), unit_price=Decimal("2500"), payment_type="deposit",
        )
        issued.approve(hod)
        issued.issue(hod, liters_issued=Decimal("40"))

        pending = FuelOrder.objects.create(
            provider=provider, truck_assignment=assignment, requested_by=requester,
            liters_requested=Decimal("999"), unit_price=Decimal("2500"), payment_type="deposit",
        )

        assert assignment.compute_from_orders_liters() == Decimal("40.00")


def test_carryover_and_attribute_balance_to_trip():
    tenant = make_tenant("t_carryover")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("cov")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("75"))
        user = make_user("cov_user", tenant)

        assert assignment.compute_carryover_liters_to_attribute() == Decimal("75.00")

        txn = assignment.attribute_balance_to_trip(user)
        assert txn.liters == Decimal("75.00")

        # Idempotent: fully attributed now, nothing left to attribute.
        assert assignment.compute_carryover_liters_to_attribute() == Decimal("0.00")
        assert assignment.attribute_balance_to_trip(user) is None


def test_trip_fuel_liters_summary_reports_reconciliation_gap():
    tenant = make_tenant("t_summary_gap")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("sgp")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("200"))
        user = make_user("sgp_user", tenant)
        assignment.attribute_balance_to_trip(user)  # attributes 200L, ledger-only

        segment = make_checkpoint_segment("sgp", ratio="0.30")
        FuelConsumptionCheckpoint.objects.create(
            truck_assignment=assignment, fuel_checkpoint=segment,
            from_odometer_reading=Decimal("0"), to_odometer_reading=Decimal("100"),
        )  # consumes 30L, DOES affect the physical balance

        summary = assignment.get_trip_fuel_liters_summary()
        assert summary["total_issued_liters"] == Decimal("200.00")
        assert summary["consumed_liters"] == Decimal("30.00")
        assert summary["remaining_for_trip_liters"] == Decimal("170.00")
        # Physical balance is 200 (attribution) - 30 (consumption) = 170 -- matches, no gap.
        assert summary["truck_current_liters"] == Decimal("170.00")
        assert summary["tank_below_trip_total"] is False


def test_trip_fuel_summary_flags_gap_when_tank_is_short():
    tenant = make_tenant("t_summary_short")
    with schema_context(tenant.schema_name):
        vehicle, trip, assignment = make_scenario("sgs")
        TruckFuelBalance.objects.create(vehicle=vehicle, current_liters=Decimal("200"))
        user = make_user("sgs_user", tenant)
        assignment.attribute_balance_to_trip(user)

        # Consumption recorded on the ledger from something else entirely
        # (e.g. off-checkpoint), draining the tank without a matching
        # checkpoint -- summary should notice the tank is short.
        TruckFuelTransaction.objects.create(
            vehicle=vehicle, transaction_type="consumption", liters=Decimal("50"),
        )

        summary = assignment.get_trip_fuel_liters_summary()
        assert summary["remaining_for_trip_liters"] == Decimal("200.00")  # no checkpoint consumption recorded
        assert summary["truck_current_liters"] == Decimal("150.00")
        assert summary["tank_below_trip_total"] is True
        assert summary["reconciliation_gap_liters"] == Decimal("50.00")


# -- Trip fuel checkpoint plan (simple CRUD) -------------------------------

def test_trip_fuel_checkpoint_plan_orders_by_sequence():
    tenant = make_tenant("t_plan")
    with schema_context(tenant.schema_name):
        _, trip, _ = make_scenario("pln")
        seg_a = make_checkpoint_segment("pln1")
        seg_b = make_checkpoint_segment("pln2")
        TripFuelCheckpoint.objects.create(trip=trip, fuel_checkpoint=seg_b, sequence=2)
        TripFuelCheckpoint.objects.create(trip=trip, fuel_checkpoint=seg_a, sequence=1)

        ordered = list(TripFuelCheckpoint.objects.filter(trip=trip).values_list("sequence", flat=True))
        assert ordered == [1, 2]


# -- cross-tenant isolation -------------------------------------------------

def test_checkpoint_models_isolated_across_tenants():
    tenant_a = make_tenant("t_cp_iso_a")
    tenant_b = make_tenant("t_cp_iso_b")
    with schema_context(tenant_a.schema_name):
        make_checkpoint_segment("isoA")
        assert FuelCheckpointCity.objects.count() == 2
        assert FuelCheckpoint.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert FuelCheckpointCity.objects.count() == 0
        assert FuelCheckpoint.objects.count() == 0

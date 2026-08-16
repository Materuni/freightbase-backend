"""Trip lifecycle state machine — the single choke point for every
Trip.trip_status / TruckAssignment.assignment_status change and the
vehicle/driver availability cascade that goes with it.

Ported from Thosmamis's TripStartView/TripDeliverView/TripReturnView/
TripCompleteView/TripCancelView + signals.py, with exhaustive allow-list
guards instead of Thosmamis's deny-list guards -- see
docs/gap-closure/modules/04-fleet-transportation/design.md §2 for why (a
real latent gap was found in Thosmamis's own guard logic during
re-verification, not carried over).

Fuel checkpoint integration (carryover attribution on start, the fuel
completion gate on complete) is now built -- Module 6 Phase D's checkpoint
half, chunk 2 of 3. See docs/gap-closure/modules/06-fuel-management/rules.md.
"""
from django.db import models
from django.utils import timezone

from apps.transportation.models import TruckAssignment


def _vehicle_still_active(vehicle, exclude_pk):
    if not vehicle:
        return False
    return TruckAssignment.objects.filter(
        assignment_status__in=TruckAssignment.ACTIVE_STATUSES,
    ).exclude(pk=exclude_pk).filter(
        models.Q(vehicle=vehicle) | models.Q(trailer=vehicle),
    ).exists()


def _apply_vehicle_status(vehicle, assignment, target):
    """Set or release one vehicle/trailer based on assignment status."""
    if not vehicle:
        return

    if target:
        if vehicle.operational_status != target:
            vehicle.operational_status = target
            vehicle.save(update_fields=["operational_status", "updated_at"])
        return

    if not _vehicle_still_active(vehicle, assignment.pk) and vehicle.operational_status in ("assigned", "on_trip"):
        vehicle.operational_status = "available"
        vehicle.save(update_fields=["operational_status", "updated_at"])


def sync_vehicle_and_driver_status(assignment):
    """Cascade one assignment's status onto its horse, optional trailer, and driver."""
    vehicle = assignment.vehicle
    trailer = assignment.trailer
    driver = assignment.driver

    if assignment.assignment_status == "assigned":
        target = "assigned"
    elif assignment.assignment_status in ("in_transit", "delivered"):
        target = "on_trip"
    else:
        target = None

    _apply_vehicle_status(vehicle, assignment, target)
    _apply_vehicle_status(trailer, assignment, target)

    if target:
        if driver.driver_status != target:
            driver.driver_status = target
            driver.save(update_fields=["driver_status", "updated_at"])
        return

    driver_still_active = TruckAssignment.objects.filter(
        driver=driver, assignment_status__in=TruckAssignment.ACTIVE_STATUSES,
    ).exclude(pk=assignment.pk).exists()
    if not driver_still_active and driver.driver_status in ("assigned", "on_trip"):
        driver.driver_status = "available"
        driver.save(update_fields=["driver_status", "updated_at"])


def create_assignment(trip, vehicle, driver, quotation_amount=0, trailer=None, **extra):
    if not vehicle.is_available_for_trip():
        raise ValueError(f"Vehicle {vehicle} is not available for a new trip assignment.")
    if not driver.is_available_for_trip():
        raise ValueError(f"Driver {driver} is not available for a new trip assignment.")
    if trailer:
        if trailer.vehicle_type != "trailer":
            raise ValueError(f"Vehicle {trailer} is not a trailer.")
        if not trailer.is_available_for_trip():
            raise ValueError(f"Trailer {trailer} is not available for a new trip assignment.")

    allowed = {
        "cargo_type", "cargo_weight", "rate_per_tonne", "cargo_description",
        "container_type", "container_number", "special_instructions",
    }
    fields = {k: v for k, v in extra.items() if k in allowed}

    assignment = TruckAssignment.objects.create(
        trip=trip, vehicle=vehicle, driver=driver, trailer=trailer,
        quotation_amount=quotation_amount, **fields,
    )
    sync_vehicle_and_driver_status(assignment)
    return assignment


def _transition_assignments(trip, *, from_statuses, new_status, timestamp_field=None):
    assignments = trip.truck_assignments.filter(assignment_status__in=from_statuses).select_related("vehicle", "driver")
    for assignment in assignments:
        assignment.assignment_status = new_status
        update_fields = ["assignment_status", "updated_at"]
        if timestamp_field:
            setattr(assignment, timestamp_field, timezone.now())
            update_fields.append(timestamp_field)
        assignment.save(update_fields=update_fields)
        sync_vehicle_and_driver_status(assignment)


def start_trip(trip, user=None):
    if trip.trip_status != "planned":
        raise ValueError(f"Cannot start a trip from status '{trip.trip_status}'.")
    if not trip.truck_assignments.exists():
        raise ValueError("Cannot start a trip without at least one truck assignment.")

    trip.trip_status = "in_transit"
    trip.save(update_fields=["trip_status", "updated_at"])

    # Fuel checkpoint integration: attribute each assignment's carried-over
    # truck fuel balance to this trip (ledger-only, does not move the
    # physical tank balance). Matches Thosmamis's TripStartView calling
    # assignment.attribute_balance_to_trip() for every assignment right
    # after this status change.
    if user is not None:
        for assignment in trip.truck_assignments.all():
            assignment.attribute_balance_to_trip(user)

    _transition_assignments(
        trip, from_statuses=("assigned",),
        new_status="in_transit", timestamp_field="departure_time",
    )
    return trip


def deliver_trip(trip):
    if trip.trip_status != "in_transit":
        raise ValueError(f"Cannot mark trip as delivered from status '{trip.trip_status}'.")

    trip.trip_status = "delivered"
    trip.save(update_fields=["trip_status", "updated_at"])

    _transition_assignments(
        trip, from_statuses=("assigned", "in_transit"),
        new_status="delivered", timestamp_field="arrival_time",
    )
    return trip


def mark_returning(trip):
    if trip.trip_status != "delivered":
        raise ValueError(f"Cannot mark trip as returning from status '{trip.trip_status}'.")

    trip.trip_status = "returning"
    trip.save(update_fields=["trip_status", "updated_at"])

    # Return leg reuses "in_transit" for the assignment status, same as
    # Thosmamis -- the vehicle/driver stay mapped to "on_trip" either way.
    _transition_assignments(
        trip, from_statuses=("assigned", "delivered"),
        new_status="in_transit",
    )
    return trip


def complete_trip(trip, *, user=None, force_complete=False, override_reason=""):
    if trip.trip_status not in ("delivered", "returning"):
        raise ValueError(f"Cannot complete trip from status '{trip.trip_status}'.")

    # Fuel completion gate: blocks completion unless every fuel checkpoint
    # on the trip is closed out (to_odometer_reading filled in) and every
    # truck with fuel attributed to this trip has some consumption
    # recorded -- unless force_complete=True with a required override_reason,
    # which gets appended to trip.special_instructions. Matches Thosmamis's
    # TripCompleteView gate.
    from apps.fuel.models import FuelConsumptionCheckpoint

    blockers = []
    open_count = FuelConsumptionCheckpoint.objects.filter(
        truck_assignment__trip=trip, to_odometer_reading__isnull=True,
    ).count()
    if open_count:
        blockers.append(f"{open_count} fuel checkpoint(s) are missing the to-odometer reading.")

    for assignment in trip.truck_assignments.exclude(assignment_status="cancelled"):
        summary = assignment.get_trip_fuel_liters_summary()
        if summary["total_issued_liters"] > 0 and summary["consumed_liters"] == 0:
            blockers.append(
                f"{assignment.vehicle.plate_number} has {summary['total_issued_liters']}L attributed to this trip "
                f"but no consumption recorded."
            )

    if blockers and not force_complete:
        raise ValueError(
            "Trip cannot be completed until fuel records are finished: " + " ".join(blockers)
            + " Resend with force_complete=true and an override_reason to override."
        )
    if blockers and force_complete:
        if not override_reason:
            raise ValueError("override_reason is required when using force_complete.")
        by = user.get_full_name() if user and hasattr(user, "get_full_name") and user.get_full_name() else (getattr(user, "username", "unknown") if user else "unknown")
        note = f"FUEL GATE OVERRIDE by {by}: {override_reason}"
        trip.special_instructions = f"{trip.special_instructions}\n\n{note}".strip() if trip.special_instructions else note
        trip.save(update_fields=["special_instructions", "updated_at"])

    trip.trip_status = "completed"
    trip.save(update_fields=["trip_status", "updated_at"])

    _transition_assignments(
        trip, from_statuses=("assigned", "in_transit", "delivered"),
        new_status="released", timestamp_field="return_time",
    )
    return trip


def cancel_trip(trip, reason=""):
    if trip.trip_status in ("completed", "cancelled"):
        raise ValueError(f"Cannot cancel a trip that is already '{trip.trip_status}'.")

    trip.trip_status = "cancelled"
    if reason:
        trip.cancellation_reason = reason
    trip.save(update_fields=["trip_status", "cancellation_reason", "updated_at"])

    _transition_assignments(
        trip, from_statuses=("assigned", "in_transit", "delivered"),
        new_status="cancelled",
    )
    return trip

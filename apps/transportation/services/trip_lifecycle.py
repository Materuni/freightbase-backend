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
completion gate on complete) is a documented but unbuilt coupling point with
Module 6 -- see architecture.md §4. The insertion points are marked below.
"""
from django.utils import timezone

from apps.transportation.models import TruckAssignment


def sync_vehicle_and_driver_status(assignment):
    """Cascade one assignment's status onto its vehicle/driver. Mirrors
    Thosmamis's post_save signal, including the "does this vehicle/driver
    have another active assignment" check before reverting to available."""
    vehicle = assignment.vehicle
    driver = assignment.driver

    if assignment.assignment_status == "assigned":
        target = "assigned"
    elif assignment.assignment_status in ("in_transit", "delivered"):
        target = "on_trip"
    else:  # returned, released, cancelled
        target = None

    if target:
        if vehicle.operational_status != target:
            vehicle.operational_status = target
            vehicle.save(update_fields=["operational_status", "updated_at"])
        if driver.driver_status != target:
            driver.driver_status = target
            driver.save(update_fields=["driver_status", "updated_at"])
        return

    vehicle_still_active = TruckAssignment.objects.filter(
        vehicle=vehicle, assignment_status__in=TruckAssignment.ACTIVE_STATUSES,
    ).exclude(pk=assignment.pk).exists()
    if not vehicle_still_active and vehicle.operational_status in ("assigned", "on_trip"):
        vehicle.operational_status = "available"
        vehicle.save(update_fields=["operational_status", "updated_at"])

    driver_still_active = TruckAssignment.objects.filter(
        driver=driver, assignment_status__in=TruckAssignment.ACTIVE_STATUSES,
    ).exclude(pk=assignment.pk).exists()
    if not driver_still_active and driver.driver_status in ("assigned", "on_trip"):
        driver.driver_status = "available"
        driver.save(update_fields=["driver_status", "updated_at"])


def create_assignment(trip, vehicle, driver, quotation_amount=0):
    if not vehicle.is_available_for_trip():
        raise ValueError(f"Vehicle {vehicle} is not available for a new trip assignment.")
    if not driver.is_available_for_trip():
        raise ValueError(f"Driver {driver} is not available for a new trip assignment.")

    assignment = TruckAssignment.objects.create(
        trip=trip, vehicle=vehicle, driver=driver, quotation_amount=quotation_amount,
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

    # Coupling point with Module 6: Thosmamis attributes each assignment's
    # carried-over fuel balance to the trip here (ledger-only). Not built --
    # see architecture.md §4.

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


def complete_trip(trip):
    if trip.trip_status not in ("delivered", "returning"):
        raise ValueError(f"Cannot complete trip from status '{trip.trip_status}'.")

    # Coupling point with Module 6: Thosmamis blocks completion here unless
    # every fuel checkpoint on the trip is closed out and every truck with
    # attributed fuel has consumption recorded (force_complete override with
    # a required reason). Not built -- see architecture.md §4.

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

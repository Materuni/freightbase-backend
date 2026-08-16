"""Module 4 / Phase A -- trip lifecycle state machine + truck assignment cascade."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.fleet.models import Driver, Vehicle
from apps.transportation.models import Trip, TruckAssignment
from apps.transportation.services import trip_lifecycle
from apps.transportation.views.trips import TripViewSet, TruckAssignmentViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_trip(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    defaults = dict(reference=f"TRP-{Trip.objects.count() + 1}", client=client, origin="Dar", destination="Lusaka")
    defaults.update(kwargs)
    return Trip.objects.create(**defaults)


def make_vehicle(**kwargs):
    defaults = dict(name="Truck 1", plate_number=f"T{Vehicle.objects.count() + 1:04d}", vehicle_type="truck")
    defaults.update(kwargs)
    return Vehicle.objects.create(**defaults)


def make_driver(**kwargs):
    defaults = dict(full_name="Test Driver")
    defaults.update(kwargs)
    return Driver.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- Transition guards -------------------------------------------------------

def test_start_requires_planned_status():
    tenant = make_tenant("t_trip_start_guard")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="in_transit")
        with pytest.raises(ValueError, match="Cannot start"):
            trip_lifecycle.start_trip(trip)


def test_start_rejects_delivered_trip():
    """Regression guard for the latent gap found in Thosmamis's own TripStartView
    (it only denies IN_PROGRESS/CANCELLED/COMPLETED, not DELIVERED/RETURNING) --
    see design.md §2. Freightbase's allow-list must reject this too."""
    tenant = make_tenant("t_trip_start_delivered")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="delivered")
        with pytest.raises(ValueError):
            trip_lifecycle.start_trip(trip)


def test_start_requires_at_least_one_assignment():
    tenant = make_tenant("t_trip_start_empty")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="planned")
        with pytest.raises(ValueError, match="without at least one truck assignment"):
            trip_lifecycle.start_trip(trip)


def test_deliver_requires_in_transit():
    tenant = make_tenant("t_trip_deliver_guard")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="planned")
        with pytest.raises(ValueError):
            trip_lifecycle.deliver_trip(trip)


def test_return_requires_delivered():
    tenant = make_tenant("t_trip_return_guard")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="in_transit")
        with pytest.raises(ValueError):
            trip_lifecycle.mark_returning(trip)


def test_complete_requires_delivered_or_returning():
    tenant = make_tenant("t_trip_complete_guard")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="in_transit")
        with pytest.raises(ValueError):
            trip_lifecycle.complete_trip(trip)


def test_cancel_rejected_when_completed_or_cancelled():
    tenant = make_tenant("t_trip_cancel_guard")
    with schema_context(tenant.schema_name):
        completed = make_trip(reference="TRP-A", trip_status="completed")
        cancelled = make_trip(reference="TRP-B", trip_status="cancelled")
        with pytest.raises(ValueError):
            trip_lifecycle.cancel_trip(completed)
        with pytest.raises(ValueError):
            trip_lifecycle.cancel_trip(cancelled)


# -- Happy path + cascade -----------------------------------------------------

def test_full_lifecycle_cascades_vehicle_and_driver_status():
    tenant = make_tenant("t_trip_lifecycle")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        driver = make_driver()
        trip = make_trip(trip_status="planned")
        assignment = trip_lifecycle.create_assignment(trip, vehicle, driver, quotation_amount=500)

        vehicle.refresh_from_db(); driver.refresh_from_db()
        assert vehicle.operational_status == "assigned"
        assert driver.driver_status == "assigned"

        trip_lifecycle.start_trip(trip)
        assignment.refresh_from_db(); vehicle.refresh_from_db(); driver.refresh_from_db()
        assert trip.trip_status == "in_transit"
        assert assignment.assignment_status == "in_transit"
        assert assignment.departure_time is not None
        assert vehicle.operational_status == "on_trip"
        assert driver.driver_status == "on_trip"

        trip_lifecycle.deliver_trip(trip)
        assignment.refresh_from_db()
        assert trip.trip_status == "delivered"
        assert assignment.assignment_status == "delivered"
        assert assignment.arrival_time is not None

        trip_lifecycle.mark_returning(trip)
        assignment.refresh_from_db()
        assert trip.trip_status == "returning"
        assert assignment.assignment_status == "in_transit"

        trip_lifecycle.complete_trip(trip)
        assignment.refresh_from_db(); vehicle.refresh_from_db(); driver.refresh_from_db()
        assert trip.trip_status == "completed"
        assert assignment.assignment_status == "released"
        assert assignment.return_time is not None
        assert vehicle.operational_status == "available"
        assert driver.driver_status == "available"


def test_cancel_releases_vehicle_and_driver():
    tenant = make_tenant("t_trip_cancel_release")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        driver = make_driver()
        trip = make_trip(trip_status="planned")
        assignment = trip_lifecycle.create_assignment(trip, vehicle, driver)
        trip_lifecycle.start_trip(trip)

        trip_lifecycle.cancel_trip(trip, reason="client cancelled")
        trip.refresh_from_db(); assignment.refresh_from_db(); vehicle.refresh_from_db(); driver.refresh_from_db()
        assert trip.trip_status == "cancelled"
        assert trip.cancellation_reason == "client cancelled"
        assert assignment.assignment_status == "cancelled"
        assert vehicle.operational_status == "available"
        assert driver.driver_status == "available"


def test_vehicle_stays_reserved_while_another_active_assignment_exists():
    """The "other active assignment" cascade-skip check, mirroring Thosmamis's
    signal: a vehicle/driver only reverts to available once ALL of its active
    assignments clear, not just the one being cancelled."""
    tenant = make_tenant("t_trip_shared_vehicle")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        driver1 = make_driver(full_name="Driver One")
        driver2 = make_driver(full_name="Driver Two")
        trip1 = make_trip(reference="TRP-SHARE-1", trip_status="planned")
        trip2 = make_trip(reference="TRP-SHARE-2", trip_status="planned")

        assignment1 = TruckAssignment.objects.create(trip=trip1, vehicle=vehicle, driver=driver1)
        trip_lifecycle.sync_vehicle_and_driver_status(assignment1)
        assignment2 = TruckAssignment.objects.create(trip=trip2, vehicle=vehicle, driver=driver2)
        trip_lifecycle.sync_vehicle_and_driver_status(assignment2)

        # Cancel the first assignment directly (bypassing the create-time
        # availability check, which would otherwise block this setup).
        assignment1.assignment_status = "cancelled"
        assignment1.save(update_fields=["assignment_status", "updated_at"])
        trip_lifecycle.sync_vehicle_and_driver_status(assignment1)

        vehicle.refresh_from_db()
        assert vehicle.operational_status == "assigned"  # still held by assignment2

        assignment2.assignment_status = "cancelled"
        assignment2.save(update_fields=["assignment_status", "updated_at"])
        trip_lifecycle.sync_vehicle_and_driver_status(assignment2)

        vehicle.refresh_from_db()
        assert vehicle.operational_status == "available"


# -- TruckAssignment creation validation --------------------------------------

def test_create_assignment_rejects_unavailable_vehicle():
    tenant = make_tenant("t_assignment_unavailable")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle(operational_status="maintenance")
        driver = make_driver()
        trip = make_trip(trip_status="planned")
        with pytest.raises(ValueError, match="not available"):
            trip_lifecycle.create_assignment(trip, vehicle, driver)


# -- API layer -----------------------------------------------------------------

def test_trip_status_not_writable_via_patch():
    tenant = make_tenant("t_trip_status_readonly")
    staff = make_user("trip_readonly_staff", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="planned")
        resp = call(TripViewSet, {"patch": "partial_update"}, staff, tenant, pk=trip.id, data={"trip_status": "completed"})
        assert resp.status_code == 200
        trip.refresh_from_db()
        assert trip.trip_status == "planned"  # ignored, not applied


def test_start_action_via_api():
    tenant = make_tenant("t_trip_start_api")
    staff = make_user("trip_start_api_staff", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        driver = make_driver()
        trip = make_trip(trip_status="planned")
        TruckAssignment.objects.create(trip=trip, vehicle=vehicle, driver=driver)

        resp = call(TripViewSet, {"post": "start"}, staff, tenant, pk=trip.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["trip_status"] == "in_transit"


def test_start_action_via_api_rejects_invalid_transition():
    tenant = make_tenant("t_trip_start_api_invalid")
    staff = make_user("trip_start_api_invalid_staff", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="planned")  # no assignments
        resp = call(TripViewSet, {"post": "start"}, staff, tenant, pk=trip.id)
        assert resp.status_code == 400


def test_cancel_action_denied_for_regular_staff():
    tenant = make_tenant("t_trip_cancel_denied")
    staff = make_user("trip_cancel_denied_staff", tenant)
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="planned")
        resp = call(TripViewSet, {"post": "cancel"}, staff, tenant, pk=trip.id)
        assert resp.status_code == 403


def test_cancel_action_allowed_for_owner():
    tenant = make_tenant("t_trip_cancel_owner")
    owner = make_user("trip_cancel_owner", tenant, role="owner")
    with schema_context(tenant.schema_name):
        trip = make_trip(trip_status="planned")
        resp = call(TripViewSet, {"post": "cancel"}, owner, tenant, pk=trip.id, data={"reason": "test"})
        assert resp.status_code == 200
        assert resp.data["trip_status"] == "cancelled"


def test_truck_assignment_create_via_api():
    tenant = make_tenant("t_assignment_api")
    staff = make_user("assignment_api_staff", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        driver = make_driver()
        trip = make_trip(trip_status="planned")
        resp = call(
            TruckAssignmentViewSet, {"post": "create"}, staff, tenant,
            data={"trip": str(trip.id), "vehicle": str(vehicle.id), "driver": str(driver.id), "quotation_amount": "100.00"},
        )
        assert resp.status_code == 201, resp.data
        vehicle.refresh_from_db()
        assert vehicle.operational_status == "assigned"


# -- Cross-tenant isolation ----------------------------------------------------

def test_truck_assignment_isolated_across_tenants():
    tenant_a = make_tenant("t_assignment_iso_a")
    tenant_b = make_tenant("t_assignment_iso_b")
    with schema_context(tenant_a.schema_name):
        vehicle_a = make_vehicle(plate_number="SHARED-PLATE")
        driver_a = make_driver()
        trip_a = make_trip(reference="TRP-ISO", trip_status="planned")
        TruckAssignment.objects.create(trip=trip_a, vehicle=vehicle_a, driver=driver_a)
        assert TruckAssignment.objects.count() == 1

    with schema_context(tenant_b.schema_name):
        assert TruckAssignment.objects.count() == 0
        # Same plate number, different tenant schema -- must not collide.
        vehicle_b = make_vehicle(plate_number="SHARED-PLATE")
        driver_b = make_driver()
        trip_b = make_trip(reference="TRP-ISO", trip_status="planned")
        TruckAssignment.objects.create(trip=trip_b, vehicle=vehicle_b, driver=driver_b)
        assert TruckAssignment.objects.count() == 1

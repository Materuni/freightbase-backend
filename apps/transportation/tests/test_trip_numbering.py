"""Trip numbers: number within the year, shown as 001/2026."""
import datetime
import threading
import uuid

from django.apps import apps as django_apps
from django.db import IntegrityError, connections, transaction
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.sequences.services import current_year, set_next
from apps.tenants.models import Tenant
from apps.transportation.models import Trip
from apps.transportation.models.trip import TRIP_SEQUENCE_KEY
from apps.transportation.views.trips import TripViewSet

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return Tenant.objects.create(schema_name=name, name=name)


def make_trip(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    defaults = dict(client=client, origin="Dar", destination="Lusaka")
    defaults.update(kwargs)
    return Trip.objects.create(**defaults)


def test_trips_are_numbered_in_order_within_the_year():
    tenant = make_tenant("t_trip_no_order")
    with schema_context(tenant.schema_name):
        year = current_year()
        t1, t2 = make_trip(), make_trip()
        assert (t1.trip_number, t1.trip_year, t1.reference) == (1, year, f"001/{year}")
        assert t2.reference == f"002/{year}"
        assert str(t2).startswith(f"002/{year} ")


def test_the_year_is_the_departure_year():
    tenant = make_tenant("t_trip_no_year")
    with schema_context(tenant.schema_name):
        this_year = make_trip()
        next_year = make_trip(departure_date=datetime.date(current_year() + 1, 1, 3))
        assert this_year.trip_number == 1
        assert next_year.reference == f"001/{current_year() + 1}"


def test_numbers_pass_999_and_a_deleted_trip_keeps_its_number():
    """"TR2026999" was the last reference the old allocator could pass: it
    found the highest by sorting text, where TR2026999 comes after
    TR20261000. It also looked only at trips not deleted."""
    tenant = make_tenant("t_trip_no_rollover")
    with schema_context(tenant.schema_name):
        year = current_year()
        set_next(TRIP_SEQUENCE_KEY, year, 999)
        a, b = make_trip(), make_trip()
        assert [a.reference, b.reference] == [f"999/{year}", f"1000/{year}"]
        b.soft_delete()
        assert make_trip().reference == f"1001/{year}"


def test_the_number_does_not_change_on_update_and_is_read_only_in_the_api():
    tenant = make_tenant("t_trip_no_readonly")
    user = User.objects.create_user(username=f"u{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")
    with schema_context(tenant.schema_name):
        trip = make_trip()
        req = APIRequestFactory().patch(
            "/", {"reference": "777/1999", "trip_number": 777, "trip_year": 1999, "origin": "Tanga"}, format="json",
        )
        req.tenant = tenant
        force_authenticate(req, user=user)
        resp = TripViewSet.as_view({"patch": "partial_update"})(req, pk=str(trip.id))
        assert resp.status_code == 200, resp.data
        trip.refresh_from_db()
        assert trip.origin == "Tanga"
        assert (trip.trip_number, trip.trip_year, trip.reference) == (1, current_year(), f"001/{current_year()}")
        assert resp.data["trip_number"] == 1


def test_an_imported_number_is_kept_and_a_duplicate_is_refused():
    tenant = make_tenant("t_trip_no_import")
    with schema_context(tenant.schema_name):
        old = make_trip(trip_number=88, trip_year=2025)
        assert old.reference == "088/2025"
        assert make_trip(trip_year=2025).trip_number == 89
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                make_trip(trip_number=88, trip_year=2025)


def test_search_finds_a_trip_by_its_number():
    tenant = make_tenant("t_trip_no_search")
    user = User.objects.create_user(username=f"u{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role="staff", status="active")
    with schema_context(tenant.schema_name):
        year = current_year()
        make_trip()
        wanted = make_trip()
        req = APIRequestFactory().get("/", {"search": f"002/{year}"})
        req.tenant = tenant
        force_authenticate(req, user=user)
        resp = TripViewSet.as_view({"get": "list"})(req)
        rows = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        assert [r["id"] for r in rows] == [str(wanted.id)]


def test_tenants_number_their_own_trips():
    tenant_a = make_tenant("t_trip_no_a")
    tenant_b = make_tenant("t_trip_no_b")
    with schema_context(tenant_a.schema_name):
        make_trip()
        assert make_trip().trip_number == 2
    with schema_context(tenant_b.schema_name):
        assert make_trip().trip_number == 1


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_trips_created_at_the_same_moment_get_different_numbers():
    tenant = make_tenant("t_trip_no_race")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")
    numbers = []
    lock = threading.Lock()
    barrier = threading.Barrier(4)

    def worker():
        barrier.wait()
        try:
            with schema_context(tenant.schema_name):
                for _ in range(3):
                    trip = make_trip(client=client)
                    with lock:
                        numbers.append(trip.trip_number)
        finally:
            connections.close_all()

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(numbers) == list(range(1, 13))


# -- the list's Trucks column ----------------------------------------------

def test_list_gives_each_trips_trucks_without_a_query_per_trip():
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.fleet.models import Driver, Vehicle
    from apps.transportation.models import TruckAssignment

    tenant = make_tenant("t_trip_trucks")
    user = User.objects.create_user(username=f"u{uuid.uuid4().hex[:6]}", email=f"{uuid.uuid4().hex[:6]}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role="staff", status="active")

    def listing():
        req = APIRequestFactory().get("/")
        req.tenant = tenant
        force_authenticate(req, user=user)
        with CaptureQueriesContext(connection) as queries:
            resp = TripViewSet.as_view({"get": "list"})(req)
            rows = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        return {r["id"]: r for r in rows}, len(queries)

    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")
        driver = Driver.objects.create(full_name="Test Driver")

        def truck(plate):
            return Vehicle.objects.create(name=plate, plate_number=plate, vehicle_type="truck")

        two = make_trip(client=client)
        TruckAssignment.objects.create(trip=two, vehicle=truck("T 111 AAA"), driver=driver)
        TruckAssignment.objects.create(trip=two, vehicle=truck("T 222 BBB"), driver=driver)
        TruckAssignment.objects.create(trip=two, vehicle=truck("T 999 ZZZ"), driver=driver, assignment_status="cancelled")
        none = make_trip(client=client)

        rows, few = listing()
        assert rows[str(two.id)]["truck_count"] == 2
        assert rows[str(two.id)]["truck_names"] == ["T 111 AAA", "T 222 BBB"]
        assert rows[str(none.id)]["truck_count"] == 0 and rows[str(none.id)]["truck_names"] == []

        for n in range(6):
            extra = make_trip(client=client)
            TruckAssignment.objects.create(trip=extra, vehicle=truck(f"T 30{n} CCC"), driver=driver)
        _, many = listing()
        assert many == few      # eight trips cost the same queries as two

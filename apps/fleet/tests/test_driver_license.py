"""Module 4 / Phase C -- driver license depth.

Confirmed live in thosmamis_backend's apps/accounts/models/user.py (drivers
are User rows there): driver_license_number/issued_date/expiry_date,
is_driver_license_valid(), days_until_license_expiry(),
get_driver_license_status() -- a real, working feature, directly
contradicting an earlier, wrong-repo pass at this phase that concluded
Thosmamis has no license-tracking concept at all. See rules.md.

Also confirmed: Thosmamis's own User.is_available_for_trip() has license
validation explicitly commented out ("disabled for now") -- ported as-is,
not wired into Driver.is_available_for_trip() here either."""
from datetime import date, timedelta

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.fleet.models import Driver
from apps.fleet.views.drivers import DriverViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def call(view_cls, method_map, user, tenant, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req)


def test_license_valid_when_not_expired():
    tenant = make_tenant("t_driver_license_valid")
    with schema_context(tenant.schema_name):
        driver = Driver.objects.create(
            full_name="Juma Ali", license_number="DL12345",
            license_expiry_date=date.today() + timedelta(days=100),
        )
        assert driver.is_driver_license_valid() is True
        assert driver.days_until_license_expiry() == 100


def test_license_invalid_when_expired():
    tenant = make_tenant("t_driver_license_expired")
    with schema_context(tenant.schema_name):
        driver = Driver.objects.create(
            full_name="Neema Said", license_number="DL54321",
            license_expiry_date=date.today() - timedelta(days=5),
        )
        assert driver.is_driver_license_valid() is False
        assert driver.days_until_license_expiry() == -5


def test_license_invalid_when_no_expiry_date_set():
    tenant = make_tenant("t_driver_license_none")
    with schema_context(tenant.schema_name):
        driver = Driver.objects.create(full_name="No License Driver")
        assert driver.is_driver_license_valid() is False
        assert driver.days_until_license_expiry() is None


def test_license_status_message_for_warning_window():
    tenant = make_tenant("t_driver_license_warning")
    with schema_context(tenant.schema_name):
        driver = Driver.objects.create(
            full_name="Baraka John", license_number="DL99999",
            license_expiry_date=date.today() + timedelta(days=10),
        )
        status = driver.get_driver_license_status()
        assert status["has_license"] is True
        assert status["is_valid"] is True
        assert "WARNING" in status["message"]


def test_availability_does_not_check_license_validity():
    """Matches Thosmamis's own live User.is_available_for_trip() exactly --
    license validation is explicitly disabled there too, not a Freightbase
    gap."""
    tenant = make_tenant("t_driver_availability_no_license_check")
    with schema_context(tenant.schema_name):
        driver = Driver.objects.create(
            full_name="Expired License Driver", license_number="DLEXPIRED",
            license_expiry_date=date.today() - timedelta(days=30),
            driver_status="available",
        )
        assert driver.is_driver_license_valid() is False
        assert driver.is_available_for_trip() is True  # still available despite expired license


def test_license_expiring_endpoint_lists_only_expiring_or_expired():
    tenant = make_tenant("t_driver_license_expiring_endpoint")
    staff = make_user("driver_license_staff", tenant)
    with schema_context(tenant.schema_name):
        expiring = Driver.objects.create(full_name="Expiring Soon", license_expiry_date=date.today() + timedelta(days=5))
        Driver.objects.create(full_name="Not Expiring", license_expiry_date=date.today() + timedelta(days=200))
        Driver.objects.create(full_name="No License At All")

        resp = call(DriverViewSet, {"get": "license_expiring"}, staff, tenant)
        assert resp.status_code == 200
        names = [d["full_name"] for d in resp.data]
        assert names == ["Expiring Soon"]


def test_driver_serializer_exposes_license_status():
    tenant = make_tenant("t_driver_license_serializer")
    staff = make_user("driver_license_serializer_staff", tenant)
    with schema_context(tenant.schema_name):
        Driver.objects.create(full_name="Fatuma Musa", license_number="DL77777", license_expiry_date=date.today() + timedelta(days=200))
        resp = call(DriverViewSet, {"get": "list"}, staff, tenant)
        assert resp.status_code == 200
        assert resp.data["results"][0]["license_status"]["has_license"] is True

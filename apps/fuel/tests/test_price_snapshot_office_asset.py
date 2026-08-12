"""Module 6 / Phase D (small pieces) -- FuelPriceSnapshot and OfficeAsset:
simple, self-contained CRUD, plus FuelOrder.office_asset. The larger
structured-checkpoint half of Phase D is deliberately out of scope for
this pass -- see rules.md."""
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.fuel.models import FuelOrder, FuelPriceSnapshot, FuelProvider, OfficeAsset
from apps.fuel.views.office_asset import OfficeAssetViewSet
from apps.fuel.views.price_snapshot import FuelPriceSnapshotViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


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


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_create_office_asset():
    tenant = make_tenant("t_oa_create")
    staff = make_user("oa_staff1", tenant)
    with schema_context(tenant.schema_name):
        resp = call(OfficeAssetViewSet, {"post": "create"}, staff, tenant, data={
            "name": "Main Generator", "plate_or_identifier": "GEN-01", "asset_type": "generator",
        })
        assert resp.status_code == 201, resp.data
        assert OfficeAsset.objects.filter(name="Main Generator").exists()


def test_fuel_order_can_link_office_asset():
    tenant = make_tenant("t_oa_order")
    requester = make_user("oa_req1", tenant)
    with schema_context(tenant.schema_name):
        provider = make_provider()
        asset = OfficeAsset.objects.create(name="Office Car 1", plate_or_identifier="T111ABC", asset_type="vehicle")
        order = FuelOrder.objects.create(
            provider=provider, order_source="office", office_asset=asset, requested_by=requester,
            liters_requested=Decimal("20"), unit_price=Decimal("2500"),
        )
        assert order.office_asset == asset


def test_create_price_snapshot_and_filter_by_provider():
    tenant = make_tenant("t_ps_create")
    staff = make_user("ps_staff1", tenant)
    with schema_context(tenant.schema_name):
        provider = make_provider()
        resp = call(FuelPriceSnapshotViewSet, {"post": "create"}, staff, tenant, data={
            "provider": str(provider.id), "currency": "TZS", "price_per_liter": "2650.5000",
            "reference_document": "Quote-2026-08",
        })
        assert resp.status_code == 201, resp.data

        list_resp = call(FuelPriceSnapshotViewSet, {"get": "list"}, staff, tenant)
        assert list_resp.status_code == 200
        rows = list_resp.data["results"] if isinstance(list_resp.data, dict) and "results" in list_resp.data else list_resp.data
        assert len(rows) == 1
        assert rows[0]["provider_name"] == provider.name


def test_price_snapshot_rejects_non_positive_price():
    tenant = make_tenant("t_ps_invalid")
    staff = make_user("ps_staff2", tenant)
    with schema_context(tenant.schema_name):
        provider = make_provider()
        resp = call(FuelPriceSnapshotViewSet, {"post": "create"}, staff, tenant, data={
            "provider": str(provider.id), "currency": "TZS", "price_per_liter": "0",
        })
        assert resp.status_code == 400


def test_office_asset_and_price_snapshot_isolated_across_tenants():
    tenant_a = make_tenant("t_oa_iso_a")
    tenant_b = make_tenant("t_oa_iso_b")
    with schema_context(tenant_a.schema_name):
        OfficeAsset.objects.create(name="Car A", asset_type="vehicle")
        provider = make_provider()
        FuelPriceSnapshot.objects.create(provider=provider, price_per_liter=Decimal("2500"))
        assert OfficeAsset.objects.count() == 1
        assert FuelPriceSnapshot.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert OfficeAsset.objects.count() == 0
        assert FuelPriceSnapshot.objects.count() == 0

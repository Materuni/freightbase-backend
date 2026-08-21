"""Request categories — list is tenant-wide; writes are owner/admin/HOD only."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.cash.models import RequestCategory, ServiceProvider
from apps.cash.views import RequestCategoryViewSet, ServiceProviderViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def call(method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = RequestCategoryViewSet.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_staff_can_list_but_cannot_create_or_edit_categories():
    tenant = make_tenant("t_cat_staff")
    staff = make_user("cat_staff", tenant)
    finance = make_user("cat_finance", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        existing = RequestCategory.objects.create(name="Office supplies")

        listed = call({"get": "list"}, staff, tenant)
        assert listed.status_code == 200

        created = call({"post": "create"}, staff, tenant, data={"name": "Fuel"})
        assert created.status_code == 403
        assert not RequestCategory.objects.filter(name="Fuel").exists()

        patched = call(
            {"patch": "partial_update"}, staff, tenant, pk=existing.id,
            data={"name": "Office"},
        )
        assert patched.status_code == 403
        existing.refresh_from_db()
        assert existing.name == "Office supplies"

        finance_create = call({"post": "create"}, finance, tenant, data={"name": "Fuel"})
        assert finance_create.status_code == 403


def test_hod_owner_and_admin_can_create_and_edit_categories():
    tenant = make_tenant("t_cat_leaders")
    hod = make_user("cat_hod", tenant, archetype="hod")
    owner = make_user("cat_owner", tenant, role="owner")
    admin = make_user("cat_admin", tenant, role="admin")
    staff = make_user("cat_leaders_staff", tenant)
    with schema_context(tenant.schema_name):
        hod_create = call({"post": "create"}, hod, tenant, data={"name": "Fuel", "description": "Diesel"})
        assert hod_create.status_code == 201
        assert RequestCategory.objects.filter(name="Fuel").exists()

        owner_create = call({"post": "create"}, owner, tenant, data={"name": "Tolls"})
        assert owner_create.status_code == 201

        cat_id = owner_create.data["id"]
        admin_patch = call(
            {"patch": "partial_update"}, admin, tenant, pk=cat_id,
            data={"description": "Highway charges"},
        )
        assert admin_patch.status_code == 200
        assert admin_patch.data["description"] == "Highway charges"

        staff_delete = call({"delete": "destroy"}, staff, tenant, pk=cat_id)
        assert staff_delete.status_code == 403
        assert RequestCategory.objects.filter(id=cat_id).exists()

        hod_delete = call({"delete": "destroy"}, hod, tenant, pk=cat_id)
        assert hod_delete.status_code == 204
        assert not RequestCategory.objects.filter(id=cat_id).exists()


def call_providers(method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = ServiceProviderViewSet.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_staff_cannot_create_service_providers_hod_can():
    tenant = make_tenant("t_sp_perm")
    staff = make_user("sp_staff", tenant)
    hod = make_user("sp_hod", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        denied = call_providers({"post": "create"}, staff, tenant, data={"name": "Kibo Workshop"})
        assert denied.status_code == 403
        assert not ServiceProvider.objects.filter(name="Kibo Workshop").exists()

        created = call_providers({"post": "create"}, hod, tenant, data={"name": "Kibo Workshop"})
        assert created.status_code == 201
        assert ServiceProvider.objects.filter(name="Kibo Workshop").exists()

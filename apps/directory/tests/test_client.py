"""Module 2 / Phase A -- Client model depth + ClientPersonnel."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client, ClientPersonnel
from apps.directory.views.clients import ClientViewSet, ClientPersonnelViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- Client CRUD with extended fields --------------------------------------

def test_client_create_with_new_fields():
    tenant = make_tenant("t_client_create")
    staff = make_user("client_create_staff", tenant)
    with schema_context(tenant.schema_name):
        resp = call(
            ClientViewSet, {"post": "create"}, staff, tenant,
            data={
                "name": "Acme Logistics",
                "email": "ops@acme.example",
                "phone": "+255700000000",
                "tin_number": "TIN-1",
                "company_registration_number": "REG-1",
                "service_type": "both",
                "city": "Dar es Salaam",
                "country": "Tanzania",
                "physical_address": "123 Port Road",
                "postal_address": "P.O. Box 1",
                "preferred_payment_terms": "30 days",
                "preferred_cargo_types": "Container, Loose",
                "logistics_contact_name": "Jane Doe",
                "logistics_contact_phone": "+255700000001",
                "logistics_contact_email": "jane@acme.example",
                "import_license_number": "IL-1",
                "preferred_bonded_warehouse": "Warehouse A",
                "notes": "VIP client",
            },
        )
        assert resp.status_code == 201, resp.data
        client = Client.objects.get()
        assert client.company_registration_number == "REG-1"
        assert client.preferred_bonded_warehouse == "Warehouse A"
        assert client.logistics_contact_email == "jane@acme.example"
        assert client.notes == "VIP client"


def test_client_update_extended_fields():
    tenant = make_tenant("t_client_update")
    staff = make_user("client_update_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Beta Freight")
        resp = call(
            ClientViewSet, {"patch": "partial_update"}, staff, tenant, pk=client.id,
            data={"preferred_payment_terms": "COD", "import_license_number": "IL-9"},
        )
        assert resp.status_code == 200, resp.data
        client.refresh_from_db()
        assert client.preferred_payment_terms == "COD"
        assert client.import_license_number == "IL-9"


def test_client_patch_status_active_and_suspended():
    tenant = make_tenant("t_client_status_patch")
    staff = make_user("client_status_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Status Co")
        resp = call(
            ClientViewSet, {"patch": "partial_update"}, staff, tenant, pk=client.id,
            data={"status": "suspended"},
        )
        assert resp.status_code == 200, resp.data
        client.refresh_from_db()
        assert client.status == "suspended"

        resp = call(
            ClientViewSet, {"patch": "partial_update"}, staff, tenant, pk=client.id,
            data={"status": "active"},
        )
        assert resp.status_code == 200, resp.data
        client.refresh_from_db()
        assert client.status == "active"


def test_client_patch_cannot_set_deleted_status():
    tenant = make_tenant("t_client_status_deleted")
    staff = make_user("client_status_del_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Keep Alive Co")
        resp = call(
            ClientViewSet, {"patch": "partial_update"}, staff, tenant, pk=client.id,
            data={"status": "deleted"},
        )
        assert resp.status_code == 400
        client.refresh_from_db()
        assert client.status == "active"


def test_client_create_ignores_status_payload():
    tenant = make_tenant("t_client_create_status")
    staff = make_user("client_create_status_staff", tenant)
    with schema_context(tenant.schema_name):
        resp = call(
            ClientViewSet, {"post": "create"}, staff, tenant,
            data={"name": "New Active Co", "status": "suspended"},
        )
        assert resp.status_code == 201, resp.data
        client = Client.objects.get()
        assert client.status == "active"


def test_client_soft_delete_via_viewset():
    tenant = make_tenant("t_client_delete")
    staff = make_user("client_delete_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Gamma Cargo")
        resp = call(ClientViewSet, {"delete": "destroy"}, staff, tenant, pk=client.id)
        assert resp.status_code == 204
        client.refresh_from_db()
        assert client.status == "deleted"
        assert client.deleted_at is not None


def test_client_rows_isolated_across_tenants():
    tenant_a = make_tenant("t_client_iso_a")
    tenant_b = make_tenant("t_client_iso_b")
    with schema_context(tenant_a.schema_name):
        Client.objects.create(name="Shared Name Co", tin_number="TIN-SAME")
    with schema_context(tenant_b.schema_name):
        # Same name/TIN, different tenant schema -- must not collide.
        Client.objects.create(name="Shared Name Co", tin_number="TIN-SAME")
        assert Client.objects.count() == 1
    with schema_context(tenant_a.schema_name):
        assert Client.objects.count() == 1


# -- ClientPersonnel CRUD ----------------------------------------------------

def test_client_personnel_create_and_list_by_client():
    tenant = make_tenant("t_personnel_create")
    staff = make_user("personnel_create_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Delta Shipping")
        resp = call(
            ClientPersonnelViewSet, {"post": "create"}, staff, tenant,
            data={
                "client": str(client.id),
                "name": "John Smith",
                "title": "Logistics Manager",
                "phone": "+255700000010",
                "email": "john@delta.example",
                "contact_for_transportation": True,
                "is_primary_contact": True,
            },
        )
        assert resp.status_code == 201, resp.data
        personnel = ClientPersonnel.objects.get()
        assert personnel.client_id == client.id
        assert personnel.contact_for_transportation is True
        assert personnel.is_primary_contact is True
        assert personnel.get_contact_roles() == ["transportation"]


def test_client_personnel_unique_phone_per_client():
    tenant = make_tenant("t_personnel_unique")
    staff = make_user("personnel_unique_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Epsilon Traders")
        ClientPersonnel.objects.create(client=client, name="First Contact", phone="+255700000020")
        resp = call(
            ClientPersonnelViewSet, {"post": "create"}, staff, tenant,
            data={"client": str(client.id), "name": "Second Contact", "phone": "+255700000020"},
        )
        assert resp.status_code == 400
        assert ClientPersonnel.objects.count() == 1


def test_client_personnel_soft_delete_via_viewset():
    tenant = make_tenant("t_personnel_delete")
    staff = make_user("personnel_delete_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Zeta Movers")
        personnel = ClientPersonnel.objects.create(client=client, name="To Remove", phone="+255700000030")
        resp = call(ClientPersonnelViewSet, {"delete": "destroy"}, staff, tenant, pk=personnel.id)
        assert resp.status_code == 204
        personnel.refresh_from_db()
        assert personnel.status == "deleted"


def test_client_personnel_isolated_across_tenants():
    """The junction-like model itself, not just Client, must be tenant-scoped --
    same pattern/reasoning as Module 1's BranchAuthorization/DepartmentAssignment."""
    tenant_a = make_tenant("t_personnel_iso_a")
    tenant_b = make_tenant("t_personnel_iso_b")
    with schema_context(tenant_a.schema_name):
        client_a = Client.objects.create(name="Eta Logistics")
        ClientPersonnel.objects.create(client=client_a, name="Contact A", phone="+255700000040")
        assert ClientPersonnel.objects.count() == 1

    with schema_context(tenant_b.schema_name):
        assert ClientPersonnel.objects.count() == 0
        client_b = Client.objects.create(name="Eta Logistics")
        # Same phone number as tenant A's contact, different tenant schema -- must not collide.
        ClientPersonnel.objects.create(client=client_b, name="Contact A", phone="+255700000040")
        assert ClientPersonnel.objects.count() == 1

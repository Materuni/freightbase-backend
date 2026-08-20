"""Module 3 / Phase C -- clearance file type catalog (ClearanceFileType,
ClearanceSubFileType), replacing the old fixed file_type choices field.

Confirmed live in thosmamis_backend's apps/clearance/models/clearance_file.py
-- both models are real, not hypothetical. ClearanceFileType there also
carries skip_operations_stage/direct_to_finance_from_declaration routing
booleans (real, seeded True for its Exbond/Reexport types) -- not ported as
literal fields here; see rules.md for why Freightbase's existing dynamic
ClearanceWorkflowType/ClearanceStage stage engine already expresses the same
routing without them."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.clearance.models import ClearanceFile, ClearanceFileType, ClearanceSubFileType
from apps.clearance.views.clearance_file_type import ClearanceFileTypeViewSet
from apps.clearance.views.clearance_files import ClearanceFileViewSet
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


def test_sub_file_type_belongs_to_file_type():
    tenant = make_tenant("t_clr_type_subtype")
    with schema_context(tenant.schema_name):
        ft = ClearanceFileType.objects.create(name="Ex-bond")
        sub = ClearanceSubFileType.objects.create(clearance_file_type=ft, name="Full Container")
        assert sub.clearance_file_type_id == ft.id
        assert ft.sub_types.count() == 1


def test_file_type_default_workflow_type_is_optional():
    tenant = make_tenant("t_clr_type_no_workflow")
    with schema_context(tenant.schema_name):
        ft = ClearanceFileType.objects.create(name="Transit")
        assert ft.default_workflow_type is None


def test_clearance_file_can_be_created_without_a_file_type():
    """Matches Thosmamis's live ClearanceFile.clearance_file_type exactly --
    null=True, blank=True, not required."""
    tenant = make_tenant("t_clr_type_optional")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")
        f = ClearanceFile.objects.create(client=client)
        assert f.file_type is None


def test_deleting_a_referenced_file_type_sets_file_type_to_null():
    tenant = make_tenant("t_clr_type_set_null")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")
        ft = ClearanceFileType.objects.create(name="Import")
        f = ClearanceFile.objects.create(client=client, file_type=ft)
        ft.delete()
        f.refresh_from_db()
        assert f.file_type is None


def test_new_tenant_gets_clearance_file_type_catalog():
    tenant = make_tenant("t_clr_type_seed")
    with schema_context(tenant.schema_name):
        names = set(ClearanceFileType.objects.values_list("name", flat=True))
        assert {"Sea Import", "Air Import", "Bond", "Exbond", "Transit", "Export/Reexport"} <= names
        exbond = ClearanceFileType.objects.get(name="Exbond")
        assert exbond.skip_operations_stage is True
        assert exbond.direct_to_finance_from_declaration is True
        assert ClearanceSubFileType.objects.filter(clearance_file_type=exbond, name="Container").exists()
        sea = ClearanceFileType.objects.get(name="Sea Import")
        assert set(sea.sub_types.values_list("name", flat=True)) >= {"Bond", "Direct"}


def test_clearance_file_type_isolated_across_tenants():
    tenant_a = make_tenant("t_clr_type_iso_a")
    tenant_b = make_tenant("t_clr_type_iso_b")
    with schema_context(tenant_a.schema_name):
        ClearanceFileType.objects.create(name="Special Lane")
        assert ClearanceFileType.objects.filter(name="Special Lane").exists()
    with schema_context(tenant_b.schema_name):
        assert not ClearanceFileType.objects.filter(name="Special Lane").exists()
        assert ClearanceFileType.objects.filter(name="Sea Import").exists()


def test_clearance_file_type_crud_via_api():
    tenant = make_tenant("t_clr_type_api")
    staff = make_user("clr_type_api_staff", tenant)
    with schema_context(tenant.schema_name):
        resp = call(ClearanceFileTypeViewSet, {"post": "create"}, staff, tenant, data={"name": "Air Freight"})
        assert resp.status_code == 201, resp.data
        assert ClearanceFileType.objects.filter(name="Air Freight").exists()


def test_clearance_file_serializer_exposes_file_type_name():
    tenant = make_tenant("t_clr_type_serializer")
    staff = make_user("clr_type_serializer_staff", tenant)
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")
        ft = ClearanceFileType.objects.create(name="Bond")
        f = ClearanceFile.objects.create(client=client, file_type=ft)

        resp = call(ClearanceFileViewSet, {"get": "retrieve"}, staff, tenant, pk=f.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["file_type_name"] == "Bond"

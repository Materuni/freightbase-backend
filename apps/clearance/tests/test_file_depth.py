"""Module 3 / Phase B -- clearance file model depth: reference/financial
fields, server-generated sequential file numbering, update_declaration_references."""
import threading
import uuid

from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.clearance.models import ClearanceFile, ClearanceFileType
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.departments.models import Department, DepartmentAssignment
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

# See apps/branches/tests/test_transaction.py's identical constant: threaded
# concurrency tests need `transaction=True` (real commits, visible across
# connections/threads) and `available_apps` set to everything so Django's
# post-test flush can cascade across the shared/tenant schema FK split.
_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_file_no_number(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    file_type = kwargs.pop("file_type", None) or ClearanceFileType.objects.create(name="Import")
    defaults = dict(client=client, file_type=file_type)
    defaults.update(kwargs)
    return ClearanceFile.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- File numbering -------------------------------------------------------

def test_file_number_allocated_sequentially_per_year():
    tenant = make_tenant("t_clr_number_sequential")
    with schema_context(tenant.schema_name):
        f1 = make_file_no_number()
        f2 = make_file_no_number()
        f3 = make_file_no_number()
        assert f1.file_number.endswith("-0001")
        assert f2.file_number.endswith("-0002")
        assert f3.file_number.endswith("-0003")
        assert f1.file_number.startswith("CF-")


def test_file_number_not_regenerated_on_update():
    tenant = make_tenant("t_clr_number_stable")
    with schema_context(tenant.schema_name):
        f = make_file_no_number()
        original = f.file_number
        f.priority = "urgent"
        f.save(update_fields=["priority", "updated_at"])
        f.refresh_from_db()
        assert f.file_number == original


def test_file_number_not_writable_via_serializer():
    tenant = make_tenant("t_clr_number_readonly")
    staff = make_user("clr_number_staff", tenant)
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        DepartmentAssignment.objects.create(user=staff, department=decl, is_home=True, seat="staff")
        f = make_file_no_number()
        original = f.file_number
        resp = call(
            ClearanceFileViewSet, {"patch": "partial_update"}, staff, tenant, pk=f.id,
            data={"file_number": "CF-HACKED-0001"},
        )
        assert resp.status_code == 200, resp.data
        f.refresh_from_db()
        assert f.file_number == original  # ignored, not applied


def test_file_numbering_isolated_across_tenants():
    """Each tenant's file numbering restarts at 1 within its own schema --
    the sequence isn't accidentally global."""
    tenant_a = make_tenant("t_clr_number_iso_a")
    tenant_b = make_tenant("t_clr_number_iso_b")
    with schema_context(tenant_a.schema_name):
        fa = make_file_no_number()
        assert fa.file_number.endswith("-0001")
    with schema_context(tenant_b.schema_name):
        fb = make_file_no_number()
        assert fb.file_number.endswith("-0001")


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_file_creation_does_not_collide_on_file_number():
    """Two files created at the same time within one tenant must never
    receive the same file_number -- the shape RULES.md §5 requires a
    concurrency test for, applied to the select_for_update-based allocator
    rather than a balance."""
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_clr_number_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Test Client")
        file_type = ClearanceFileType.objects.create(name="Import")

    results = {}
    barrier = threading.Barrier(2)

    def worker(key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            f = ClearanceFile.objects.create(client=client, file_type=file_type)
            results[key] = f.file_number
        connections.close_all()

    t1 = threading.Thread(target=worker, args=("t1",))
    t2 = threading.Thread(target=worker, args=("t2",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert results["t1"] != results["t2"]
    with schema_context(tenant.schema_name):
        assert ClearanceFile.objects.count() == 2


# -- update_declaration_references -----------------------------------------

def test_holder_can_update_declaration_references():
    tenant = make_tenant("t_clr_refs_holder")
    holder = make_user("clr_refs_holder", tenant)
    with schema_context(tenant.schema_name):
        f = make_file_no_number()
        f.assign(holder)

        resp = call(
            ClearanceFileViewSet, {"patch": "update_declaration_references"}, holder, tenant, pk=f.id,
            data={"file_reference_pad": "PAD-001", "file_reference_tansad": "TSD-001"},
        )
        assert resp.status_code == 200, resp.data
        f.refresh_from_db()
        assert f.file_reference_pad == "PAD-001"
        assert f.file_reference_tansad == "TSD-001"


def test_non_holder_cannot_update_declaration_references():
    tenant = make_tenant("t_clr_refs_nonholder")
    holder = make_user("clr_refs_holder2", tenant)
    other = make_user("clr_refs_other", tenant)
    with schema_context(tenant.schema_name):
        f = make_file_no_number()
        f.assign(holder)

        resp = call(
            ClearanceFileViewSet, {"patch": "update_declaration_references"}, other, tenant, pk=f.id,
            data={"file_reference_pad": "PAD-002"},
        )
        assert resp.status_code == 403
        f.refresh_from_db()
        assert f.file_reference_pad == ""


def test_update_declaration_references_requires_at_least_one_field():
    tenant = make_tenant("t_clr_refs_empty")
    holder = make_user("clr_refs_holder3", tenant)
    with schema_context(tenant.schema_name):
        f = make_file_no_number()
        f.assign(holder)

        resp = call(ClearanceFileViewSet, {"patch": "update_declaration_references"}, holder, tenant, pk=f.id, data={})
        assert resp.status_code == 400


def test_file_reference_fields_not_writable_via_plain_patch():
    """file_reference_pad/tansad are read-only on the main serializer --
    update_declaration_references is the only way to set them."""
    tenant = make_tenant("t_clr_refs_plain_patch")
    holder = make_user("clr_refs_holder4", tenant)
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        DepartmentAssignment.objects.create(user=holder, department=decl, is_home=True, seat="staff")
        f = make_file_no_number()
        f.assign(holder)

        resp = call(
            ClearanceFileViewSet, {"patch": "partial_update"}, holder, tenant, pk=f.id,
            data={"file_reference_pad": "PAD-VIA-PATCH"},
        )
        assert resp.status_code == 200
        f.refresh_from_db()
        assert f.file_reference_pad == ""  # ignored, not applied

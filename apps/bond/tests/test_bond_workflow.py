"""Module 7 / Phase B -- bond workflow completions: close, create-exbond,
remove-chassis, bulk chassis release/exit. Matches Thosmamis's live
`InBondDetailsViewSet` guard set (`close_bond`/`create_exbond`/
`remove_chassis`/`update_exbond_chassis_status`, read in full against
thosmamis_backend, the correct reference repo), adapted for Freightbase's
FK-based (not M2M) chassis relationship -- see rules.md."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.bond.models import ChassisUnit, ExBondFile, InBondFile
from apps.bond.views.exbond import ExBondFileViewSet
from apps.bond.views.inbond import InBondFileViewSet
from apps.directory.models import Client
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_bond(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Bond Client")
    defaults = dict(client=client)
    defaults.update(kwargs)
    return InBondFile.objects.create(**defaults)


def make_chassis(bond, n=1, **kwargs):
    return [ChassisUnit.objects.create(inbond_file=bond, chassis_number=f"CH-{i}", **kwargs) for i in range(n)]


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- close ---------------------------------------------------------------

def test_close_succeeds_with_no_chassis():
    tenant = make_tenant("t_bw_close_empty")
    staff = make_user("bw_close_staff1", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        resp = call(InBondFileViewSet, {"post": "close"}, staff, tenant, pk=bond.id)
        assert resp.status_code == 200, resp.data
        bond.refresh_from_db()
        assert bond.close_status == "closed"


def test_close_rejects_when_chassis_not_exited():
    tenant = make_tenant("t_bw_close_open")
    staff = make_user("bw_close_staff2", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        make_chassis(bond, n=1)
        resp = call(InBondFileViewSet, {"post": "close"}, staff, tenant, pk=bond.id)
        assert resp.status_code == 400
        bond.refresh_from_db()
        assert bond.close_status == "pending"


def test_close_succeeds_when_all_chassis_exited():
    tenant = make_tenant("t_bw_close_exited")
    staff = make_user("bw_close_staff3", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        make_chassis(bond, n=1, exited=True)
        resp = call(InBondFileViewSet, {"post": "close"}, staff, tenant, pk=bond.id)
        assert resp.status_code == 200, resp.data


def test_close_rejects_already_closed():
    tenant = make_tenant("t_bw_close_twice")
    staff = make_user("bw_close_staff4", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(close_status="closed")
        resp = call(InBondFileViewSet, {"post": "close"}, staff, tenant, pk=bond.id)
        assert resp.status_code == 400


# -- create-exbond ---------------------------------------------------------

def test_create_exbond_assigns_chassis_and_marks_cleared():
    tenant = make_tenant("t_bw_exbond_create")
    staff = make_user("bw_exbond_staff1", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=2)
        resp = call(InBondFileViewSet, {"post": "create_exbond"}, staff, tenant, pk=bond.id, data={
            "chassis_ids": [str(c.id) for c in chassis], "pad_number": "PAD-1",
        })
        assert resp.status_code == 201, resp.data
        for c in chassis:
            c.refresh_from_db()
            assert c.cleared is True
            assert str(c.exbond_id) == resp.data["id"]


def test_create_exbond_rejects_on_closed_bond():
    tenant = make_tenant("t_bw_exbond_closed")
    staff = make_user("bw_exbond_staff2", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(close_status="closed")
        chassis = make_chassis(bond, n=1)
        resp = call(InBondFileViewSet, {"post": "create_exbond"}, staff, tenant, pk=bond.id, data={
            "chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 400


def test_create_exbond_rejects_already_cleared_chassis():
    tenant = make_tenant("t_bw_exbond_precleared")
    staff = make_user("bw_exbond_staff3", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=1, cleared=True)
        resp = call(InBondFileViewSet, {"post": "create_exbond"}, staff, tenant, pk=bond.id, data={
            "chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 400


def test_create_exbond_rejects_chassis_from_another_bond():
    tenant = make_tenant("t_bw_exbond_wrongbond")
    staff = make_user("bw_exbond_staff4", tenant)
    with schema_context(tenant.schema_name):
        bond_a = make_bond()
        bond_b = make_bond()
        chassis_b = make_chassis(bond_b, n=1)
        resp = call(InBondFileViewSet, {"post": "create_exbond"}, staff, tenant, pk=bond_a.id, data={
            "chassis_ids": [str(chassis_b[0].id)],
        })
        assert resp.status_code == 400


# -- remove-chassis ---------------------------------------------------------

def test_remove_chassis_soft_deletes_and_updates_count():
    tenant = make_tenant("t_bw_remove_ok")
    staff = make_user("bw_remove_staff1", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond(number_of_units=2)
        chassis = make_chassis(bond, n=2)
        resp = call(InBondFileViewSet, {"post": "remove_chassis"}, staff, tenant, pk=bond.id, data={
            "chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 200, resp.data
        chassis[0].refresh_from_db()
        assert chassis[0].status == "deleted"
        bond.refresh_from_db()
        assert bond.number_of_units == 1


def test_remove_chassis_rejects_cleared_chassis():
    tenant = make_tenant("t_bw_remove_cleared")
    staff = make_user("bw_remove_staff2", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=1, cleared=True)
        resp = call(InBondFileViewSet, {"post": "remove_chassis"}, staff, tenant, pk=bond.id, data={
            "chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 400
        chassis[0].refresh_from_db()
        assert chassis[0].status == "active"


# -- update-chassis-status (bulk release/exit) ------------------------------

def test_bulk_release_then_exit_in_separate_requests():
    tenant = make_tenant("t_bw_bulk_separate")
    staff = make_user("bw_bulk_staff1", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=1)
        exbond = ExBondFile.objects.create(inbond_file=bond, number_of_units=1)
        chassis[0].exbond = exbond
        chassis[0].cleared = True
        chassis[0].save()

        resp1 = call(ExBondFileViewSet, {"post": "update_chassis_status"}, staff, tenant, pk=exbond.id, data={
            "release_chassis_ids": [str(chassis[0].id)],
        })
        assert resp1.status_code == 200, resp1.data
        chassis[0].refresh_from_db()
        assert chassis[0].released is True
        assert chassis[0].exited is False

        resp2 = call(ExBondFileViewSet, {"post": "update_chassis_status"}, staff, tenant, pk=exbond.id, data={
            "exit_chassis_ids": [str(chassis[0].id)],
        })
        assert resp2.status_code == 200, resp2.data
        chassis[0].refresh_from_db()
        assert chassis[0].exited is True


def test_bulk_release_and_exit_same_request():
    tenant = make_tenant("t_bw_bulk_same_req")
    staff = make_user("bw_bulk_staff2", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=1)
        exbond = ExBondFile.objects.create(inbond_file=bond, number_of_units=1)
        chassis[0].exbond = exbond
        chassis[0].cleared = True
        chassis[0].save()

        resp = call(ExBondFileViewSet, {"post": "update_chassis_status"}, staff, tenant, pk=exbond.id, data={
            "release_chassis_ids": [str(chassis[0].id)], "exit_chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 200, resp.data
        chassis[0].refresh_from_db()
        assert chassis[0].released is True
        assert chassis[0].exited is True


def test_bulk_exit_without_release_rejected():
    tenant = make_tenant("t_bw_bulk_exit_no_release")
    staff = make_user("bw_bulk_staff3", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=1)
        exbond = ExBondFile.objects.create(inbond_file=bond, number_of_units=1)
        chassis[0].exbond = exbond
        chassis[0].cleared = True
        chassis[0].save()

        resp = call(ExBondFileViewSet, {"post": "update_chassis_status"}, staff, tenant, pk=exbond.id, data={
            "exit_chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 400
        chassis[0].refresh_from_db()
        assert chassis[0].exited is False


def test_bulk_status_rejects_on_closed_bond():
    tenant = make_tenant("t_bw_bulk_closed_bond")
    staff = make_user("bw_bulk_staff4", tenant)
    with schema_context(tenant.schema_name):
        bond = make_bond()
        chassis = make_chassis(bond, n=1)
        exbond = ExBondFile.objects.create(inbond_file=bond, number_of_units=1)
        chassis[0].exbond = exbond
        chassis[0].cleared = True
        chassis[0].save()
        bond.close_status = "closed"
        bond.save(update_fields=["close_status"])

        resp = call(ExBondFileViewSet, {"post": "update_chassis_status"}, staff, tenant, pk=exbond.id, data={
            "release_chassis_ids": [str(chassis[0].id)],
        })
        assert resp.status_code == 400


# -- cross-tenant isolation ---------------------------------------------------

def test_workflow_actions_isolated_across_tenants():
    tenant_a = make_tenant("t_bw_iso_a")
    tenant_b = make_tenant("t_bw_iso_b")
    with schema_context(tenant_a.schema_name):
        bond = make_bond()
        make_chassis(bond, n=1)
        assert ChassisUnit.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert ChassisUnit.objects.count() == 0
        assert InBondFile.objects.count() == 0

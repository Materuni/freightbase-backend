"""Module 3 / Phase A -- clearance file status-update authorization (P0 gap)."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.departments.models import Department, DepartmentAssignment
from apps.directory.models import Client
from apps.clearance.models import ClearanceFile, ClearanceFileType, ClearanceStage, ClearanceWorkflowType
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none", department_category=None):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active", archetype=archetype)
    if department_category:
        dept = Department.objects.create(name=f"{username}-dept", code=f"{username}-code", category=department_category)
        DepartmentAssignment.objects.create(
            user=user, department=dept, is_home=True,
            seat="head" if archetype in ("hod", "finance") else "staff",
            can_pay=archetype == "cashier",
        )
    return user


def make_file(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    file_type = kwargs.pop("file_type", None) or ClearanceFileType.objects.create(name="Import")
    defaults = dict(file_number=f"CF-{ClearanceFile.objects.count() + 1}", client=client, file_type=file_type)
    defaults.update(kwargs)
    return ClearanceFile.objects.create(**defaults)


def make_workflow():
    wf = ClearanceWorkflowType.objects.create(name="Standard Import")
    ClearanceStage.objects.create(workflow_type=wf, name="Declaration", order=1)
    return wf


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- Pre-assignment: Declaration HOD only ------------------------------------

def test_declaration_hod_can_start_workflow_before_assignment():
    tenant = make_tenant("t_clr_hod_start")
    with schema_context(tenant.schema_name):
        hod = make_user("clr_decl_hod", tenant, archetype="hod", department_category="declaration")
        wf = make_workflow()
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"post": "start_workflow"}, hod, tenant, pk=file.id,
            data={"workflow_type": str(wf.id)},
        )
        assert resp.status_code == 200, resp.data
        file.refresh_from_db()
        assert file.current_stage is not None


def test_non_declaration_hod_cannot_act_before_assignment():
    tenant = make_tenant("t_clr_wrong_hod")
    with schema_context(tenant.schema_name):
        ops_hod = make_user("clr_ops_hod", tenant, archetype="hod", department_category="operations")
        wf = make_workflow()
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"post": "start_workflow"}, ops_hod, tenant, pk=file.id,
            data={"workflow_type": str(wf.id)},
        )
        assert resp.status_code == 403


def test_regular_staff_cannot_act_before_assignment():
    tenant = make_tenant("t_clr_staff_denied")
    staff = make_user("clr_staff", tenant)
    with schema_context(tenant.schema_name):
        wf = make_workflow()
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"post": "start_workflow"}, staff, tenant, pk=file.id,
            data={"workflow_type": str(wf.id)},
        )
        assert resp.status_code == 403


def test_declaration_hod_without_department_assignment_denied():
    """archetype='hod' alone isn't enough -- must actually be assigned to a
    'declaration'-category department."""
    tenant = make_tenant("t_clr_hod_no_dept")
    hod_no_dept = make_user("clr_hod_no_dept", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        wf = make_workflow()
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"post": "start_workflow"}, hod_no_dept, tenant, pk=file.id,
            data={"workflow_type": str(wf.id)},
        )
        assert resp.status_code == 403


# -- Post-assignment: current holder only -------------------------------------

def test_current_holder_can_advance():
    tenant = make_tenant("t_clr_holder_advance")
    holder = make_user("clr_holder", tenant)
    with schema_context(tenant.schema_name):
        wf = make_workflow()
        file = make_file()
        file.start_workflow(wf, holder)
        file.assign(holder)

        resp = call(ClearanceFileViewSet, {"post": "advance"}, holder, tenant, pk=file.id)
        assert resp.status_code == 200, resp.data


def test_non_holder_cannot_advance():
    tenant = make_tenant("t_clr_nonholder_advance")
    holder = make_user("clr_holder2", tenant)
    other = make_user("clr_other", tenant)
    with schema_context(tenant.schema_name):
        wf = make_workflow()
        file = make_file()
        file.start_workflow(wf, holder)
        file.assign(holder)

        resp = call(ClearanceFileViewSet, {"post": "advance"}, other, tenant, pk=file.id)
        assert resp.status_code == 403


def test_non_holder_cannot_reassign():
    tenant = make_tenant("t_clr_nonholder_assign")
    holder = make_user("clr_holder3", tenant)
    other = make_user("clr_other2", tenant)
    with schema_context(tenant.schema_name):
        file = make_file()
        file.assign(holder)

        resp = call(
            ClearanceFileViewSet, {"post": "assign"}, other, tenant, pk=file.id,
            data={"user_id": str(other.id)},
        )
        assert resp.status_code == 403


def test_ownership_transfer_regates_subsequent_actions():
    """After the current holder reassigns the file to someone else, the OLD
    holder loses access and the NEW holder gains it."""
    tenant = make_tenant("t_clr_transfer")
    first_holder = make_user("clr_first_holder", tenant)
    second_holder = make_user("clr_second_holder", tenant)
    with schema_context(tenant.schema_name):
        wf = make_workflow()
        file = make_file()
        file.start_workflow(wf, first_holder)
        file.assign(first_holder)

        resp = call(
            ClearanceFileViewSet, {"post": "assign"}, first_holder, tenant, pk=file.id,
            data={"user_id": str(second_holder.id)},
        )
        assert resp.status_code in (200, 201), resp.data
        file.refresh_from_db()
        assert file.assigned_to_id == second_holder.id

        # Old holder can no longer act.
        denied = call(ClearanceFileViewSet, {"post": "advance"}, first_holder, tenant, pk=file.id)
        assert denied.status_code == 403

        # New holder can.
        allowed = call(ClearanceFileViewSet, {"post": "advance"}, second_holder, tenant, pk=file.id)
        assert allowed.status_code == 200, allowed.data


# -- Break-glass ---------------------------------------------------------------

def test_owner_break_glass_bypasses_holder_check():
    tenant = make_tenant("t_clr_owner_bypass")
    owner = make_user("clr_owner", tenant, role="owner")
    holder = make_user("clr_holder4", tenant)
    with schema_context(tenant.schema_name):
        wf = make_workflow()
        file = make_file()
        file.start_workflow(wf, holder)
        file.assign(holder)

        resp = call(ClearanceFileViewSet, {"post": "advance"}, owner, tenant, pk=file.id)
        assert resp.status_code == 200, resp.data


def test_finance_hod_break_glass_denied_it_is_not_owner_or_admin():
    """A plain HOD (any department) must NOT bypass via the break-glass path --
    only role=owner/admin does. Confirms is_owner_or_admin() is narrower than
    apps.core.permissions.IsOwnerOrHOD (which also passes any HOD)."""
    tenant = make_tenant("t_clr_finance_hod_denied")
    holder = make_user("clr_holder5", tenant)
    with schema_context(tenant.schema_name):
        finance_hod = make_user("clr_finance_hod", tenant, archetype="hod", department_category="finance")
        file = make_file()
        file.assign(holder)

        resp = call(ClearanceFileViewSet, {"post": "advance"}, finance_hod, tenant, pk=file.id)
        assert resp.status_code == 403


# -- Cross-tenant isolation ----------------------------------------------------

def test_declaration_hod_scoped_per_tenant():
    """A user who's Declaration HOD in tenant A must not be treated as one
    when acting on a file in tenant B."""
    tenant_a = make_tenant("t_clr_iso_a")
    tenant_b = make_tenant("t_clr_iso_b")

    with schema_context(tenant_a.schema_name):
        hod = make_user("clr_shared_user", tenant_a, archetype="hod", department_category="declaration")

    # Same user gets a plain membership (no HOD archetype) in tenant B.
    Membership.objects.create(user=hod, tenant=tenant_b, role="staff", status="active", archetype="none")

    with schema_context(tenant_b.schema_name):
        wf = make_workflow()
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"post": "start_workflow"}, hod, tenant_b, pk=file.id,
            data={"workflow_type": str(wf.id)},
        )
        assert resp.status_code == 403

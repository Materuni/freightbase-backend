"""Clearance operations parity: edit gate, PDFs, display names, list filters."""
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.clearance.models import ClearanceFile, ClearanceFileType, FileTransfer
from apps.clearance.services.transfer_service import TransferService
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.departments.models import Department, DepartmentAssignment
from apps.directory.models import Client
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none", department=None, department_category=None, first_name=""):
    user = User.objects.create_user(
        username=username, email=f"{username}@example.com", password="x", first_name=first_name,
    )
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active", archetype=archetype)
    if department is None and department_category:
        department = Department.objects.create(
            name=f"{username} dept", code=username[:12], category=department_category,
        )
    if department is not None:
        DepartmentAssignment.objects.create(user=user, department=department)
    return user


def make_file(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Acme Logistics")
    file_type = kwargs.pop("file_type", None) or ClearanceFileType.objects.create(name="Import")
    defaults = dict(client=client, file_type=file_type, description="Original description", bl_number="BL-100")
    defaults.update(kwargs)
    return ClearanceFile.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_declaration_hod_can_edit_file_before_first_transfer():
    tenant = make_tenant("t_clr_edit_ok")
    with schema_context(tenant.schema_name):
        hod = make_user("edit_hod", tenant, archetype="hod", department_category="declaration", first_name="Asha")
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"patch": "partial_update"}, hod, tenant, pk=file.id,
            data={"description": "Updated cargo notes", "bl_number": "BL-200"},
        )
        assert resp.status_code == 200, resp.data
        file.refresh_from_db()
        assert file.description == "Updated cargo notes"
        assert file.bl_number == "BL-200"


def test_cannot_edit_file_after_first_transfer():
    tenant = make_tenant("t_clr_edit_blocked")
    with schema_context(tenant.schema_name):
        hod = make_user("ehb_hod", tenant, archetype="hod", department_category="declaration")
        staff = make_user("ehb_staff", tenant, department_category="declaration")
        file = make_file()
        TransferService.create_transfer(
            file, hod, staff, staff.department_assignment.department, tenant=tenant,
        )
        resp = call(
            ClearanceFileViewSet, {"patch": "partial_update"}, hod, tenant, pk=file.id,
            data={"description": "Should not apply"},
        )
        assert resp.status_code == 403
        file.refresh_from_db()
        assert file.description == "Original description"


def test_operations_hod_cannot_edit_before_transfer():
    tenant = make_tenant("t_clr_edit_ops")
    with schema_context(tenant.schema_name):
        ops_hod = make_user("ops_edit", tenant, archetype="hod", department_category="operations")
        file = make_file()
        resp = call(
            ClearanceFileViewSet, {"patch": "partial_update"}, ops_hod, tenant, pk=file.id,
            data={"description": "Nope"},
        )
        assert resp.status_code == 403


def test_can_edit_file_permission_flag():
    tenant = make_tenant("t_clr_edit_flag")
    with schema_context(tenant.schema_name):
        hod = make_user("flag_hod", tenant, archetype="hod", department_category="declaration")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"get": "retrieve"}, hod, tenant, pk=file.id)
        assert resp.status_code == 200
        assert resp.data["action_permissions"]["can_edit_file"] is True


def test_detail_uses_display_names():
    tenant = make_tenant("t_clr_names")
    with schema_context(tenant.schema_name):
        hod = make_user("name_hod", tenant, archetype="hod", department_category="declaration", first_name="Joyce")
        staff = make_user("name_staff", tenant, department_category="declaration", first_name="Peter")
        file = make_file(assigned_to=hod)
        TransferService.create_transfer(
            file, hod, staff, staff.department_assignment.department, tenant=tenant,
        )
        resp = call(ClearanceFileViewSet, {"get": "retrieve"}, hod, tenant, pk=file.id)
        assert resp.status_code == 200
        assert resp.data["assigned_to_name"]
        transfer = resp.data["transfers"][0]
        assert transfer["from_user_name"]
        assert transfer["to_user_name"]


def test_clearance_report_pdf():
    tenant = make_tenant("t_clr_pdf_cert")
    with schema_context(tenant.schema_name):
        hod = make_user("pdf_hod", tenant, archetype="hod", department_category="declaration")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"get": "clearance_report"}, hod, tenant, pk=file.id)
        assert resp.status_code == 200
        assert resp["Content-Type"] == "application/pdf"
        assert resp.content[:4] == b"%PDF"


def test_financial_report_pdf():
    tenant = make_tenant("t_clr_pdf_fin")
    with schema_context(tenant.schema_name):
        hod = make_user("pdf_fin_hod", tenant, archetype="hod", department_category="declaration")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"get": "financial_report"}, hod, tenant, pk=file.id)
        assert resp.status_code == 200
        assert resp["Content-Type"] == "application/pdf"
        assert resp.content[:4] == b"%PDF"


def test_batch_report_pdf():
    tenant = make_tenant("t_clr_pdf_batch")
    with schema_context(tenant.schema_name):
        hod = make_user("pdf_batch_hod", tenant, archetype="hod", department_category="declaration")
        make_file()
        resp = call(ClearanceFileViewSet, {"post": "batch_report"}, hod, tenant, data={})
        assert resp.status_code == 200
        assert resp["Content-Type"] == "application/pdf"
        assert resp.content[:4] == b"%PDF"


def test_list_filters_bl_and_container():
    tenant = make_tenant("t_clr_list_filters")
    with schema_context(tenant.schema_name):
        hod = make_user("list_hod", tenant, archetype="hod", department_category="declaration")
        make_file(bl_number="BL-AAA", container_or_chasis="MSCU123")
        make_file(bl_number="BL-BBB", container_or_chasis="TCLU999")
        req = APIRequestFactory().get("/", {"bill_of_lading": "AAA"})
        req.tenant = tenant
        force_authenticate(req, user=hod)
        resp = ClearanceFileViewSet.as_view({"get": "list"})(req)
        assert resp.status_code == 200
        results = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        assert len(results) == 1
        assert results[0]["bl_number"] == "BL-AAA"


def test_last_is_rejection_return_detects_prefix():
    tenant = make_tenant("t_clr_rej_detect")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        hod = make_user("rej_hod", tenant, archetype="hod", department=decl, first_name="Asha")
        staff = make_user("rej_staff", tenant, department=decl, first_name="Peter")
        file = make_file()
        FileTransfer.objects.create(
            file=file,
            from_user=staff,
            to_user=hod,
            from_department=decl,
            to_department=decl,
            transfer_type="Received",
            description="Rejected: missing PAD",
        )
        assert TransferService.last_is_rejection_return(file) is True
        cands = TransferService.get_transfer_candidates(file, hod, tenant)
        assert any(c["user_id"] == str(staff.id) for c in cands)


def test_ops_hod_first_assignment_is_staff_not_finance():
    tenant = make_tenant("t_clr_ops_staff")
    with schema_context(tenant.schema_name):
        ops = Department.objects.get(name="Operations")
        fin = Department.objects.get(name="Finance")
        decl = Department.objects.get(name="Declaration")
        ops_hod = make_user("ops_lane_hod", tenant, archetype="hod", department=ops)
        ops_staff = make_user("ops_lane_staff", tenant, department=ops)
        fin_hod = make_user("fin_lane_hod", tenant, archetype="hod", department=fin)
        decl_hod = make_user("decl_lane_hod", tenant, archetype="hod", department=decl)
        file = make_file()
        FileTransfer.objects.create(
            file=file,
            from_user=decl_hod,
            to_user=ops_hod,
            from_department=decl,
            to_department=ops,
            transfer_type="Received",
            description="",
        )
        cands = TransferService.get_transfer_candidates(file, ops_hod, tenant)
        ids = {c["user_id"] for c in cands}
        assert str(ops_staff.id) in ids
        assert str(fin_hod.id) not in ids


def test_owner_can_update_status_and_transfer_before_first_handoff():
    tenant = make_tenant("t_clr_owner_start")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        owner = make_user("owner_start", tenant, role="owner", first_name="Owner")
        staff = make_user("owner_start_staff", tenant, department=decl, first_name="Staff")
        file = make_file()
        resp = call(ClearanceFileViewSet, {"get": "retrieve"}, owner, tenant, pk=file.id)
        assert resp.status_code == 200, resp.data
        perms = resp.data["action_permissions"]
        assert perms["can_update_status"] is True
        assert perms["can_transfer"] is True
        cands = TransferService.get_transfer_candidates(file, owner, tenant)
        assert any(c["user_id"] == str(staff.id) for c in cands)

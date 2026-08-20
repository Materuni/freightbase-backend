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
        seat = "head" if archetype in ("hod", "finance") else "staff"
        DepartmentAssignment.objects.create(
            user=user, department=department, is_home=True, seat=seat,
            can_pay=archetype == "cashier",
        )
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
            file, hod, staff, staff.department_assignments.get().department, tenant=tenant,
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
            file, hod, staff, staff.department_assignments.get().department, tenant=tenant,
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


def test_declaration_hod_hold_offers_staff_and_ops_hod():
    tenant = make_tenant("t_clr_decl_hold")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        ops = Department.objects.get(name="Operations")
        hod = make_user("hold_hod", tenant, archetype="hod", department=decl, first_name="Asha")
        staff_a = make_user("hold_staff_a", tenant, department=decl, first_name="Peter")
        staff_b = make_user("hold_staff_b", tenant, department=decl, first_name="Neema")
        ops_hod = make_user("hold_ops_hod", tenant, archetype="hod", department=ops, first_name="John")
        file = make_file()
        FileTransfer.objects.create(
            file=file,
            from_user=staff_a,
            to_user=hod,
            from_department=decl,
            to_department=decl,
            transfer_type="Received",
            description="",
        )
        cands = TransferService.get_transfer_candidates(file, hod, tenant)
        ids = {c["user_id"] for c in cands}
        assert str(hod.id) not in ids
        assert str(staff_a.id) in ids
        assert str(staff_b.id) in ids
        assert str(ops_hod.id) in ids
        assert any(c["user_id"] == str(ops_hod.id) and c["is_hod"] for c in cands)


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


def test_operations_hod_hold_offers_staff_and_finance():
    tenant = make_tenant("t_clr_ops_hold")
    with schema_context(tenant.schema_name):
        ops = Department.objects.get(name="Operations")
        fin = Department.objects.get(name="Finance")
        ops_hod = make_user("ops_hold_hod", tenant, archetype="hod", department=ops)
        staff_a = make_user("ops_hold_staff_a", tenant, department=ops, first_name="Peter")
        staff_b = make_user("ops_hold_staff_b", tenant, department=ops, first_name="Neema")
        fin_hod = make_user("ops_hold_fin", tenant, archetype="hod", department=fin)
        file = make_file()
        FileTransfer.objects.create(
            file=file,
            from_user=staff_a,
            to_user=ops_hod,
            from_department=ops,
            to_department=ops,
            transfer_type="Received",
            description="",
        )
        cands = TransferService.get_transfer_candidates(file, ops_hod, tenant)
        ids = {c["user_id"] for c in cands}
        assert str(ops_hod.id) not in ids
        assert str(staff_a.id) in ids
        assert str(staff_b.id) in ids
        assert str(fin_hod.id) in ids
        assert any(c["user_id"] == str(fin_hod.id) and c["is_hod"] for c in cands)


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


def test_self_transfer_is_rejected():
    tenant = make_tenant("t_clr_self_xfer")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        hod = make_user("self_xfer_hod", tenant, archetype="hod", department=decl)
        staff = make_user("self_xfer_staff", tenant, department=decl)
        file = make_file()
        with pytest.raises(ValueError, match="yourself"):
            TransferService.create_transfer(file, hod, hod, decl, tenant=tenant)
        cands = TransferService.get_transfer_candidates(file, hod, tenant)
        assert str(hod.id) not in {c["user_id"] for c in cands}
        assert any(c["user_id"] == str(staff.id) for c in cands)
        resp = call(
            ClearanceFileViewSet, {"post": "transfer"}, hod, tenant, pk=file.id,
            data={"to_user_id": str(hod.id), "to_department_id": str(decl.id)},
        )
        assert resp.status_code == 400
        assert "yourself" in str(resp.data["detail"]).lower()


def test_extra_department_head_seat_appears_in_both_hod_pools():
    tenant = make_tenant("t_clr_dual_hod")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        ops = Department.objects.get(name="Operations")
        owner = make_user("dual_hod_owner", tenant, role="owner", first_name="Owner")
        DepartmentAssignment.objects.create(
            user=owner, department=decl, is_home=True, seat="head",
        )
        DepartmentAssignment.objects.create(
            user=owner, department=ops, is_home=False, seat="head",
        )
        decl_hods = {u.id for u in TransferService.get_hods_for_department(decl, tenant)}
        ops_hods = {u.id for u in TransferService.get_hods_for_department(ops, tenant)}
        assert owner.id in decl_hods
        assert owner.id in ops_hods
        assert TransferService.user_is_declaration_hod(owner, tenant)
        assert TransferService.user_is_operations_hod(owner, tenant)


def test_declaration_non_holder_cannot_update_refs_or_upload():
    tenant = make_tenant("t_clr_nonholder_refs")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        hod = make_user("nh_hod", tenant, archetype="hod", department=decl)
        holder = make_user("nh_holder", tenant, department=decl)
        other = make_user("nh_other", tenant, department=decl)
        file = make_file()
        xfer = TransferService.create_transfer(file, hod, holder, decl, tenant=tenant)
        TransferService.accept_transfer(xfer, holder, tenant)

        as_other = call(ClearanceFileViewSet, {"get": "retrieve"}, other, tenant, pk=file.id)
        assert as_other.status_code == 200
        assert as_other.data["action_permissions"]["can_update_declaration_refs"] is False
        assert as_other.data["action_permissions"]["can_upload_documents"] is False

        as_holder = call(ClearanceFileViewSet, {"get": "retrieve"}, holder, tenant, pk=file.id)
        assert as_holder.data["action_permissions"]["can_update_declaration_refs"] is True
        assert as_holder.data["action_permissions"]["can_upload_documents"] is True

        denied = call(
            ClearanceFileViewSet, {"patch": "update_declaration_references"}, other, tenant, pk=file.id,
            data={"file_reference_pad": "PAD-X", "file_reference_tansad": "TSD-X"},
        )
        assert denied.status_code == 403


def test_declaration_hod_can_update_refs_before_first_transfer():
    tenant = make_tenant("t_clr_hod_refs_init")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        hod = make_user("init_refs_hod", tenant, archetype="hod", department=decl)
        file = make_file()
        resp = call(ClearanceFileViewSet, {"get": "retrieve"}, hod, tenant, pk=file.id)
        assert resp.data["action_permissions"]["can_update_declaration_refs"] is True
        assert resp.data["action_permissions"]["can_upload_documents"] is True


def test_generic_document_upload_denied_for_clearance_non_holder():
    from django.core.files.uploadedfile import SimpleUploadedFile
    from apps.documents.views import DocumentViewSet

    tenant = make_tenant("t_clr_doc_generic")
    with schema_context(tenant.schema_name):
        decl = Department.objects.get(name="Declaration")
        hod = make_user("gen_doc_hod", tenant, archetype="hod", department=decl)
        holder = make_user("gen_doc_holder", tenant, department=decl)
        other = make_user("gen_doc_other", tenant, department=decl)
        file = make_file()
        xfer = TransferService.create_transfer(file, hod, holder, decl, tenant=tenant)
        TransferService.accept_transfer(xfer, holder, tenant)

        def payload():
            return {
                "app_label": "clearance",
                "model_name": "clearancefile",
                "object_id": str(file.id),
                "file": SimpleUploadedFile("note.pdf", b"content", content_type="application/pdf"),
            }
        req = APIRequestFactory().post("/", payload(), format="multipart")
        req.tenant = tenant
        force_authenticate(req, user=other)
        denied = DocumentViewSet.as_view({"post": "create"})(req)
        assert denied.status_code == 403

        req2 = APIRequestFactory().post("/", payload(), format="multipart")
        req2.tenant = tenant
        force_authenticate(req2, user=holder)
        allowed = DocumentViewSet.as_view({"post": "create"})(req2)
        assert allowed.status_code == 201, allowed.data

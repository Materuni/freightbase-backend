"""Module 3 / Phase D -- ClearanceFileCreationDocument (confirmed live in
thosmamis_backend's apps/clearance/models/clearance_file.py, not
hypothetical). `submit`/`transfer` actions re-verified as real too, but out
of scope for the same reason Phase A already declined to build FileTransfer
-- see rules.md."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.directory.models import Client
from apps.clearance.models import ClearanceFile, ClearanceFileCreationDocument
from apps.clearance.views.clearance_file_document import ClearanceFileCreationDocumentViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_file(**kwargs):
    client = kwargs.pop("client", None) or Client.objects.create(name="Test Client")
    return ClearanceFile.objects.create(client=client, **kwargs)


def upload(user, tenant, clearance_file, filename="doc.pdf"):
    req = APIRequestFactory().post("/", {
        "clearance_file": str(clearance_file.id),
        "file": SimpleUploadedFile(filename, b"content", content_type="application/pdf"),
        "original_filename": filename,
    }, format="multipart")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return ClearanceFileCreationDocumentViewSet.as_view({"post": "create"})(req)


def test_declaration_hod_can_upload_before_assignment():
    tenant = make_tenant("t_clr_doc_hod_upload")
    from apps.departments.models import Department, DepartmentAssignment
    hod = make_user("clr_doc_hod", tenant)
    Membership.objects.filter(user=hod, tenant=tenant).update(archetype="hod")
    with schema_context(tenant.schema_name):
        dept = Department.objects.get(name="Declaration")
        DepartmentAssignment.objects.create(
            user=hod, department=dept, is_home=True, seat="head",
        )
        f = make_file()

        resp = upload(hod, tenant, f)
        assert resp.status_code == 201, resp.data
        assert ClearanceFileCreationDocument.objects.filter(clearance_file=f).count() == 1


def test_anyone_who_may_create_files_can_upload_before_assignment():
    """Intake documents are attached while the file is being opened: anyone who
    may create clearance files (a secretary, front desk) may add them until the
    file is assigned. After that only whoever may act on the file."""
    tenant = make_tenant("t_clr_doc_staff_intake")
    staff = make_user("clr_doc_staff", tenant)
    with schema_context(tenant.schema_name):
        f = make_file()
        resp = upload(staff, tenant, f)
        assert resp.status_code == 201, resp.data


def test_holder_can_upload_after_assignment():
    tenant = make_tenant("t_clr_doc_holder_upload")
    holder = make_user("clr_doc_holder", tenant)
    with schema_context(tenant.schema_name):
        f = make_file()
        f.assign(holder)
        resp = upload(holder, tenant, f)
        assert resp.status_code == 201, resp.data


def test_non_holder_cannot_upload_after_assignment():
    tenant = make_tenant("t_clr_doc_nonholder_denied")
    holder = make_user("clr_doc_holder2", tenant)
    other = make_user("clr_doc_other", tenant)
    with schema_context(tenant.schema_name):
        f = make_file()
        f.assign(holder)
        resp = upload(other, tenant, f)
        assert resp.status_code == 403


def test_creation_documents_listed_for_a_file():
    tenant = make_tenant("t_clr_doc_list")
    holder = make_user("clr_doc_holder3", tenant)
    with schema_context(tenant.schema_name):
        f = make_file()
        f.assign(holder)
        upload(holder, tenant, f, filename="a.pdf")
        upload(holder, tenant, f, filename="b.pdf")

        req = APIRequestFactory().get("/", {"clearance_file": str(f.id)})
        req.tenant = tenant
        force_authenticate(req, user=holder)
        resp = ClearanceFileCreationDocumentViewSet.as_view({"get": "list"})(req)
        assert resp.status_code == 200
        assert len(resp.data["results"]) == 2

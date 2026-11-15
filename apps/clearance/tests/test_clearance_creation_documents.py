"""Creation intake documents and audit fields on clearance files."""
from django.core.files.uploadedfile import SimpleUploadedFile
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.clearance.models import FileTransfer
from apps.clearance.tests.test_clearance_ops_parity import call, make_file, make_tenant, make_user
from apps.clearance.views.clearance_file_document import ClearanceFileCreationDocumentViewSet
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.core.utils.audit import reset_current_user, set_current_user

pytestmark = pytest.mark.django_db


def _upload(user, tenant, file):
    req = APIRequestFactory().post("/", {
        "clearance_file": str(file.id),
        "file": SimpleUploadedFile("ci.pdf", b"%PDF-1.4 test", content_type="application/pdf"),
        "original_filename": "ci.pdf",
    }, format="multipart")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return ClearanceFileCreationDocumentViewSet.as_view({"post": "create"})(req)


def test_secretary_attaches_on_a_new_file():
    """Anyone who may create files (no department needed) attaches before the first transfer."""
    tenant = make_tenant("t_clr_cdoc_sec")
    with schema_context(tenant.schema_name):
        secretary = make_user("cdoc_secretary", tenant)
        file = make_file()
        resp = _upload(secretary, tenant, file)
        assert resp.status_code == 201, resp.data
        assert file.creation_documents.count() == 1


def test_after_first_transfer_only_those_acting_on_the_file_attach():
    tenant = make_tenant("t_clr_cdoc_after")
    with schema_context(tenant.schema_name):
        secretary = make_user("cdoc_sec2", tenant)
        holder = make_user("cdoc_holder", tenant, department_category="declaration")
        file = make_file()
        FileTransfer.objects.create(file=file, from_user=None, to_user=holder, transfer_type="Sent")
        assert _upload(secretary, tenant, file).status_code == 403
        assert _upload(holder, tenant, file).status_code == 201


def test_audit_fields_record_creator_and_last_editor():
    tenant = make_tenant("t_clr_audit")
    with schema_context(tenant.schema_name):
        creator = make_user("audit_creator", tenant, first_name="Neema")
        editor = make_user("audit_editor", tenant, first_name="Juma")
        token = set_current_user(creator)
        try:
            file = make_file()
        finally:
            reset_current_user(token)
        assert file.created_by_id == creator.id and file.updated_by_id == creator.id

        token = set_current_user(editor)
        try:
            file.description = "Changed"
            file.save(update_fields=["description"])
        finally:
            reset_current_user(token)
        file.refresh_from_db()
        assert file.created_by_id == creator.id      # creator never changes
        assert file.updated_by_id == editor.id

        detail = call(ClearanceFileViewSet, {"get": "retrieve"}, creator, tenant, pk=file.id)
        assert detail.data["created_by_name"] == creator.display_name

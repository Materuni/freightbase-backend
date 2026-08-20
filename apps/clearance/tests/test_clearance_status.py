from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.clearance.models import ClearanceFile, ClearanceStatusCatalog, ClearanceOperationalStatusEvent
from apps.clearance.services.clearance_operational_status_service import ClearanceOperationalStatusService
from apps.clearance.views.clearance_files import ClearanceFileViewSet
from apps.directory.models import Client
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="owner"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def test_file_status_defaults_to_opened():
    tenant = make_tenant("t_cf_status_default")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        f = ClearanceFile.objects.create(client=client, currency="TZS")
        assert f.file_status == "Opened"


def test_assign_sets_workflow_status_assigned():
    tenant = make_tenant("t_cf_assign_status")
    with schema_context(tenant.schema_name):
        holder = User.objects.create_user(username="holder", email="holder@example.com", password="x")
        client = Client.objects.create(name="Acme")
        f = ClearanceFile.objects.create(client=client, currency="TZS", file_status="Opened")
        f.assign(holder)
        f.refresh_from_db()
        assert f.file_status == "Assigned"
        assert f.assigned_to_id == holder.id


def test_record_operational_status_before_assignment_requires_declaration_hod():
    tenant = make_tenant("t_cf_op_status_gate")
    owner = make_user("cf_op_owner", tenant, role="owner")
    member = make_user("cf_op_member", tenant, role="staff")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        f = ClearanceFile.objects.create(client=client, currency="TZS")
        status = ClearanceStatusCatalog.internal.first()
        assert status is not None

        with pytest.raises(ValueError, match="Declaration HOD"):
            ClearanceOperationalStatusService.record_status(
                f, member, tenant, status_id=status.id,
            )

        event = ClearanceOperationalStatusService.record_status(
            f, owner, tenant, status_id=status.id,
        )
        assert event.status_id == status.id
        assert ClearanceOperationalStatusEvent.objects.filter(file=f).count() == 1


def test_clearance_file_list_exposes_latest_clearance_status():
    tenant = make_tenant("t_cf_list_latest")
    owner = make_user("cf_list_owner", tenant, role="owner")
    with schema_context(tenant.schema_name):
        client = Client.objects.create(name="Acme")
        f = ClearanceFile.objects.create(client=client, currency="TZS", file_status="Assigned")
        status = ClearanceStatusCatalog.internal.filter(name="RELEASED", department_type="Declaration").first()
        ClearanceOperationalStatusEvent.objects.create(file=f, status=status, changed_by=owner)

        req = APIRequestFactory().get("/")
        req.tenant = tenant
        force_authenticate(req, user=owner)
        resp = ClearanceFileViewSet.as_view({"get": "list"})(req)
        assert resp.status_code == 200
        row = next(item for item in resp.data["results"] if item["id"] == str(f.id))
        assert row["file_status"] == "Assigned"
        assert row["latest_clearance_status"] == "RELEASED"


def test_new_tenant_gets_thosma_status_catalog():
    tenant = make_tenant("t_cf_status_seed")
    with schema_context(tenant.schema_name):
        names = set(
            ClearanceStatusCatalog.internal.filter(department_type="Declaration").values_list("name", flat=True)
        )
        assert {"AWAIT ASSESSMENT", "ASSESSMENT ISSUED", "ASSESSMENT ISSUED ACCEPTED", "RELEASED"} <= names
        ops = set(
            ClearanceStatusCatalog.internal.filter(department_type="Operation").values_list("name", flat=True)
        )
        assert {"UNDER VERIFICATION", "RELEASED AWAIT DELIVERY", "DELIVERED"} <= ops
        finance = list(
            ClearanceStatusCatalog.internal.filter(department_type="Finance")
            .order_by("sort_order")
            .values_list("name", flat=True)
        )
        assert finance[:3] == ["PENDING", "APPROVED", "REJECTED"]

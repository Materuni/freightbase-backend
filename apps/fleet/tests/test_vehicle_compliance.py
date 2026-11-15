"""Module 4 / Phase B -- vehicle compliance & service workflow.
VehicleInsurance, VehicleFine, ServiceType/VehicleService, VehicleNote --
all confirmed as real, separate, live models in thosmamis_backend (the
correct Thosmamis reference repo; an earlier, wrong-repo pass at this
phase merged Insurance/Fine/Service into one model and dropped Notes
entirely -- see rules.md)."""
from datetime import date, timedelta
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.fleet.models import Vehicle, VehicleInsurance, VehicleFine, ServiceType, VehicleService, VehicleNote
from apps.fleet.views.vehicle_insurance import VehicleInsuranceViewSet
from apps.fleet.views.vehicle_fine import VehicleFineViewSet
from apps.fleet.views.vehicle_service import VehicleServiceViewSet
from apps.fleet.views.vehicle_note import VehicleNoteViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, status="active")
    return user


def make_vehicle(**kwargs):
    defaults = dict(name="Truck 1", plate_number=f"T{Vehicle.objects.count() + 1:04d}", vehicle_type="truck")
    defaults.update(kwargs)
    return Vehicle.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- VehicleInsurance ----------------------------------------------------

def test_owner_can_create_insurance():
    tenant = make_tenant("t_vins_create")
    owner = make_user("vins_owner1", tenant, role="owner")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        resp = call(VehicleInsuranceViewSet, {"post": "create"}, owner, tenant, data={
            "vehicle": str(vehicle.id), "insurance_type": "horse", "insurance_provider": "Jubilee",
            "policy_number": "POL-001", "insurance_start_date": "2026-01-01",
            "insurance_expiry_date": str(date.today() + timedelta(days=5)), "insurance_amount": "500",
        })
        assert resp.status_code == 201, resp.data


def test_regular_staff_cannot_create_insurance():
    tenant = make_tenant("t_vins_denied")
    staff = make_user("vins_staff1", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        resp = call(VehicleInsuranceViewSet, {"post": "create"}, staff, tenant, data={
            "vehicle": str(vehicle.id), "insurance_type": "horse", "insurance_provider": "Jubilee",
            "policy_number": "POL-002", "insurance_start_date": "2026-01-01",
            "insurance_expiry_date": "2026-12-31", "insurance_amount": "500",
        })
        assert resp.status_code == 403


def test_insurance_expiry_warning_levels():
    tenant = make_tenant("t_vins_warning")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        expired = VehicleInsurance.objects.create(
            vehicle=vehicle, insurance_type="horse", insurance_provider="X", policy_number="P1",
            insurance_start_date=date.today() - timedelta(days=400),
            insurance_expiry_date=date.today() - timedelta(days=1), insurance_amount=Decimal("100"),
        )
        critical = VehicleInsurance.objects.create(
            vehicle=vehicle, insurance_type="horse", insurance_provider="X", policy_number="P2",
            insurance_start_date=date.today(), insurance_expiry_date=date.today() + timedelta(days=3),
            insurance_amount=Decimal("100"),
        )
        assert expired.is_expired() is True
        assert expired.get_expiry_warning_level() == "expired"
        assert critical.get_expiry_warning_level() == "critical"


def test_mark_insurance_paid():
    tenant = make_tenant("t_vins_paid")
    owner = make_user("vins_owner2", tenant, role="owner")
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        ins = VehicleInsurance.objects.create(
            vehicle=vehicle, insurance_type="horse", insurance_provider="X", policy_number="P3",
            insurance_start_date=date.today(), insurance_expiry_date=date.today() + timedelta(days=90),
            insurance_amount=Decimal("100"),
        )
        resp = call(VehicleInsuranceViewSet, {"post": "mark_paid"}, owner, tenant, pk=ins.id)
        assert resp.status_code == 200, resp.data
        ins.refresh_from_db()
        assert ins.is_paid is True


# -- VehicleFine -----------------------------------------------------------

def test_pay_fine_debits_branch():
    tenant = make_tenant("t_vfine_pay")
    owner = make_user("vfine_owner1", tenant, role="owner")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQF1", balance_tzs=Decimal("10000"))
        vehicle = make_vehicle()
        fine = VehicleFine.objects.create(
            vehicle=vehicle, fine_date=date.today(), violation_type="Speeding",
            fine_number="FN-001", fine_amount=Decimal("500"),
        )
        resp = call(VehicleFineViewSet, {"post": "pay"}, owner, tenant, pk=fine.id, data={"branch": str(branch.id)})
        assert resp.status_code == 200, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9500")
        fine.refresh_from_db()
        assert fine.payment_status == "paid"


def test_pay_fine_denied_for_regular_staff():
    tenant = make_tenant("t_vfine_denied")
    staff = make_user("vfine_staff1", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQF2", balance_tzs=Decimal("10000"))
        vehicle = make_vehicle()
        fine = VehicleFine.objects.create(
            vehicle=vehicle, fine_date=date.today(), violation_type="Speeding",
            fine_number="FN-002", fine_amount=Decimal("500"),
        )
        resp = call(VehicleFineViewSet, {"post": "pay"}, staff, tenant, pk=fine.id, data={"branch": str(branch.id)})
        assert resp.status_code == 403


def test_cannot_pay_already_paid_fine():
    tenant = make_tenant("t_vfine_double_pay")
    owner = make_user("vfine_owner2", tenant, role="owner")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQF3", balance_tzs=Decimal("10000"))
        vehicle = make_vehicle()
        fine = VehicleFine.objects.create(
            vehicle=vehicle, fine_date=date.today(), violation_type="Speeding",
            fine_number="FN-003", fine_amount=Decimal("500"), payment_status="paid", fine_status="paid",
        )
        resp = call(VehicleFineViewSet, {"post": "pay"}, owner, tenant, pk=fine.id, data={"branch": str(branch.id)})
        assert resp.status_code == 400


# -- ServiceType / VehicleService --------------------------------------------

def test_verify_approve_pay_service_workflow():
    tenant = make_tenant("t_vsvc_workflow")
    owner = make_user("vsvc_owner1", tenant, role="owner")
    staff = make_user("vsvc_staff1", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQS1", balance_tzs=Decimal("10000"))
        vehicle = make_vehicle()
        service = VehicleService.objects.create(
            vehicle=vehicle, service_date=date.today(), service_description="Oil change",
            service_cost=Decimal("300"), created_by=staff,
        )

        verify_resp = call(VehicleServiceViewSet, {"post": "verify"}, owner, tenant, pk=service.id)
        assert verify_resp.status_code == 200, verify_resp.data
        assert verify_resp.data["is_verified"] is True

        approve_resp = call(VehicleServiceViewSet, {"post": "approve"}, owner, tenant, pk=service.id)
        assert approve_resp.status_code == 200, approve_resp.data
        assert approve_resp.data["approval_status"] == "approved"

        pay_resp = call(VehicleServiceViewSet, {"post": "pay"}, owner, tenant, pk=service.id, data={"branch": str(branch.id)})
        assert pay_resp.status_code == 200, pay_resp.data
        assert pay_resp.data["payment_status"] == "paid"
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9700")


def test_cannot_pay_service_before_approval():
    tenant = make_tenant("t_vsvc_pay_unapproved")
    owner = make_user("vsvc_owner2", tenant, role="owner")
    staff = make_user("vsvc_staff2", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQS2", balance_tzs=Decimal("10000"))
        vehicle = make_vehicle()
        service = VehicleService.objects.create(
            vehicle=vehicle, service_date=date.today(), service_description="Tire replacement",
            service_cost=Decimal("300"), created_by=staff,
        )
        resp = call(VehicleServiceViewSet, {"post": "pay"}, owner, tenant, pk=service.id, data={"branch": str(branch.id)})
        assert resp.status_code == 400


def test_service_partial_payment():
    tenant = make_tenant("t_vsvc_partial")
    owner = make_user("vsvc_owner3", tenant, role="owner")
    staff = make_user("vsvc_staff3", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQS3", balance_tzs=Decimal("10000"))
        vehicle = make_vehicle()
        service = VehicleService.objects.create(
            vehicle=vehicle, service_date=date.today(), service_description="Engine repair",
            service_cost=Decimal("1000"), created_by=staff,
        )
        service.approve(owner)
        resp = call(VehicleServiceViewSet, {"post": "pay"}, owner, tenant, pk=service.id, data={"branch": str(branch.id), "amount": "400"})
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "partially_paid"


def test_next_service_due_date_computed_on_save():
    tenant = make_tenant("t_vsvc_due_date")
    staff = make_user("vsvc_staff4", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        service_date = date.today()
        service = VehicleService.objects.create(
            vehicle=vehicle, service_date=service_date, service_description="Brake check",
            service_cost=Decimal("100"), created_by=staff,
        )
        assert service.next_service_due_date == service_date + timedelta(days=30)


def test_service_type_crud():
    tenant = make_tenant("t_stype_crud")
    with schema_context(tenant.schema_name):
        st = ServiceType.objects.create(name="Maintenance", code="MAINTENANCE")
        assert ServiceType.objects.filter(code="MAINTENANCE").exists()


# -- VehicleNote -------------------------------------------------------------

def test_acknowledge_then_resolve_note():
    tenant = make_tenant("t_vnote_workflow")
    staff = make_user("vnote_staff1", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        note = VehicleNote.objects.create(vehicle=vehicle, description="Brake noise reported", created_by=staff)

        ack_resp = call(VehicleNoteViewSet, {"post": "acknowledge"}, staff, tenant, pk=note.id)
        assert ack_resp.status_code == 200, ack_resp.data
        assert ack_resp.data["resolution_status"] == "acknowledged"

        resolve_resp = call(VehicleNoteViewSet, {"post": "resolve"}, staff, tenant, pk=note.id, data={"resolution_notes": "Fixed"})
        assert resolve_resp.status_code == 200, resolve_resp.data
        assert resolve_resp.data["resolution_status"] == "resolved"


def test_cannot_resolve_already_resolved_note():
    tenant = make_tenant("t_vnote_double_resolve")
    staff = make_user("vnote_staff2", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        note = VehicleNote.objects.create(
            vehicle=vehicle, description="Incident", created_by=staff, resolution_status="resolved",
        )
        resp = call(VehicleNoteViewSet, {"post": "resolve"}, staff, tenant, pk=note.id)
        assert resp.status_code == 400


def test_any_tenant_member_can_create_note():
    """Matches Thosmamis's own design intent -- no MD/HOD gate on notes."""
    tenant = make_tenant("t_vnote_create")
    staff = make_user("vnote_staff3", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        resp = call(VehicleNoteViewSet, {"post": "create"}, staff, tenant, data={
            "vehicle": str(vehicle.id), "description": "All good on inspection", "category": "information",
        })
        assert resp.status_code == 201, resp.data


# -- Compliance summary ------------------------------------------------------

def test_compliance_summary_spans_service_insurance_and_fines():
    tenant = make_tenant("t_compliance_summary")
    owner = make_user("summary_owner1", tenant, role="owner")
    staff = make_user("summary_staff1", tenant)
    with schema_context(tenant.schema_name):
        vehicle = make_vehicle()
        VehicleService.objects.create(
            vehicle=vehicle, service_date=date.today(), service_description="Oil change",
            service_cost=Decimal("200"), created_by=staff,
        )
        VehicleInsurance.objects.create(
            vehicle=vehicle, insurance_type="horse", insurance_provider="X", policy_number="P9",
            insurance_start_date=date.today(), insurance_expiry_date=date.today() + timedelta(days=5),
            insurance_amount=Decimal("100"),
        )
        VehicleFine.objects.create(
            vehicle=vehicle, fine_date=date.today(), violation_type="Overloading",
            fine_number="FN-009", fine_amount=Decimal("300"),
        )

        resp = call(VehicleServiceViewSet, {"get": "compliance_summary"}, owner, tenant, data={"vehicle": str(vehicle.id)})
        assert resp.status_code == 200, resp.data
        assert Decimal(resp.data["service"]["total_cost"]) == Decimal("200")
        assert resp.data["insurance"]["active_count"] == 1
        assert resp.data["insurance"]["expired_or_expiring_count"] == 1
        assert Decimal(resp.data["fines"]["total_amount"]) == Decimal("300")


# -- Cross-tenant isolation ----------------------------------------------------

def test_vehicle_compliance_models_isolated_across_tenants():
    tenant_a = make_tenant("t_compliance_iso_a")
    tenant_b = make_tenant("t_compliance_iso_b")
    with schema_context(tenant_a.schema_name):
        vehicle = make_vehicle()
        VehicleInsurance.objects.create(
            vehicle=vehicle, insurance_type="horse", insurance_provider="X", policy_number="ISO1",
            insurance_start_date=date.today(), insurance_expiry_date=date.today() + timedelta(days=30),
            insurance_amount=Decimal("100"),
        )
        assert VehicleInsurance.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert VehicleInsurance.objects.count() == 0


def test_cancel_service_payment_reverses_every_partial_payment():
    tenant = make_tenant("t_vsvc_cancel")
    owner = make_user("vsvc_owner_c", tenant, role="owner")
    staff = make_user("vsvc_staff_c", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="HQSC", balance_tzs=Decimal("10000"))
        service = VehicleService.objects.create(
            vehicle=make_vehicle(), service_date=date.today(), service_description="Brakes",
            service_cost=Decimal("300"), created_by=staff,
        )
        call(VehicleServiceViewSet, {"post": "verify"}, owner, tenant, pk=service.id)
        call(VehicleServiceViewSet, {"post": "approve"}, owner, tenant, pk=service.id)
        call(VehicleServiceViewSet, {"post": "pay"}, owner, tenant, pk=service.id, data={"branch": str(branch.id), "amount": "100"})
        call(VehicleServiceViewSet, {"post": "pay"}, owner, tenant, pk=service.id, data={"branch": str(branch.id), "amount": "50"})
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9850")

        no_reason = call(VehicleServiceViewSet, {"post": "cancel_payment"}, owner, tenant, pk=service.id, data={})
        assert no_reason.status_code == 400
        resp = call(VehicleServiceViewSet, {"post": "cancel_payment"}, owner, tenant, pk=service.id, data={"reason": "Wrong vehicle"})
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "not_paid"
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("10000")
        again = call(VehicleServiceViewSet, {"post": "cancel_payment"}, owner, tenant, pk=service.id, data={"reason": "x"})
        assert again.status_code == 400

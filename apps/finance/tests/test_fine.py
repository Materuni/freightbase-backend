"""Module 5 / Phase B -- Fine: HR/disciplinary fines paid via salary
deduction only, distinct from fleet.VehicleFine. Matches Thosmamis's live
`Fine` (read in full against thosmamis_backend)."""
from datetime import date
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.finance.models import DeductionPayment, Fine
from apps.finance.views.fine import FineViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_fine(**kwargs):
    defaults = dict(amount=Decimal("60000"), currency="TZS", start_date=date(2026, 1, 1), fine_term_months=3, description="Late arrival")
    defaults.update(kwargs)
    return Fine.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_finance_can_create_fine():
    tenant = make_tenant("t_fine_create")
    finance_user = make_user("fine_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("fine_emp1", tenant)
        resp = call(FineViewSet, {"post": "create"}, finance_user, tenant, data={
            "employee": str(employee.id), "amount": "60000", "currency": "TZS",
            "start_date": "2026-01-01", "fine_term_months": 3, "description": "Late arrival",
        })
        assert resp.status_code == 201, resp.data


def test_regular_staff_cannot_create_fine():
    tenant = make_tenant("t_fine_denied")
    staff = make_user("fine_staff1", tenant)
    with schema_context(tenant.schema_name):
        employee = make_user("fine_emp2", tenant)
        resp = call(FineViewSet, {"post": "create"}, staff, tenant, data={
            "employee": str(employee.id), "amount": "60000", "currency": "TZS",
            "start_date": "2026-01-01", "fine_term_months": 3, "description": "Late arrival",
        })
        assert resp.status_code == 403


def test_end_date_computed_on_save():
    tenant = make_tenant("t_fine_enddate")
    with schema_context(tenant.schema_name):
        employee = make_user("fine_emp3", tenant)
        fine = make_fine(employee=employee, start_date=date(2026, 1, 10), fine_term_months=2)
        assert fine.end_date == date(2026, 3, 10)


def test_deduction_payment_updates_fine_balance():
    tenant = make_tenant("t_fine_deduction")
    with schema_context(tenant.schema_name):
        employee = make_user("fine_emp4", tenant)
        fine = make_fine(employee=employee, amount=Decimal("60000"))
        DeductionPayment.objects.create(fine=fine, employee=employee, amount=Decimal("20000"), payment_date=date.today())
        fine.refresh_from_db()
        assert fine.payment_status == "partially_paid"
        assert fine.get_remaining_balance() == Decimal("40000")

        DeductionPayment.objects.create(fine=fine, employee=employee, amount=Decimal("40000"), payment_date=date.today())
        fine.refresh_from_db()
        assert fine.payment_status == "paid"


def test_finance_can_pause_deduction():
    tenant = make_tenant("t_fine_pause")
    finance_user = make_user("fine_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("fine_emp5", tenant)
        fine = make_fine(employee=employee)
        resp = call(FineViewSet, {"post": "deduction_status"}, finance_user, tenant, pk=fine.id, data={"deduction_status": "paused"})
        assert resp.status_code == 200, resp.data
        assert resp.data["deduction_status"] == "paused"


def test_paid_fine_can_only_move_to_cancelled():
    tenant = make_tenant("t_fine_paid_status")
    finance_user = make_user("fine_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("fine_emp6", tenant)
        fine = make_fine(employee=employee, payment_status="paid")
        resp = call(FineViewSet, {"post": "deduction_status"}, finance_user, tenant, pk=fine.id, data={"deduction_status": "paused"})
        assert resp.status_code == 400


def test_fines_isolated_across_tenants():
    tenant_a = make_tenant("t_fine_iso_a")
    tenant_b = make_tenant("t_fine_iso_b")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("fine_iso_emp_a", tenant_a)
        make_fine(employee=employee_a)
        assert Fine.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert Fine.objects.count() == 0

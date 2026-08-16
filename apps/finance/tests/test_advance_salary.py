"""Module 5 / Phase B -- AdvanceSalaryRequest: employee-initiated,
Management-only (Owner/Admin) approval, Finance-only payment marking.
Matches Thosmamis's live `AdvanceSalaryRequest` (read in full against
thosmamis_backend)."""
from datetime import date
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.finance.models import AdvanceSalaryRequest
from apps.finance.views.advance_salary import AdvanceSalaryRequestViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_advance(**kwargs):
    defaults = dict(amount=Decimal("50000"), currency="TZS", request_date=date(2026, 1, 5), description="Emergency")
    defaults.update(kwargs)
    return AdvanceSalaryRequest.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def test_any_tenant_member_can_request_advance():
    tenant = make_tenant("t_adv_create")
    staff = make_user("adv_staff1", tenant)
    with schema_context(tenant.schema_name):
        resp = call(AdvanceSalaryRequestViewSet, {"post": "create"}, staff, tenant, data={
            "employee": str(staff.id), "amount": "50000", "currency": "TZS",
            "request_date": "2026-01-05", "description": "Emergency",
        })
        assert resp.status_code == 201, resp.data


def test_owner_can_approve_advance():
    tenant = make_tenant("t_adv_approve")
    owner = make_user("adv_owner1", tenant, role="owner")
    with schema_context(tenant.schema_name):
        employee = make_user("adv_emp1", tenant)
        advance = make_advance(employee=employee)
        resp = call(AdvanceSalaryRequestViewSet, {"post": "approve"}, owner, tenant, pk=advance.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["approval_status"] == "approved"


def test_hod_cannot_approve_advance():
    """Advance approval is Management-only, distinct from Salary's
    Owner-or-HOD tier."""
    tenant = make_tenant("t_adv_hod_denied")
    hod = make_user("adv_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        employee = make_user("adv_emp2", tenant)
        advance = make_advance(employee=employee)
        resp = call(AdvanceSalaryRequestViewSet, {"post": "approve"}, hod, tenant, pk=advance.id)
        assert resp.status_code == 403


def test_finance_cannot_approve_advance():
    tenant = make_tenant("t_adv_finance_denied")
    finance_user = make_user("adv_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("adv_emp3", tenant)
        advance = make_advance(employee=employee)
        resp = call(AdvanceSalaryRequestViewSet, {"post": "approve"}, finance_user, tenant, pk=advance.id)
        assert resp.status_code == 403


def test_finance_can_mark_approved_advance_paid():
    tenant = make_tenant("t_adv_pay")
    owner = make_user("adv_owner2", tenant, role="owner")
    finance_user = make_user("adv_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("adv_emp4", tenant)
        advance = make_advance(employee=employee)
        advance.approve(approved_by=owner)

        resp = call(AdvanceSalaryRequestViewSet, {"post": "mark_paid"}, finance_user, tenant, pk=advance.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "paid"


def test_cannot_mark_paid_before_approval():
    tenant = make_tenant("t_adv_pay_unapproved")
    finance_user = make_user("adv_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("adv_emp5", tenant)
        advance = make_advance(employee=employee)
        resp = call(AdvanceSalaryRequestViewSet, {"post": "mark_paid"}, finance_user, tenant, pk=advance.id)
        assert resp.status_code == 400


def test_advances_isolated_across_tenants():
    tenant_a = make_tenant("t_adv_iso_a")
    tenant_b = make_tenant("t_adv_iso_b")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("adv_iso_emp_a", tenant_a)
        make_advance(employee=employee_a)
        assert AdvanceSalaryRequest.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert AdvanceSalaryRequest.objects.count() == 0

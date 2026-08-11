"""Module 1 / Phase E -- leave requests: two-step approve-then-pay
workflow, role-scoped visibility, overlap validation. Matches Thosmamis's
live `LeaveRequest` (`apps/accounts/models/leave_request.py`, read in
full against thosmamis_backend). Lives in `apps.finance`, not
`apps.accounts` -- see the model's own docstring for why."""
from datetime import date, timedelta
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.finance.models import LeaveRequest
from apps.finance.views.leave_request import LeaveRequestViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_leave(**kwargs):
    defaults = dict(start_date=date(2026, 3, 1), end_date=date(2026, 3, 5), reason="Annual leave")
    defaults.update(kwargs)
    return LeaveRequest.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- number_of_days + validation --------------------------------------------

def test_number_of_days_computed_inclusive():
    tenant = make_tenant("t_lr_days")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp1", tenant)
        leave = make_leave(employee=employee, start_date=date(2026, 3, 1), end_date=date(2026, 3, 5))
        assert leave.number_of_days == 5


def test_cannot_create_overlapping_approved_leave():
    tenant = make_tenant("t_lr_overlap")
    staff = make_user("lr_staff1", tenant)
    with schema_context(tenant.schema_name):
        make_leave(employee=staff, start_date=date(2026, 3, 1), end_date=date(2026, 3, 10), approval_status="approved")
        resp = call(LeaveRequestViewSet, {"post": "create"}, staff, tenant, data={
            "employee": str(staff.id), "start_date": "2026-03-05", "end_date": "2026-03-15", "reason": "Overlap test",
        })
        assert resp.status_code == 400


def test_end_date_before_start_date_rejected():
    tenant = make_tenant("t_lr_bad_dates")
    staff = make_user("lr_staff2", tenant)
    with schema_context(tenant.schema_name):
        resp = call(LeaveRequestViewSet, {"post": "create"}, staff, tenant, data={
            "employee": str(staff.id), "start_date": "2026-03-10", "end_date": "2026-03-01", "reason": "Bad dates",
        })
        assert resp.status_code == 400


# -- role-scoped visibility --------------------------------------------------

def test_regular_staff_sees_only_own_requests():
    tenant = make_tenant("t_lr_visibility")
    with schema_context(tenant.schema_name):
        staff_a = make_user("lr_vis_a", tenant)
        staff_b = make_user("lr_vis_b", tenant)
        make_leave(employee=staff_a)
        make_leave(employee=staff_b)

        resp = call(LeaveRequestViewSet, {"get": "list"}, staff_a, tenant)
        assert resp.status_code == 200, resp.data
        results = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        assert len(results) == 1
        assert results[0]["employee"] == staff_a.id


def test_hod_sees_all_requests():
    tenant = make_tenant("t_lr_hod_visibility")
    with schema_context(tenant.schema_name):
        hod = make_user("lr_hod1", tenant, archetype="hod")
        staff_a = make_user("lr_vis_c", tenant)
        staff_b = make_user("lr_vis_d", tenant)
        make_leave(employee=staff_a)
        make_leave(employee=staff_b)

        resp = call(LeaveRequestViewSet, {"get": "list"}, hod, tenant)
        results = resp.data["results"] if isinstance(resp.data, dict) else resp.data
        assert len(results) == 2


# -- approve / reject ---------------------------------------------------------

def test_hod_can_approve_pending_leave():
    tenant = make_tenant("t_lr_approve")
    hod = make_user("lr_hod2", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp2", tenant)
        leave = make_leave(employee=employee)
        resp = call(LeaveRequestViewSet, {"post": "approve"}, hod, tenant, pk=leave.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["approval_status"] == "approved"


def test_regular_staff_cannot_approve_leave():
    tenant = make_tenant("t_lr_approve_denied")
    staff = make_user("lr_staff3", tenant)
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp3", tenant)
        leave = make_leave(employee=employee)
        resp = call(LeaveRequestViewSet, {"post": "approve"}, staff, tenant, pk=leave.id)
        assert resp.status_code == 403


def test_reject_requires_reason():
    tenant = make_tenant("t_lr_reject_reason")
    hod = make_user("lr_hod3", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp4", tenant)
        leave = make_leave(employee=employee)
        resp = call(LeaveRequestViewSet, {"post": "reject"}, hod, tenant, pk=leave.id)
        assert resp.status_code == 400


def test_cannot_approve_already_decided_leave():
    tenant = make_tenant("t_lr_double_decide")
    hod = make_user("lr_hod4", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp5", tenant)
        leave = make_leave(employee=employee, approval_status="rejected")
        resp = call(LeaveRequestViewSet, {"post": "approve"}, hod, tenant, pk=leave.id)
        assert resp.status_code == 400


# -- payment: real branch debit, currency honored ----------------------------

def test_finance_can_pay_approved_paid_leave_debits_branch():
    tenant = make_tenant("t_lr_pay")
    finance_user = make_user("lr_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LRHQ1", balance_tzs=Decimal("5000000"))
        employee = make_user("lr_emp6", tenant)
        leave = make_leave(employee=employee, approval_status="approved", amount=Decimal("300000"), currency="TZS")

        resp = call(LeaveRequestViewSet, {"post": "pay"}, finance_user, tenant, pk=leave.id, data={"branch": str(branch.id)})
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "paid"
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("4700000")


def test_pay_honors_leave_currency_not_hardcoded_tzs():
    """Real bug fixed vs. Thosmamis: mark_as_paid() there hardcodes TZS
    regardless of the leave's actual currency. Freightbase's LeaveRequest
    has a real currency field and debits that currency specifically."""
    tenant = make_tenant("t_lr_pay_currency")
    finance_user = make_user("lr_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LRHQ2", balance_usd=Decimal("10000"), balance_tzs=Decimal("5000000"))
        employee = make_user("lr_emp7", tenant)
        leave = make_leave(employee=employee, approval_status="approved", amount=Decimal("500"), currency="USD")

        resp = call(LeaveRequestViewSet, {"post": "pay"}, finance_user, tenant, pk=leave.id, data={"branch": str(branch.id)})
        assert resp.status_code == 200, resp.data
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("9500")
        assert branch.balance_tzs == Decimal("5000000")


def test_cannot_pay_unapproved_leave():
    tenant = make_tenant("t_lr_pay_unapproved")
    finance_user = make_user("lr_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LRHQ3", balance_tzs=Decimal("5000000"))
        employee = make_user("lr_emp8", tenant)
        leave = make_leave(employee=employee, amount=Decimal("300000"))
        resp = call(LeaveRequestViewSet, {"post": "pay"}, finance_user, tenant, pk=leave.id, data={"branch": str(branch.id)})
        assert resp.status_code == 400


def test_unpaid_leave_pay_does_not_require_branch():
    """amount=0 (unpaid leave) has nothing to disburse -- matches
    Thosmamis's `if self.amount > 0 and self.branch:` guard."""
    tenant = make_tenant("t_lr_pay_zero")
    finance_user = make_user("lr_fin4", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp9", tenant)
        leave = make_leave(employee=employee, approval_status="approved", amount=Decimal("0"))
        resp = call(LeaveRequestViewSet, {"post": "pay"}, finance_user, tenant, pk=leave.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "paid"


def test_owner_hod_cannot_pay_leave():
    tenant = make_tenant("t_lr_pay_denied")
    hod = make_user("lr_hod5", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LRHQ4", balance_tzs=Decimal("5000000"))
        employee = make_user("lr_emp10", tenant)
        leave = make_leave(employee=employee, approval_status="approved", amount=Decimal("300000"))
        resp = call(LeaveRequestViewSet, {"post": "pay"}, hod, tenant, pk=leave.id, data={"branch": str(branch.id)})
        assert resp.status_code == 403


# -- self-service + admin lists -----------------------------------------------

def test_mine_scoped_to_employee():
    tenant = make_tenant("t_lr_mine")
    with schema_context(tenant.schema_name):
        staff_a = make_user("lr_mine_a", tenant)
        staff_b = make_user("lr_mine_b", tenant)
        make_leave(employee=staff_a)
        make_leave(employee=staff_b)

        resp = call(LeaveRequestViewSet, {"get": "mine"}, staff_a, tenant)
        assert len(resp.data) == 1
        assert resp.data[0]["employee"] == staff_a.id


def test_pending_approvals_lists_only_pending():
    tenant = make_tenant("t_lr_pending_list")
    hod = make_user("lr_hod6", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp11", tenant)
        make_leave(employee=employee, approval_status="pending")
        make_leave(employee=employee, start_date=date(2026, 4, 1), end_date=date(2026, 4, 5), approval_status="approved")

        resp = call(LeaveRequestViewSet, {"get": "pending_approvals"}, hod, tenant)
        assert len(resp.data) == 1


def test_approved_unpaid_list():
    tenant = make_tenant("t_lr_approved_unpaid")
    finance_user = make_user("lr_fin5", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("lr_emp12", tenant)
        make_leave(employee=employee, approval_status="approved", payment_status="not_paid")
        make_leave(employee=employee, start_date=date(2026, 4, 1), end_date=date(2026, 4, 5), approval_status="approved", payment_status="paid")

        resp = call(LeaveRequestViewSet, {"get": "approved_unpaid"}, finance_user, tenant)
        assert len(resp.data) == 1


# -- cross-tenant isolation ---------------------------------------------------

def test_leave_requests_isolated_across_tenants():
    tenant_a = make_tenant("t_lr_iso_a")
    tenant_b = make_tenant("t_lr_iso_b")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("lr_iso_emp_a", tenant_a)
        make_leave(employee=employee_a)
        assert LeaveRequest.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert LeaveRequest.objects.count() == 0

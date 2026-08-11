"""Module 5 / Phase C -- salary deduction estimate + employee self-service
list views (MySalariesView/MyLoansView/GuarantorLoansView-equivalent).
Matches Thosmamis's live view surface (loan_views.py:57-85,
salary_views.py:288-296) except the estimate itself, which Thosmamis's own
`User.salary_estimate()` leaves entirely stubbed (loan/fine/advance lines
commented out) -- wired for real here since Phase B's models make it
trivial, see Salary.estimate_deductions_for()'s docstring."""
from datetime import date
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.finance.models import Loan, Salary
from apps.finance.views.loan import LoanViewSet
from apps.finance.views.salary import SalaryViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def _fully_approved_paid_loan(employee, guarantor, hod, accountant, management, **kwargs):
    defaults = dict(employee=employee, guarantor=guarantor, amount=Decimal("300000"), start_date=date(2020, 1, 1), loan_term_months=3)
    defaults.update(kwargs)
    loan = Loan.objects.create(**defaults)
    loan.approve_at_level(level="guarantor", action="approve", user=guarantor)
    loan.approve_at_level(level="hod", action="approve", user=hod)
    loan.approve_at_level(level="accountant", action="approve", user=accountant)
    loan.approve_at_level(level="management", action="approve", user=management)
    loan.refresh_from_db()
    loan.payment_status = "paid"
    loan.save()
    return loan


# -- deduction estimate -------------------------------------------------------

def test_estimate_deductions_matches_calculate_deductions():
    tenant = make_tenant("t_ss_estimate")
    with schema_context(tenant.schema_name):
        employee = make_user("ss_emp1", tenant)
        guarantor = make_user("ss_guar1", tenant)
        hod = make_user("ss_hod1", tenant, archetype="hod")
        accountant = make_user("ss_acc1", tenant, archetype="finance")
        management = make_user("ss_mgmt1", tenant, role="owner")
        _fully_approved_paid_loan(employee, guarantor, hod, accountant, management)  # 300000/3 = 100000/mo

        result = Salary.estimate_deductions_for(employee)
        assert Decimal(result["deductions"]) == Decimal("100000")


def test_estimate_deductions_with_base_salary_computes_net():
    tenant = make_tenant("t_ss_estimate_net")
    with schema_context(tenant.schema_name):
        employee = make_user("ss_emp2", tenant)
        guarantor = make_user("ss_guar2", tenant)
        hod = make_user("ss_hod2", tenant, archetype="hod")
        accountant = make_user("ss_acc2", tenant, archetype="finance")
        management = make_user("ss_mgmt2", tenant, role="owner")
        _fully_approved_paid_loan(employee, guarantor, hod, accountant, management)

        result = Salary.estimate_deductions_for(employee, base_salary=Decimal("1000000"))
        assert result["estimated_net"] == Decimal("900000")


def test_estimate_deductions_zero_when_no_active_loans():
    tenant = make_tenant("t_ss_estimate_zero")
    with schema_context(tenant.schema_name):
        employee = make_user("ss_emp3", tenant)
        result = Salary.estimate_deductions_for(employee)
        assert Decimal(result["deductions"]) == Decimal("0.00")


def test_my_deduction_estimate_endpoint():
    tenant = make_tenant("t_ss_estimate_endpoint")
    with schema_context(tenant.schema_name):
        employee = make_user("ss_emp4", tenant)
        guarantor = make_user("ss_guar3", tenant)
        hod = make_user("ss_hod3", tenant, archetype="hod")
        accountant = make_user("ss_acc3", tenant, archetype="finance")
        management = make_user("ss_mgmt3", tenant, role="owner")
        _fully_approved_paid_loan(employee, guarantor, hod, accountant, management)

        resp = call(SalaryViewSet, {"get": "my_deduction_estimate"}, employee, tenant, data={"base_salary": "1000000"})
        assert resp.status_code == 200, resp.data
        assert Decimal(resp.data["deductions"]) == Decimal("100000")
        assert Decimal(resp.data["estimated_net"]) == Decimal("900000")


# -- self-service scoping ------------------------------------------------------

def test_my_salaries_scoped_to_employee():
    tenant = make_tenant("t_ss_salaries")
    with schema_context(tenant.schema_name):
        employee_a = make_user("ss_sal_a", tenant)
        employee_b = make_user("ss_sal_b", tenant)
        Salary.objects.create(employee=employee_a, month=1, year=2026, base_salary=Decimal("1000000"))
        Salary.objects.create(employee=employee_b, month=1, year=2026, base_salary=Decimal("1000000"))

        resp = call(SalaryViewSet, {"get": "mine"}, employee_a, tenant)
        assert resp.status_code == 200, resp.data
        assert len(resp.data) == 1
        assert resp.data[0]["employee"] == employee_a.id


def test_my_loans_scoped_to_employee():
    tenant = make_tenant("t_ss_loans_mine")
    with schema_context(tenant.schema_name):
        employee_a = make_user("ss_loan_a", tenant)
        employee_b = make_user("ss_loan_b", tenant)
        Loan.objects.create(employee=employee_a, amount=Decimal("100000"), start_date=date(2026, 1, 1), loan_term_months=1)
        Loan.objects.create(employee=employee_b, amount=Decimal("100000"), start_date=date(2026, 1, 1), loan_term_months=1)

        resp = call(LoanViewSet, {"get": "mine"}, employee_a, tenant)
        assert resp.status_code == 200, resp.data
        assert len(resp.data) == 1
        assert resp.data[0]["employee"] == employee_a.id


def test_loans_as_guarantor_scoped_to_guarantor():
    tenant = make_tenant("t_ss_loans_guarantor")
    with schema_context(tenant.schema_name):
        employee = make_user("ss_loan_emp", tenant)
        guarantor_a = make_user("ss_loan_guar_a", tenant)
        guarantor_b = make_user("ss_loan_guar_b", tenant)
        Loan.objects.create(employee=employee, guarantor=guarantor_a, amount=Decimal("100000"), start_date=date(2026, 1, 1), loan_term_months=1)
        Loan.objects.create(employee=employee, guarantor=guarantor_b, amount=Decimal("100000"), start_date=date(2026, 1, 1), loan_term_months=1)

        resp = call(LoanViewSet, {"get": "as_guarantor"}, guarantor_a, tenant)
        assert resp.status_code == 200, resp.data
        assert len(resp.data) == 1
        assert resp.data[0]["guarantor"] == guarantor_a.id


def test_my_salaries_isolated_across_tenants():
    tenant_a = make_tenant("t_ss_sal_iso_a")
    tenant_b = make_tenant("t_ss_sal_iso_b")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("ss_iso_emp_a", tenant_a)
        Salary.objects.create(employee=employee_a, month=1, year=2026, base_salary=Decimal("1000000"))
        resp = call(SalaryViewSet, {"get": "mine"}, employee_a, tenant_a)
        assert len(resp.data) == 1

    with schema_context(tenant_b.schema_name):
        # Same user, different tenant, joined as a member there too -- must
        # see zero salaries from tenant A.
        Membership.objects.create(user=employee_a, tenant=tenant_b, role="staff", status="active")
        resp = call(SalaryViewSet, {"get": "mine"}, employee_a, tenant_b)
        assert resp.status_code == 200
        assert len(resp.data) == 0

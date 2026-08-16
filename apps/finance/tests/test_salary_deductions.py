"""Module 5 / Phase B -- wiring real loan/fine/advance deductions into
Salary. Matches Thosmamis's live `Salary.calculate_deductions()`/
`_apply_payment_deduction_side_effects()` (salary.py:208-280,482-588),
read in full against thosmamis_backend."""
from datetime import date
from decimal import Decimal

from django_tenants.utils import schema_context
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.finance.models import AdvanceSalaryRequest, DeductionPayment, Fine, Loan, LoanPayment, Salary
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def _fully_approved_paid_loan(employee, guarantor, hod, accountant, management, **kwargs):
    defaults = dict(employee=employee, guarantor=guarantor, amount=Decimal("300000"), start_date=date(2026, 1, 1), loan_term_months=3)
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


def test_calculate_deductions_sums_loan_fine_advance():
    tenant = make_tenant("t_sal_ded_calc")
    with schema_context(tenant.schema_name):
        employee = make_user("sd_emp1", tenant)
        guarantor = make_user("sd_guar1", tenant)
        hod = make_user("sd_hod1", tenant, archetype="hod")
        accountant = make_user("sd_acc1", tenant, archetype="finance")
        management = make_user("sd_mgmt1", tenant, role="owner")

        _fully_approved_paid_loan(employee, guarantor, hod, accountant, management)  # 300000 / 3 = 100000/mo
        Fine.objects.create(employee=employee, amount=Decimal("60000"), start_date=date(2026, 1, 1), fine_term_months=3, description="Late")  # 20000/mo
        AdvanceSalaryRequest.objects.create(
            employee=employee, amount=Decimal("30000"), request_date=date(2026, 1, 10), description="Emergency",
            approval_status="approved", payment_status="paid",
        )

        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=Decimal("1000000"))
        total = salary.calculate_deductions()
        assert total == Decimal("150000")  # 100000 loan + 20000 fine + 30000 advance


def test_recalculate_deductions_updates_total_amount():
    tenant = make_tenant("t_sal_ded_recalc")
    with schema_context(tenant.schema_name):
        employee = make_user("sd_emp2", tenant)
        guarantor = make_user("sd_guar2", tenant)
        hod = make_user("sd_hod2", tenant, archetype="hod")
        accountant = make_user("sd_acc2", tenant, archetype="finance")
        management = make_user("sd_mgmt2", tenant, role="owner")
        _fully_approved_paid_loan(employee, guarantor, hod, accountant, management)

        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=Decimal("1000000"))
        salary.recalculate_deductions()
        assert salary.deductions == Decimal("100000")
        assert salary.total_amount == Decimal("900000")


def test_deduction_not_counted_before_loan_start_month():
    tenant = make_tenant("t_sal_ded_future")
    with schema_context(tenant.schema_name):
        employee = make_user("sd_emp3", tenant)
        guarantor = make_user("sd_guar3", tenant)
        hod = make_user("sd_hod3", tenant, archetype="hod")
        accountant = make_user("sd_acc3", tenant, archetype="finance")
        management = make_user("sd_mgmt3", tenant, role="owner")
        _fully_approved_paid_loan(employee, guarantor, hod, accountant, management, start_date=date(2026, 3, 1))

        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=Decimal("1000000"))
        assert salary.calculate_deductions() == Decimal("0.00")


def test_payment_applies_deduction_side_effects():
    tenant = make_tenant("t_sal_ded_apply")
    finance_user = make_user("sd_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SDHQ1", balance_tzs=Decimal("10000000"))
        employee = make_user("sd_emp4", tenant)
        guarantor = make_user("sd_guar4", tenant)
        hod = make_user("sd_hod4", tenant, archetype="hod")
        management = make_user("sd_mgmt4", tenant, role="owner")
        loan = _fully_approved_paid_loan(employee, guarantor, hod, finance_user, management)
        fine = Fine.objects.create(employee=employee, amount=Decimal("60000"), start_date=date(2026, 1, 1), fine_term_months=3, description="Late")
        advance = AdvanceSalaryRequest.objects.create(
            employee=employee, amount=Decimal("30000"), request_date=date(2026, 1, 10), description="Emergency",
            approval_status="approved", payment_status="paid",
        )

        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=Decimal("1000000"))
        salary.recalculate_deductions()
        salary.approve(approved_by=management)
        salary.process_payment(processed_by=finance_user, branch=branch, payment_method="cash")

        assert LoanPayment.objects.filter(loan=loan).count() == 1
        assert LoanPayment.objects.get(loan=loan).amount == Decimal("100000")
        assert DeductionPayment.objects.filter(fine=fine).count() == 1
        assert DeductionPayment.objects.get(fine=fine).amount == Decimal("20000")
        advance.refresh_from_db()
        assert advance.is_deducted is True


def test_payment_side_effects_are_idempotent_on_second_call():
    """Calling _apply_payment_deduction_side_effects() twice for the same
    salary must not double-deduct -- matches Thosmamis's own
    already-recorded-this-month guard."""
    tenant = make_tenant("t_sal_ded_idempotent")
    finance_user = make_user("sd_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("sd_emp5", tenant)
        guarantor = make_user("sd_guar5", tenant)
        hod = make_user("sd_hod5", tenant, archetype="hod")
        management = make_user("sd_mgmt5", tenant, role="owner")
        loan = _fully_approved_paid_loan(employee, guarantor, hod, finance_user, management)

        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=Decimal("1000000"))
        salary._apply_payment_deduction_side_effects(finance_user)
        salary._apply_payment_deduction_side_effects(finance_user)

        assert LoanPayment.objects.filter(loan=loan).count() == 1


def test_cancel_payment_reverses_advance_deducted_flag():
    tenant = make_tenant("t_sal_ded_cancel")
    finance_user = make_user("sd_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SDHQ2", balance_tzs=Decimal("10000000"))
        employee = make_user("sd_emp6", tenant)
        advance = AdvanceSalaryRequest.objects.create(
            employee=employee, amount=Decimal("30000"), request_date=date(2026, 1, 10), description="Emergency",
            approval_status="approved", payment_status="paid",
        )
        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=Decimal("1000000"))
        salary.recalculate_deductions()
        salary.approve(approved_by=finance_user)
        salary.process_payment(processed_by=finance_user, branch=branch, payment_method="cash")
        advance.refresh_from_db()
        assert advance.is_deducted is True

        salary.cancel_payment(cancelled_by=finance_user)
        advance.refresh_from_db()
        assert advance.is_deducted is False

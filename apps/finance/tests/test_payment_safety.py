"""Payment safety (2026-11-15 audit): cancelling a salary voids its loan/fine
deductions; a cash advance is recorded on the branch; a deposit can't be
approved twice."""
from datetime import date
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.branches.models import Branch, BranchTransaction
from apps.branches.views.transaction import BranchTransactionViewSet
from apps.finance.models import AdvanceSalaryRequest, DeductionPayment, Fine, LoanPayment, Salary
from apps.finance.tests.test_salary_deductions import _fully_approved_paid_loan, make_tenant, make_user

pytestmark = pytest.mark.django_db
D = Decimal


def test_cancelled_salary_voids_its_deductions_and_repay_restores_them():
    tenant = make_tenant("t_pay_sal_cancel")
    with schema_context(tenant.schema_name):
        employee = make_user("ps_emp", tenant)
        guarantor = make_user("ps_guar", tenant)
        hod = make_user("ps_hod", tenant, archetype="hod")
        accountant = make_user("ps_acc", tenant, archetype="finance")
        owner = make_user("ps_owner", tenant, role="owner")
        loan = _fully_approved_paid_loan(employee, guarantor, hod, accountant, owner)   # 100000 / month
        fine = Fine.objects.create(employee=employee, amount=D("60000"), start_date=date(2026, 1, 1), fine_term_months=3, description="Late")
        branch = Branch.objects.create(name="HQ", branch_code="HQX", balance_tzs=D("5000000"))
        salary = Salary.objects.create(employee=employee, month=1, year=2026, base_salary=D("1000000"))
        salary.recalculate_deductions()
        salary.approve(approved_by=hod)
        salary.refresh_from_db()
        salary.process_payment(processed_by=accountant, branch=branch, payment_method="cash")
        assert LoanPayment.objects.filter(loan=loan).count() == 1
        assert DeductionPayment.objects.filter(fine=fine).count() == 1

        salary.cancel_payment(cancelled_by=accountant, reason="Wrong month")
        assert LoanPayment.objects.filter(loan=loan).count() == 0          # voided (kept in all_objects)
        assert DeductionPayment.objects.filter(fine=fine).count() == 0
        loan.refresh_from_db()
        assert loan.get_remaining_balance() == D("300000")

        salary.process_payment(processed_by=accountant, branch=branch, payment_method="cash")
        assert LoanPayment.objects.filter(loan=loan).count() == 1


def test_cash_advance_is_debited_from_the_branch_once():
    tenant = make_tenant("t_pay_advance")
    with schema_context(tenant.schema_name):
        employee = make_user("pa_emp", tenant)
        cashier = make_user("pa_cash", tenant, archetype="finance")
        branch = Branch.objects.create(name="Dodoma", branch_code="DOD", balance_tzs=D("200000"))
        adv = AdvanceSalaryRequest.objects.create(employee=employee, amount=D("50000"), request_date=date(2026, 1, 10),
                                                  description="Fees", approval_status="approved", payment_method="cash")
        adv.mark_as_paid(paid_by=cashier, branch=branch, idempotency_key="adv-1")
        AdvanceSalaryRequest.objects.get(pk=adv.pk).mark_as_paid(paid_by=cashier, branch=branch, idempotency_key="adv-1")
        branch.refresh_from_db()
        assert branch.balance_tzs == D("150000")
        txn = BranchTransaction.objects.get(source_object_id=str(adv.id))
        assert txn.transaction_type == "expense" and txn.balance_before == D("200000") and txn.balance_after == D("150000")


def test_deposit_cannot_be_approved_twice():
    tenant = make_tenant("t_pay_dep_twice")
    with schema_context(tenant.schema_name):
        head = make_user("pd_head", tenant, archetype="finance")
        branch = Branch.objects.create(name="Mwanza", branch_code="MWZ", balance_tzs=D("0"))
        dep = BranchTransaction.objects.create(branch=branch, transaction_type="deposit", currency="TZS",
                                               amount=D("1000"), status="Pending", created_by=head)

        def approve():
            req = APIRequestFactory().post("/", {"reason": "ok"}, format="json")
            req.tenant = tenant
            force_authenticate(req, user=head)
            return BranchTransactionViewSet.as_view({"post": "approve"})(req, pk=str(dep.pk))

        assert approve().status_code == 200
        assert approve().status_code in (404, 409)
        branch.refresh_from_db()
        assert branch.balance_tzs == D("1000")


def test_loan_disbursement_cancel_returns_money_and_refuses_after_repayments():
    tenant = make_tenant("t_pay_loan_cancel")
    with schema_context(tenant.schema_name):
        employee = make_user("lc_emp", tenant)
        guarantor = make_user("lc_guar", tenant)
        hod = make_user("lc_hod", tenant, archetype="hod")
        accountant = make_user("lc_acc", tenant, archetype="finance")
        owner = make_user("lc_owner", tenant, role="owner")
        loan = _fully_approved_paid_loan(employee, guarantor, hod, accountant, owner)
        loan.payment_status = "not_paid"
        loan.save()
        branch = Branch.objects.create(name="Lindi", branch_code="LIN", balance_tzs=D("1000000"))
        loan.process_payment(processed_by=accountant, branch=branch, payment_method="cash")
        branch.refresh_from_db()
        assert branch.balance_tzs == D("700000")

        with pytest.raises(ValueError):
            loan.cancel_payment(cancelled_by=accountant, reason="")          # reason required
        loan.cancel_payment(cancelled_by=accountant, reason="Paid the wrong employee")
        branch.refresh_from_db()
        loan.refresh_from_db()
        assert branch.balance_tzs == D("1000000") and loan.payment_status == "not_paid"
        with pytest.raises(ValueError):
            loan.cancel_payment(cancelled_by=accountant, reason="again")      # nothing left to cancel

        loan.process_payment(processed_by=accountant, branch=branch, payment_method="cash")
        LoanPayment.objects.create(loan=loan, amount=D("100000"), payment_date=date(2026, 2, 1), description="Repaid")
        with pytest.raises(ValueError):
            loan.cancel_payment(cancelled_by=accountant, reason="late")       # repayments exist


def test_advance_cancel_refused_once_deducted():
    tenant = make_tenant("t_pay_adv_cancel")
    with schema_context(tenant.schema_name):
        employee = make_user("ac_emp", tenant)
        cashier = make_user("ac_cash", tenant, archetype="finance")
        branch = Branch.objects.create(name="Songea", branch_code="SON", balance_tzs=D("100000"))
        adv = AdvanceSalaryRequest.objects.create(employee=employee, amount=D("40000"), request_date=date(2026, 1, 10),
                                                  description="Fees", approval_status="approved", payment_method="cash")
        adv.mark_as_paid(paid_by=cashier, branch=branch)
        adv.cancel_payment(cancelled_by=cashier, reason="Duplicate")
        branch.refresh_from_db()
        assert branch.balance_tzs == D("100000")
        adv.mark_as_paid(paid_by=cashier, branch=branch)
        AdvanceSalaryRequest.objects.filter(pk=adv.pk).update(is_deducted=True)
        with pytest.raises(ValueError):
            AdvanceSalaryRequest.objects.get(pk=adv.pk).cancel_payment(cancelled_by=cashier, reason="x")
        rev = BranchTransaction.objects.filter(source_object_id=str(adv.id), is_reversal=True)
        assert rev.count() == 1 and rev.first().balance_after - rev.first().balance_before == D("40000")

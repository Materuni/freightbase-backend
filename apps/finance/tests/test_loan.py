"""Module 5 / Phase B -- Loan 4-stage approval (guarantor -> HOD ->
accountant -> management) and disbursement. Matches Thosmamis's live
`Loan`/`LoanApprovalSerializer` (read in full against thosmamis_backend,
the correct reference repo)."""
import threading
import uuid
from datetime import date
from decimal import Decimal

from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.finance.models import Loan, LoanPayment
from apps.finance.views.loan import LoanViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_loan(**kwargs):
    defaults = dict(amount=Decimal("300000"), currency="TZS", start_date=date(2026, 1, 1), loan_term_months=3)
    defaults.update(kwargs)
    return Loan.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


def approve(loan_id, user, tenant, level, action="approve", comment=""):
    return call(LoanViewSet, {"post": "approve"}, user, tenant, pk=loan_id, data={
        "level": level, "action": action, "comment": comment,
    })


# -- end_date auto-computation ----------------------------------------------

def test_end_date_computed_on_save():
    tenant = make_tenant("t_loan_enddate")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp1", tenant)
        loan = make_loan(employee=employee, start_date=date(2026, 1, 15), loan_term_months=3)
        assert loan.end_date == date(2026, 4, 15)


# -- full approval chain ------------------------------------------------------

def test_full_approval_chain_in_order():
    tenant = make_tenant("t_loan_chain")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp2", tenant)
        guarantor = make_user("loan_guar1", tenant)
        hod = make_user("loan_hod1", tenant, archetype="hod")
        accountant = make_user("loan_acc1", tenant, archetype="finance")
        management = make_user("loan_mgmt1", tenant, role="owner")
        loan = make_loan(employee=employee, guarantor=guarantor)

        r1 = approve(loan.id, guarantor, tenant, "guarantor")
        assert r1.status_code == 200, r1.data
        r2 = approve(loan.id, hod, tenant, "hod")
        assert r2.status_code == 200, r2.data
        r3 = approve(loan.id, accountant, tenant, "accountant")
        assert r3.status_code == 200, r3.data
        r4 = approve(loan.id, management, tenant, "management")
        assert r4.status_code == 200, r4.data
        assert r4.data["final_approval_status"] == "final_approval"

        loan.refresh_from_db()
        assert loan.is_fully_approved()


def test_non_guarantor_cannot_approve_guarantor_level():
    tenant = make_tenant("t_loan_wrong_guarantor")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp3", tenant)
        guarantor = make_user("loan_guar2", tenant)
        impostor = make_user("loan_impostor1", tenant)
        loan = make_loan(employee=employee, guarantor=guarantor)

        resp = approve(loan.id, impostor, tenant, "guarantor")
        assert resp.status_code == 403


def test_cannot_approve_hod_before_guarantor():
    tenant = make_tenant("t_loan_skip_guarantor")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp4", tenant)
        guarantor = make_user("loan_guar3", tenant)
        hod = make_user("loan_hod2", tenant, archetype="hod")
        loan = make_loan(employee=employee, guarantor=guarantor)

        resp = approve(loan.id, hod, tenant, "hod")
        assert resp.status_code == 400


def test_rejection_at_guarantor_blocks_hod():
    tenant = make_tenant("t_loan_reject_guarantor")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp5", tenant)
        guarantor = make_user("loan_guar4", tenant)
        hod = make_user("loan_hod3", tenant, archetype="hod")
        loan = make_loan(employee=employee, guarantor=guarantor)

        r1 = approve(loan.id, guarantor, tenant, "guarantor", action="reject", comment="Not comfortable")
        assert r1.status_code == 200, r1.data
        assert r1.data["guarantor_approval_status"] == "rejected"

        r2 = approve(loan.id, hod, tenant, "hod")
        assert r2.status_code == 400


def test_hod_cannot_approve_own_loan():
    tenant = make_tenant("t_loan_self_approve")
    with schema_context(tenant.schema_name):
        hod_employee = make_user("loan_hod_emp1", tenant, archetype="hod")
        guarantor = make_user("loan_guar5", tenant)
        loan = make_loan(employee=hod_employee, guarantor=guarantor)
        approve(loan.id, guarantor, tenant, "guarantor")

        resp = approve(loan.id, hod_employee, tenant, "hod")
        assert resp.status_code == 403


def test_reject_requires_comment():
    tenant = make_tenant("t_loan_reject_comment")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp6", tenant)
        guarantor = make_user("loan_guar6", tenant)
        loan = make_loan(employee=employee, guarantor=guarantor)

        resp = approve(loan.id, guarantor, tenant, "guarantor", action="reject", comment="")
        assert resp.status_code == 400


def test_cannot_re_approve_already_decided_level():
    tenant = make_tenant("t_loan_double_approve")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp7", tenant)
        guarantor = make_user("loan_guar7", tenant)
        loan = make_loan(employee=employee, guarantor=guarantor)
        approve(loan.id, guarantor, tenant, "guarantor")

        resp = approve(loan.id, guarantor, tenant, "guarantor")
        assert resp.status_code == 400


# -- disbursement --------------------------------------------------------------

def _fully_approve(loan, guarantor, hod, accountant, management, tenant):
    approve(loan.id, guarantor, tenant, "guarantor")
    approve(loan.id, hod, tenant, "hod")
    approve(loan.id, accountant, tenant, "accountant")
    approve(loan.id, management, tenant, "management")
    loan.refresh_from_db()
    return loan


def test_pay_fully_approved_loan_debits_branch():
    tenant = make_tenant("t_loan_pay")
    finance_user = make_user("loan_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LOANHQ1", balance_tzs=Decimal("10000000"))
        employee = make_user("loan_emp8", tenant)
        guarantor = make_user("loan_guar8", tenant)
        hod = make_user("loan_hod4", tenant, archetype="hod")
        management = make_user("loan_mgmt2", tenant, role="owner")
        loan = make_loan(employee=employee, guarantor=guarantor, amount=Decimal("300000"))
        loan = _fully_approve(loan, guarantor, hod, finance_user, management, tenant)

        resp = call(LoanViewSet, {"post": "pay"}, finance_user, tenant, pk=loan.id, data={
            "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "paid"
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9700000")


def test_cannot_pay_partially_approved_loan():
    tenant = make_tenant("t_loan_pay_partial")
    finance_user = make_user("loan_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LOANHQ2", balance_tzs=Decimal("10000000"))
        employee = make_user("loan_emp9", tenant)
        guarantor = make_user("loan_guar9", tenant)
        loan = make_loan(employee=employee, guarantor=guarantor)
        approve(loan.id, guarantor, tenant, "guarantor")
        loan.refresh_from_db()

        resp = call(LoanViewSet, {"post": "pay"}, finance_user, tenant, pk=loan.id, data={"branch": str(branch.id)})
        assert resp.status_code == 400


def test_owner_hod_cannot_disburse_loan():
    tenant = make_tenant("t_loan_pay_denied")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="LOANHQ3", balance_tzs=Decimal("10000000"))
        employee = make_user("loan_emp10", tenant)
        guarantor = make_user("loan_guar10", tenant)
        hod = make_user("loan_hod5", tenant, archetype="hod")
        finance_user = make_user("loan_fin3", tenant, archetype="finance")
        management = make_user("loan_mgmt3", tenant, role="owner")
        loan = make_loan(employee=employee, guarantor=guarantor)
        loan = _fully_approve(loan, guarantor, hod, finance_user, management, tenant)

        resp = call(LoanViewSet, {"post": "pay"}, management, tenant, pk=loan.id, data={"branch": str(branch.id)})
        assert resp.status_code == 403


# -- repayment recompute --------------------------------------------------------

def test_loan_payment_updates_repayment_status():
    tenant = make_tenant("t_loan_repay")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_emp11", tenant)
        loan = make_loan(employee=employee, amount=Decimal("300000"), loan_term_months=3, payment_status="paid")
        LoanPayment.objects.create(loan=loan, amount=Decimal("100000"), payment_date=date.today())
        loan.refresh_from_db()
        assert loan.repayment_status == "partially_paid"
        assert loan.get_remaining_balance() == Decimal("200000")

        LoanPayment.objects.create(loan=loan, amount=Decimal("200000"), payment_date=date.today())
        loan.refresh_from_db()
        assert loan.repayment_status == "paid"
        assert loan.get_remaining_balance() == Decimal("0")


# -- concurrency -----------------------------------------------------------

@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_disbursement_of_two_loans_both_debit_branch():
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_loan_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code=f"LC{suffix[:6]}", balance_tzs=Decimal("10000000"))
        employee = make_user(f"loan_conc_emp_{suffix}", tenant)
        guarantor = make_user(f"loan_conc_guar_{suffix}", tenant)
        hod = make_user(f"loan_conc_hod_{suffix}", tenant, archetype="hod")
        finance_user = make_user(f"loan_conc_fin_{suffix}", tenant, archetype="finance")
        management = make_user(f"loan_conc_mgmt_{suffix}", tenant, role="owner")

        l1 = make_loan(employee=employee, guarantor=guarantor, amount=Decimal("100000"))
        l2 = make_loan(employee=employee, guarantor=guarantor, amount=Decimal("200000"), start_date=date(2026, 2, 1))
        l1 = _fully_approve(l1, guarantor, hod, finance_user, management, tenant)
        l2 = _fully_approve(l2, guarantor, hod, finance_user, management, tenant)

    barrier = threading.Barrier(2)
    errors = []

    def worker(loan_id):
        barrier.wait()
        try:
            with schema_context(tenant.schema_name):
                loan = Loan.objects.get(pk=loan_id)
                branch_obj = Branch.objects.get(pk=branch.id)
                loan.process_payment(processed_by=finance_user, branch=branch_obj, payment_method="cash")
        except Exception as exc:  # pragma: no cover
            errors.append(exc)
        finally:
            connections.close_all()

    t1 = threading.Thread(target=worker, args=(l1.id,))
    t2 = threading.Thread(target=worker, args=(l2.id,))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert not errors, errors
    with schema_context(tenant.schema_name):
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9700000")


# -- cross-tenant isolation ---------------------------------------------------

def test_loans_isolated_across_tenants():
    tenant_a = make_tenant("t_loan_iso_a")
    tenant_b = make_tenant("t_loan_iso_b")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("loan_iso_emp_a", tenant_a)
        make_loan(employee=employee_a)
        assert Loan.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert Loan.objects.count() == 0


# -- update guards -------------------------------------------------------------

def test_borrower_can_update_before_approval():
    tenant = make_tenant("t_loan_update_ok")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_update_emp", tenant)
        loan = make_loan(employee=employee, amount=Decimal("300000"))
        resp = call(LoanViewSet, {"patch": "partial_update"}, employee, tenant, pk=loan.id, data={
            "amount": "350000",
            "description": "Updated purpose",
        })
        assert resp.status_code == 200, resp.data
        loan.refresh_from_db()
        assert loan.amount == Decimal("350000")
        assert loan.description == "Updated purpose"


def test_non_borrower_cannot_update_loan():
    tenant = make_tenant("t_loan_update_denied")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_update_emp2", tenant)
        other = make_user("loan_update_other", tenant)
        loan = make_loan(employee=employee)
        resp = call(LoanViewSet, {"patch": "partial_update"}, other, tenant, pk=loan.id, data={"amount": "100000"})
        assert resp.status_code == 403


def test_cannot_update_after_guarantor_approval():
    tenant = make_tenant("t_loan_update_late")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_update_emp3", tenant)
        guarantor = make_user("loan_update_guar", tenant)
        loan = make_loan(employee=employee, guarantor=guarantor)
        approve(loan.id, guarantor, tenant, "guarantor")
        resp = call(LoanViewSet, {"patch": "partial_update"}, employee, tenant, pk=loan.id, data={"amount": "100000"})
        assert resp.status_code == 400


def test_update_rejects_invalid_amount():
    tenant = make_tenant("t_loan_update_bad_amt")
    with schema_context(tenant.schema_name):
        employee = make_user("loan_update_emp4", tenant)
        loan = make_loan(employee=employee)
        resp = call(LoanViewSet, {"patch": "partial_update"}, employee, tenant, pk=loan.id, data={"amount": "0"})
        assert resp.status_code == 400

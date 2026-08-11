"""Module 5 / Phase A -- Salary core lifecycle: approve/reject/bulk-approve,
pay/bulk-pay/cancel-payment with a real branch debit/credit. Matches
Thosmamis's live `Salary` (`apps/finance/models/salary.py`, read in full
against thosmamis_backend, the correct reference repo)."""
import threading
import uuid
from decimal import Decimal

from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.accounts.models import Membership, User
from apps.branches.models import Branch
from apps.finance.models import Salary, SalaryBulkPaymentBatch
from apps.finance.views.salary import SalaryViewSet, SalaryBulkPaymentBatchViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, tenant, *, role="staff", archetype="none"):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def make_salary(**kwargs):
    defaults = dict(month=1, year=2026, base_salary=Decimal("1000000"), currency="TZS")
    defaults.update(kwargs)
    return Salary.objects.create(**defaults)


def call(view_cls, method_map, user, tenant, pk=None, data=None):
    http_method = list(method_map)[0]
    req = getattr(APIRequestFactory(), http_method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = view_cls.as_view(method_map)
    return view(req, pk=str(pk)) if pk is not None else view(req)


# -- total_amount computation --------------------------------------------

def test_total_amount_computed_on_save():
    tenant = make_tenant("t_sal_total")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp1", tenant)
        salary = make_salary(employee=employee, base_salary=Decimal("1000"), deductions=Decimal("100"), bonuses=Decimal("50"))
        assert salary.total_amount == Decimal("950")


def test_total_amount_never_negative():
    tenant = make_tenant("t_sal_total_floor")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp2", tenant)
        salary = make_salary(employee=employee, base_salary=Decimal("100"), deductions=Decimal("500"))
        assert salary.total_amount == Decimal("0")


# -- approve / reject / bulk-approve --------------------------------------

def test_hod_can_approve_pending_salary():
    tenant = make_tenant("t_sal_approve")
    hod = make_user("sal_hod1", tenant, archetype="hod")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp3", tenant)
        salary = make_salary(employee=employee)
        resp = call(SalaryViewSet, {"post": "approve"}, hod, tenant, pk=salary.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["approval_status"] == "approved"


def test_regular_staff_cannot_approve_salary():
    tenant = make_tenant("t_sal_approve_denied")
    staff = make_user("sal_staff1", tenant)
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp4", tenant)
        salary = make_salary(employee=employee)
        resp = call(SalaryViewSet, {"post": "approve"}, staff, tenant, pk=salary.id)
        assert resp.status_code == 403


def test_cannot_approve_already_approved_salary():
    tenant = make_tenant("t_sal_double_approve")
    owner = make_user("sal_owner1", tenant, role="owner")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp5", tenant)
        salary = make_salary(employee=employee, approval_status="approved")
        resp = call(SalaryViewSet, {"post": "approve"}, owner, tenant, pk=salary.id)
        assert resp.status_code == 400


def test_cannot_reject_a_paid_salary():
    tenant = make_tenant("t_sal_reject_paid")
    owner = make_user("sal_owner2", tenant, role="owner")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp6", tenant)
        salary = make_salary(employee=employee, approval_status="approved", payment_status="paid")
        resp = call(SalaryViewSet, {"post": "reject"}, owner, tenant, pk=salary.id)
        assert resp.status_code == 400


def test_bulk_approve_skips_non_pending():
    tenant = make_tenant("t_sal_bulk_approve")
    owner = make_user("sal_owner3", tenant, role="owner")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp7", tenant)
        s1 = make_salary(employee=employee, month=1)
        s2 = make_salary(employee=employee, month=2, approval_status="rejected")
        resp = call(SalaryViewSet, {"post": "bulk_approve"}, owner, tenant, data={"salary_ids": [str(s1.id), str(s2.id)]})
        assert resp.status_code == 200, resp.data
        assert resp.data["approved_count"] == 1
        s1.refresh_from_db()
        s2.refresh_from_db()
        assert s1.approval_status == "approved"
        assert s2.approval_status == "rejected"


# -- pay / cancel-payment --------------------------------------------------

def test_finance_can_pay_approved_salary_debits_branch():
    tenant = make_tenant("t_sal_pay")
    finance_user = make_user("sal_fin1", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALHQ1", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp8", tenant)
        salary = make_salary(employee=employee, base_salary=Decimal("1000000"), approval_status="approved")
        resp = call(SalaryViewSet, {"post": "pay"}, finance_user, tenant, pk=salary.id, data={
            "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "paid"
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9000000")


def test_owner_hod_cannot_pay_salary():
    """Pay is a Finance-tier action, distinct from the Owner/HOD approval tier."""
    tenant = make_tenant("t_sal_pay_denied")
    owner = make_user("sal_owner4", tenant, role="owner")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALHQ2", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp9", tenant)
        salary = make_salary(employee=employee, approval_status="approved")
        resp = call(SalaryViewSet, {"post": "pay"}, owner, tenant, pk=salary.id, data={"branch": str(branch.id)})
        assert resp.status_code == 403


def test_cannot_pay_unapproved_salary():
    tenant = make_tenant("t_sal_pay_unapproved")
    finance_user = make_user("sal_fin2", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALHQ3", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp10", tenant)
        salary = make_salary(employee=employee)
        resp = call(SalaryViewSet, {"post": "pay"}, finance_user, tenant, pk=salary.id, data={"branch": str(branch.id)})
        assert resp.status_code == 400


def test_cannot_pay_insufficient_branch_balance():
    tenant = make_tenant("t_sal_pay_insufficient")
    finance_user = make_user("sal_fin3", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALHQ4", balance_tzs=Decimal("100"))
        employee = make_user("sal_emp11", tenant)
        salary = make_salary(employee=employee, base_salary=Decimal("1000000"), approval_status="approved")
        resp = call(SalaryViewSet, {"post": "pay"}, finance_user, tenant, pk=salary.id, data={
            "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 400
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("100")


def test_bank_payment_does_not_require_branch_balance():
    tenant = make_tenant("t_sal_pay_bank")
    finance_user = make_user("sal_fin4", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALHQ5", balance_tzs=Decimal("0"))
        employee = make_user("sal_emp12", tenant)
        salary = make_salary(employee=employee, base_salary=Decimal("1000000"), approval_status="approved")
        resp = call(SalaryViewSet, {"post": "pay"}, finance_user, tenant, pk=salary.id, data={
            "branch": str(branch.id), "payment_method": "bank",
        })
        assert resp.status_code == 200, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("0")


def test_cancel_payment_reverses_branch_debit():
    tenant = make_tenant("t_sal_cancel_pay")
    finance_user = make_user("sal_fin5", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALHQ6", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp13", tenant)
        salary = make_salary(employee=employee, base_salary=Decimal("1000000"), approval_status="approved")
        salary.process_payment(processed_by=finance_user, branch=branch, payment_method="cash")
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9000000")

        resp = call(SalaryViewSet, {"post": "cancel_payment"}, finance_user, tenant, pk=salary.id)
        assert resp.status_code == 200, resp.data
        assert resp.data["payment_status"] == "not_paid"
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("10000000")


def test_cannot_cancel_payment_that_was_never_paid():
    tenant = make_tenant("t_sal_cancel_unpaid")
    finance_user = make_user("sal_fin6", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        employee = make_user("sal_emp14", tenant)
        salary = make_salary(employee=employee, approval_status="approved")
        resp = call(SalaryViewSet, {"post": "cancel_payment"}, finance_user, tenant, pk=salary.id)
        assert resp.status_code == 400


# -- bulk pay / bulk cancel (SalaryBulkPaymentBatch) -----------------------

def test_bulk_pay_debits_branch_once_per_salary():
    tenant = make_tenant("t_sal_bulkpay")
    finance_user = make_user("sal_fin7", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALBULK1", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp15", tenant)
        s1 = make_salary(employee=employee, month=1, base_salary=Decimal("500000"), approval_status="approved")
        s2 = make_salary(employee=employee, month=2, base_salary=Decimal("300000"), approval_status="approved")
        resp = call(SalaryViewSet, {"post": "bulk_pay"}, finance_user, tenant, data={
            "salary_ids": [str(s1.id), str(s2.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 201, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9200000")
        s1.refresh_from_db()
        s2.refresh_from_db()
        assert s1.payment_status == "paid"
        assert s2.payment_status == "paid"
        assert s1.bulk_payment_batch_id == s2.bulk_payment_batch_id


def test_bulk_pay_is_all_or_nothing():
    """One unapproved salary in the batch must roll back every payment,
    including the branch debit for the ones that were individually valid."""
    tenant = make_tenant("t_sal_bulkpay_atomic")
    finance_user = make_user("sal_fin8", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALBULK2", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp16", tenant)
        s1 = make_salary(employee=employee, month=1, base_salary=Decimal("500000"), approval_status="approved")
        s2 = make_salary(employee=employee, month=2, base_salary=Decimal("300000"))  # not approved
        resp = call(SalaryViewSet, {"post": "bulk_pay"}, finance_user, tenant, data={
            "salary_ids": [str(s1.id), str(s2.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 400
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("10000000")
        s1.refresh_from_db()
        assert s1.payment_status == "not_paid"


def test_bulk_cancel_reverses_every_salary_in_batch():
    tenant = make_tenant("t_sal_bulkcancel")
    finance_user = make_user("sal_fin9", tenant, archetype="finance")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="SALBULK3", balance_tzs=Decimal("10000000"))
        employee = make_user("sal_emp17", tenant)
        s1 = make_salary(employee=employee, month=1, base_salary=Decimal("500000"), approval_status="approved")
        s2 = make_salary(employee=employee, month=2, base_salary=Decimal("300000"), approval_status="approved")
        batch = SalaryBulkPaymentBatch.pay(
            salaries=[s1, s2], branch=branch, processed_by=finance_user, payment_method="cash",
        )
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9200000")

        resp = call(SalaryBulkPaymentBatchViewSet, {"post": "cancel"}, finance_user, tenant, pk=batch.id)
        assert resp.status_code == 200, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("10000000")
        s1.refresh_from_db()
        s2.refresh_from_db()
        assert s1.payment_status == "not_paid"
        assert s2.payment_status == "not_paid"


# -- concurrency -------------------------------------------------------------

@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_payment_of_two_different_salaries_both_debit_branch():
    """Two salaries paid concurrently against the same branch must both
    land -- select_for_update() on the branch row serializes the debits
    rather than losing one under a race."""
    suffix = uuid.uuid4().hex[:8]
    tenant = make_tenant(f"t_sal_concurrent_{suffix}")

    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code=f"SC{suffix[:6]}", balance_tzs=Decimal("10000000"))
        employee = make_user(f"sal_conc_emp_{suffix}", tenant)
        finance_user = make_user(f"sal_conc_fin_{suffix}", tenant, archetype="finance")
        s1 = make_salary(employee=employee, month=1, base_salary=Decimal("100000"), approval_status="approved")
        s2 = make_salary(employee=employee, month=2, base_salary=Decimal("200000"), approval_status="approved")

    barrier = threading.Barrier(2)
    errors = []

    def worker(salary_id):
        barrier.wait()
        try:
            with schema_context(tenant.schema_name):
                salary = Salary.objects.get(pk=salary_id)
                branch_obj = Branch.objects.get(pk=branch.id)
                salary.process_payment(processed_by=finance_user, branch=branch_obj, payment_method="cash")
        except Exception as exc:  # pragma: no cover - surfaced via errors list
            errors.append(exc)
        finally:
            connections.close_all()

    t1 = threading.Thread(target=worker, args=(s1.id,))
    t2 = threading.Thread(target=worker, args=(s2.id,))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert not errors, errors
    with schema_context(tenant.schema_name):
        branch.refresh_from_db()
        assert branch.balance_tzs == Decimal("9700000")
        s1.refresh_from_db()
        s2.refresh_from_db()
        assert s1.payment_status == "paid"
        assert s2.payment_status == "paid"


# -- cross-tenant isolation ---------------------------------------------------

def test_salaries_isolated_across_tenants():
    tenant_a = make_tenant("t_sal_iso_a")
    tenant_b = make_tenant("t_sal_iso_b")
    with schema_context(tenant_a.schema_name):
        employee_a = make_user("sal_iso_emp_a", tenant_a)
        make_salary(employee=employee_a)
        assert Salary.objects.count() == 1
    with schema_context(tenant_b.schema_name):
        assert Salary.objects.count() == 0

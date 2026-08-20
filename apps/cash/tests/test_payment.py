"""Module 8 / Phase 0 — cash-request payment: real fund validation and
branch debit, replacing the old record_payment() that never checked
anything. Covers RULES.md §5's requirements (negative permission cases,
concurrency, cross-tenant isolation) for this module's core function.
"""
import threading
import uuid
from decimal import Decimal

import pytest
from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.branches.models import Branch, BranchTransaction
from apps.cash.models import CashRequest
from apps.cash.views import CashRequestViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password="x")


def make_finance_user(username, tenant):
    user = make_user(username)
    Membership.objects.create(user=user, tenant=tenant, role="staff", archetype="finance", status="active")
    return user


def make_owner(username, tenant):
    user = make_user(username)
    Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")
    return user


def make_approved_request(*, currency="USD", amount=Decimal("100"), preferred_payment_method="cash", requested_by):
    cr = CashRequest.objects.create(
        description="Test expense", currency=currency, amount_requested=amount,
        preferred_payment_method=preferred_payment_method, requested_by=requested_by,
    )
    cr.approve(requested_by, amount=amount)
    return cr


def pay_request(user, tenant, cr_id, data):
    req = APIRequestFactory().post("/", data, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = CashRequestViewSet.as_view({"post": "pay"})
    return view(req, pk=str(cr_id))


# ── Successful payment ──────────────────────────────────────────────────

def test_pay_cash_debits_branch_and_marks_request_paid():
    tenant = make_tenant("t_pay_cash")
    finance = make_finance_user("pay_cash_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PAY1", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)

        resp = pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"})
        assert resp.status_code == 200

        branch.refresh_from_db()
        cr.refresh_from_db()
        assert branch.balance_usd == Decimal("400")
        assert cr.amount_paid == Decimal("100")
        assert cr.payment_status == "paid"
        assert cr.branch_id == branch.id

        txn = BranchTransaction.objects.get(branch=branch)
        assert txn.transaction_type == "expense"
        assert txn.amount == Decimal("100")
        assert txn.balance_before == Decimal("500")
        assert txn.balance_after == Decimal("400")
        assert txn.source_object_id == str(cr.id)
        assert txn.source.id == cr.id


def test_pay_includes_transaction_charges_in_debit():
    tenant = make_tenant("t_pay_charges")
    finance = make_finance_user("pay_charges_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PAY2", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)

        resp = pay_request(
            finance, tenant, cr.id,
            {"branch": str(branch.id), "payment_method": "cash", "transaction_charges": "10"},
        )
        assert resp.status_code == 200

        branch.refresh_from_db()
        cr.refresh_from_db()
        assert branch.balance_usd == Decimal("390")  # 500 - (100 + 10)
        assert cr.amount_paid == Decimal("100")       # principal only
        assert cr.transaction_charges == Decimal("10")

        txn = BranchTransaction.objects.get(branch=branch)
        assert txn.amount == Decimal("110")  # debit includes charges


def test_pay_bank_method_does_not_debit_branch():
    tenant = make_tenant("t_pay_bank")
    finance = make_finance_user("pay_bank_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PAY3", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance, preferred_payment_method="bank")

        resp = pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "bank"})
        assert resp.status_code == 200

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("500")  # untouched — external payment

        txn = BranchTransaction.objects.get(branch=branch)
        assert txn.transaction_type == "external_payment"
        assert txn.balance_before is None
        assert txn.balance_after is None


# ── Insufficient balance ─────────────────────────────────────────────────

def test_pay_rejected_with_structured_error_when_insufficient_balance():
    tenant = make_tenant("t_pay_insufficient")
    finance = make_finance_user("pay_insufficient_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="PAY4", balance_usd=Decimal("30"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)

        resp = pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"})
        assert resp.status_code == 400
        assert resp.data["error_code"] == "INSUFFICIENT_FUNDS"
        assert resp.data["available_amount"] == "30.00"
        assert resp.data["max_payable_amount"] == "30.00"

        branch.refresh_from_db()
        cr.refresh_from_db()
        assert branch.balance_usd == Decimal("30")  # untouched
        assert cr.payment_status == "not_paid"
        assert not BranchTransaction.objects.filter(branch=branch).exists()


# ── Permission gating ─────────────────────────────────────────────────────

def test_owner_can_pay_bank_preferred_request():
    tenant = make_tenant("t_owner_bank")
    owner = make_owner("owner_bank_pay", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="OWN1", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=owner)
        cr = make_approved_request(amount=Decimal("50"), requested_by=owner, preferred_payment_method="bank")

        resp = pay_request(owner, tenant, cr.id, {"branch": str(branch.id), "payment_method": "bank"})
        assert resp.status_code == 200


def test_owner_cannot_pay_cash_preferred_request():
    tenant = make_tenant("t_owner_cash_denied")
    owner = make_owner("owner_cash_denied", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="OWN2", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=owner)
        cr = make_approved_request(amount=Decimal("50"), requested_by=owner, preferred_payment_method="cash")

        resp = pay_request(owner, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"})
        assert resp.status_code == 403

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("500")


def test_finance_can_pay_any_method():
    tenant = make_tenant("t_finance_any")
    finance = make_finance_user("finance_any_method", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="FIN1", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("20"), requested_by=finance, preferred_payment_method="cash")

        resp = pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "mobile"})
        assert resp.status_code == 200


def test_regular_staff_cannot_pay():
    tenant = make_tenant("t_staff_denied")
    staff = make_user("staff_pay_denied")
    Membership.objects.create(user=staff, tenant=tenant, role="staff", status="active")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="STF1", balance_usd=Decimal("500"))
        cr = make_approved_request(amount=Decimal("20"), requested_by=staff)

        resp = pay_request(staff, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"})
        assert resp.status_code == 403


def test_finance_user_without_branch_authorization_cannot_pay():
    """A finance user with no assigned branch cannot pay — the paying
    branch is auto-resolved from get_primary_branch(), not from the body."""
    tenant = make_tenant("t_finance_unauth_branch")
    finance = make_finance_user("finance_unauth_branch", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="FIN2", balance_usd=Decimal("500"))
        # Deliberately no BranchAuthorization for `finance` on this branch.
        cr = make_approved_request(amount=Decimal("20"), requested_by=finance)

        resp = pay_request(finance, tenant, cr.id, {"payment_method": "cash"})
        assert resp.status_code == 400
        assert resp.data["error_code"] == "NO_BRANCH_ASSIGNED"
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("500")


def test_pay_without_branch_in_body_uses_primary_branch():
    tenant = make_tenant("t_pay_auto_branch")
    finance = make_finance_user("pay_auto_branch_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="AUTO1", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("20"), requested_by=finance)

        resp = pay_request(finance, tenant, cr.id, {"payment_method": "cash"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.branch_id == branch.id


def test_pay_ignores_client_supplied_branch():
    tenant = make_tenant("t_pay_ignore_branch")
    finance = make_finance_user("pay_ignore_branch_finance", tenant)
    with schema_context(tenant.schema_name):
        primary = Branch.objects.create(name="Alpha", branch_code="IGN1", balance_usd=Decimal("500"))
        other = Branch.objects.create(name="Zulu", branch_code="IGN2", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=primary, user=finance)
        cr = make_approved_request(amount=Decimal("20"), requested_by=finance)

        resp = pay_request(finance, tenant, cr.id, {"branch": str(other.id), "payment_method": "cash"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.branch_id == primary.id
        other.refresh_from_db()
        assert other.balance_usd == Decimal("500")
        primary.refresh_from_db()
        assert primary.balance_usd == Decimal("480")


# ── State guards ──────────────────────────────────────────────────────────

def test_pay_rejected_when_not_approved():
    tenant = make_tenant("t_pay_not_approved")
    finance = make_finance_user("pay_not_approved_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="NAP1", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = CashRequest.objects.create(
            description="Unapproved", currency="USD", amount_requested=Decimal("20"), requested_by=finance,
        )
        resp = pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"})
        assert resp.status_code == 400


def test_pay_rejected_when_already_fully_paid():
    tenant = make_tenant("t_pay_already_paid")
    finance = make_finance_user("pay_already_paid_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="ALP1", balance_usd=Decimal("500"))
        from apps.branches.models import BranchAuthorization
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("20"), requested_by=finance)
        assert pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"}).status_code == 200

        resp = pay_request(finance, tenant, cr.id, {"branch": str(branch.id), "payment_method": "cash"})
        assert resp.status_code == 400


# ── Cross-tenant isolation ────────────────────────────────────────────────

def test_client_supplied_foreign_branch_is_ignored():
    """A branch id from another tenant in the body is ignored; payment uses
    the processor's primary branch in the current tenant."""
    tenant_a = make_tenant("t_cross_pay_a")
    tenant_b = make_tenant("t_cross_pay_b")
    finance_a = make_finance_user("cross_pay_finance_a", tenant_a)

    with schema_context(tenant_b.schema_name):
        branch_b = Branch.objects.create(name="B HQ", branch_code="XB1", balance_usd=Decimal("500"))
        branch_b_id = branch_b.id

    with schema_context(tenant_a.schema_name):
        from apps.branches.models import BranchAuthorization
        branch_a = Branch.objects.create(name="A HQ", branch_code="XA1", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch_a, user=finance_a)
        cr = make_approved_request(amount=Decimal("20"), requested_by=finance_a)
        resp = pay_request(finance_a, tenant_a, cr.id, {"branch": str(branch_b_id), "payment_method": "cash"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        assert cr.branch_id == branch_a.id


# ── Concurrency ───────────────────────────────────────────────────────────

@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_payments_do_not_oversell_branch_balance():
    """Two different cash requests (60 each) paid at the same instant from a
    branch holding 100 — only one may succeed past the balance check."""
    suffix = uuid.uuid4().hex[:8]
    tenant = Tenant.objects.create(schema_name=f"t_concurrent_pay_{suffix}", name="t_concurrent_pay")
    finance = User.objects.create_user(username=f"finance_concurrent_pay_{suffix}", email=f"fcp_{suffix}@example.com", password="x")
    Membership.objects.create(user=finance, tenant=tenant, role="staff", archetype="finance", status="active")

    with schema_context(tenant.schema_name):
        from apps.branches.models import BranchAuthorization
        branch = Branch.objects.create(name="HQ", branch_code="CONC1", balance_usd=Decimal("100"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr1 = make_approved_request(amount=Decimal("60"), requested_by=finance)
        cr2 = make_approved_request(amount=Decimal("60"), requested_by=finance)

    results = {}
    barrier = threading.Barrier(2)

    def worker(cr_id, key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            resp = pay_request(finance, tenant, cr_id, {"branch": str(branch.id), "payment_method": "cash"})
            results[key] = resp.status_code
        connections.close_all()

    t1 = threading.Thread(target=worker, args=(cr1.id, "t1"))
    t2 = threading.Thread(target=worker, args=(cr2.id, "t2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert sorted(results.values()) == [200, 400]
    with schema_context(tenant.schema_name):
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("40")  # exactly one 60 debited


def make_archetype_user(username, tenant, archetype):
    user = make_user(username)
    Membership.objects.create(user=user, tenant=tenant, role="staff", archetype=archetype, status="active")
    return user


def test_accountant_cannot_pay_until_job_flag_enabled():
    from apps.accounts.serializers.team import apply_department_assignment
    from apps.branches.models import BranchAuthorization
    from apps.departments.models import Department, JobCategory
    from apps.departments.models.assignment import sync_pay_flags_for_job

    tenant = make_tenant("t_acct_pay")
    accountant = make_user("acct_pay_acct")
    Membership.objects.create(user=accountant, tenant=tenant, role="staff", archetype="none", status="active")
    with schema_context(tenant.schema_name):
        finance = Department.objects.get(name="Finance")
        job = JobCategory.objects.get(department=finance, name="Accountant")
        assert job.can_process_payments is False
        apply_department_assignment(accountant, finance, job, seat="staff", tenant=tenant)
        branch = Branch.objects.create(name="HQ", branch_code="ACCT1", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=accountant)
        cr = make_approved_request(amount=Decimal("40"), requested_by=accountant)

        denied = pay_request(accountant, tenant, cr.id, {"payment_method": "cash"})
        assert denied.status_code == 403

        job.can_process_payments = True
        job.save(update_fields=["can_process_payments"])
        sync_pay_flags_for_job(job, tenant)

        allowed = pay_request(accountant, tenant, cr.id, {"payment_method": "cash"})
        assert allowed.status_code == 200
        cr.refresh_from_db()
        assert cr.payment_status == "paid"


def test_head_of_finance_cannot_pay_when_setting_off():
    from apps.branches.models import BranchAuthorization
    from apps.cash.models import CashSystemConfiguration

    tenant = make_tenant("t_hof_pay_off")
    finance = make_finance_user("hof_pay_off", tenant)
    with schema_context(tenant.schema_name):
        config = CashSystemConfiguration.get_or_create_default()
        config.head_of_finance_can_pay = False
        config.save(update_fields=["head_of_finance_can_pay"])
        branch = Branch.objects.create(name="HQ", branch_code="HOFF1", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("25"), requested_by=finance)
        resp = pay_request(finance, tenant, cr.id, {"payment_method": "cash"})
        assert resp.status_code == 403


def test_hod_of_finance_can_pay_by_default():
    from apps.branches.models import BranchAuthorization

    tenant = make_tenant("t_fin_pay")
    finance = make_finance_user("fin_pay_user", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="FINP1", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("25"), requested_by=finance)
        resp = pay_request(finance, tenant, cr.id, {"payment_method": "cash"})
        assert resp.status_code == 200

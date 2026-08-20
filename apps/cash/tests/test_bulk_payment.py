"""Module 8 / Phase B — bulk payment, cancellation, pre-payment validation,
and stats.

The core thing under test here is a regression against Thosmamis's own
bulk-pay: reading it directly (memory.md's 2026-08-09 finding) showed it
marks every request in a batch 'Paid' without ever debiting the branch for
any request's principal — only a shared charges amount (if any) touches the
balance. These tests prove Freightbase's version doesn't reproduce that.
"""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.branches.models import Branch, BranchAuthorization, BranchTransaction
from apps.cash.models import BulkPaymentBatch, CashRequest
from apps.cash.views import BulkPaymentBatchViewSet, CashRequestViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_finance_user(username, tenant):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role="staff", archetype="finance", status="active")
    return user


def make_owner(username, tenant):
    user = User.objects.create_user(username=username, email=f"{username}@example.com", password="x")
    Membership.objects.create(user=user, tenant=tenant, role="owner", status="active")
    return user


def make_approved_request(*, amount=Decimal("100"), preferred_payment_method="bank", requested_by):
    cr = CashRequest.objects.create(
        description="Test expense", currency="USD", amount_requested=amount,
        preferred_payment_method=preferred_payment_method, requested_by=requested_by,
    )
    cr.approve(requested_by, amount=amount)
    return cr


def call_cr_action(action_name, method, user, tenant, pk=None, data=None):
    req = getattr(APIRequestFactory(), method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = CashRequestViewSet.as_view({method: action_name})
    return view(req, pk=str(pk)) if pk is not None else view(req)


def bulk_pay(user, tenant, data):
    return call_cr_action("bulk_pay", "post", user, tenant, data=data)


def cancel_payment(user, tenant, cr_id, data=None):
    return call_cr_action("cancel", "post", user, tenant, pk=cr_id, data=data)


def validate_payment(user, tenant, cr_id, query=""):
    req = APIRequestFactory().get(f"/?{query}")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = CashRequestViewSet.as_view({"get": "validate_payment"})
    return view(req, pk=str(cr_id))


def stats(user, tenant):
    return call_cr_action("stats", "get", user, tenant)


def cancel_batch(user, tenant, batch_id, data=None):
    req = APIRequestFactory().post("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    view = BulkPaymentBatchViewSet.as_view({"post": "cancel"})
    return view(req, pk=str(batch_id))


# ── Bulk pay: the core regression ────────────────────────────────────────

def test_bulk_pay_debits_branch_for_every_request_principal():
    """The regression proof: Thosmamis's own bulk-pay marks requests Paid
    without ever decrementing the branch for the principal."""
    tenant = make_tenant("t_bulk_debit")
    finance = make_finance_user("bulk_debit_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK1", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr1 = make_approved_request(amount=Decimal("100"), requested_by=finance)
        cr2 = make_approved_request(amount=Decimal("250"), requested_by=finance)

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr1.id), str(cr2.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 201

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("650")  # 1000 - 100 - 250, not 1000

        cr1.refresh_from_db()
        cr2.refresh_from_db()
        assert cr1.payment_status == "paid" and cr1.amount_paid == Decimal("100")
        assert cr2.payment_status == "paid" and cr2.amount_paid == Decimal("250")
        assert cr1.bulk_payment_batch_id == cr2.bulk_payment_batch_id is not None

        assert BranchTransaction.objects.filter(transaction_type="expense", source_object_id=str(cr1.id)).exists()
        assert BranchTransaction.objects.filter(transaction_type="expense", source_object_id=str(cr2.id)).exists()


def test_bulk_pay_includes_shared_charges_as_separate_debit():
    tenant = make_tenant("t_bulk_charges")
    finance = make_finance_user("bulk_charges_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK2", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr1 = make_approved_request(amount=Decimal("100"), requested_by=finance)

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr1.id)], "branch": str(branch.id), "payment_method": "cash", "total_charges": "15",
        })
        assert resp.status_code == 201
        batch_id = resp.data["batch"]["id"]

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("885")  # 1000 - 100 (principal) - 15 (shared charge)

        batch = BulkPaymentBatch.objects.get(pk=batch_id)
        assert batch.total_charges == Decimal("15")
        charge_txn = BranchTransaction.objects.get(source_object_id=str(batch.id))
        assert charge_txn.amount == Decimal("15")


def test_bulk_pay_bank_method_does_not_debit_branch():
    tenant = make_tenant("t_bulk_bank")
    finance = make_finance_user("bulk_bank_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK3", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr1 = make_approved_request(amount=Decimal("100"), requested_by=finance, preferred_payment_method="bank")

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr1.id)], "branch": str(branch.id), "payment_method": "bank",
        })
        assert resp.status_code == 201
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("1000")  # unchanged — external payment


# ── All-or-nothing ────────────────────────────────────────────────────────

def test_bulk_pay_is_atomic_nothing_applied_on_mid_batch_failure():
    """Branch can cover the first request but not both — the whole batch
    must roll back, not partially apply."""
    tenant = make_tenant("t_bulk_atomic")
    finance = make_finance_user("bulk_atomic_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK4", balance_usd=Decimal("150"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr1 = make_approved_request(amount=Decimal("100"), requested_by=finance)
        cr2 = make_approved_request(amount=Decimal("100"), requested_by=finance)  # together: 200 > 150

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr1.id), str(cr2.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 400

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("150")  # fully unchanged — no partial debit

        cr1.refresh_from_db()
        cr2.refresh_from_db()
        assert cr1.payment_status == "not_paid"  # not even the first one stuck
        assert cr2.payment_status == "not_paid"
        assert not BulkPaymentBatch.objects.exists()  # no orphaned batch row either


def test_bulk_pay_rejects_mismatched_currency():
    tenant = make_tenant("t_bulk_currency")
    finance = make_finance_user("bulk_currency_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK5", balance_usd=Decimal("1000"), balance_tzs=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr_usd = make_approved_request(amount=Decimal("100"), requested_by=finance)
        cr_tzs = CashRequest.objects.create(
            description="TZS request", currency="TZS", amount_requested=Decimal("100"), requested_by=finance,
        )
        cr_tzs.approve(finance, amount=Decimal("100"))

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr_usd.id), str(cr_tzs.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 400


def test_bulk_pay_rejects_unapproved_request():
    tenant = make_tenant("t_bulk_unapproved")
    finance = make_finance_user("bulk_unapproved_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK6", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        unapproved = CashRequest.objects.create(
            description="Not approved", currency="USD", amount_requested=Decimal("50"), requested_by=finance,
        )

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(unapproved.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 400


# ── Permissions ────────────────────────────────────────────────────────────

def test_bulk_pay_denied_for_regular_staff():
    tenant = make_tenant("t_bulk_staff_denied")
    staff = User.objects.create_user(username="bulk_staff_denied", email="a@a.com", password="x")
    Membership.objects.create(user=staff, tenant=tenant, role="staff", status="active")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK7", balance_usd=Decimal("1000"))
        cr1 = make_approved_request(amount=Decimal("50"), requested_by=staff)

        resp = bulk_pay(staff, tenant, {
            "cash_requests": [str(cr1.id)], "branch": str(branch.id), "payment_method": "cash",
        })
        assert resp.status_code == 403


def test_owner_can_bulk_pay_only_when_every_request_is_bank_preferred():
    tenant = make_tenant("t_bulk_owner_rule")
    owner = make_owner("bulk_owner_rule", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BULK8", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=owner)
        bank_req = make_approved_request(amount=Decimal("50"), requested_by=owner, preferred_payment_method="bank")
        cash_req = make_approved_request(amount=Decimal("50"), requested_by=owner, preferred_payment_method="cash")

        ok = bulk_pay(owner, tenant, {"cash_requests": [str(bank_req.id)], "branch": str(branch.id), "payment_method": "bank"})
        assert ok.status_code == 201

        denied = bulk_pay(owner, tenant, {"cash_requests": [str(cash_req.id)], "branch": str(branch.id), "payment_method": "cash"})
        assert denied.status_code == 403


def test_bulk_pay_without_branch_in_body_uses_primary_branch():
    tenant = make_tenant("t_bulk_auto_branch")
    finance = make_finance_user("bulk_auto_branch_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BAUTO1", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("50"), requested_by=finance)

        resp = bulk_pay(finance, tenant, {"cash_requests": [str(cr.id)], "payment_method": "cash"})
        assert resp.status_code == 201
        cr.refresh_from_db()
        assert cr.branch_id == branch.id


def test_bulk_pay_ignores_client_supplied_branch():
    tenant = make_tenant("t_bulk_ignore_branch")
    finance = make_finance_user("bulk_ignore_branch_finance", tenant)
    with schema_context(tenant.schema_name):
        primary = Branch.objects.create(name="Alpha", branch_code="BIGN1", balance_usd=Decimal("1000"))
        other = Branch.objects.create(name="Zulu", branch_code="BIGN2", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=primary, user=finance)
        cr = make_approved_request(amount=Decimal("50"), requested_by=finance)

        resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr.id)], "branch": str(other.id), "payment_method": "cash",
        })
        assert resp.status_code == 201
        cr.refresh_from_db()
        assert cr.branch_id == primary.id
        other.refresh_from_db()
        assert other.balance_usd == Decimal("1000")
        primary.refresh_from_db()
        assert primary.balance_usd == Decimal("950")


def test_bulk_pay_denied_when_user_has_no_assigned_branch():
    tenant = make_tenant("t_bulk_no_branch")
    finance = make_finance_user("bulk_no_branch_finance", tenant)
    with schema_context(tenant.schema_name):
        Branch.objects.create(name="HQ", branch_code="BNO1", balance_usd=Decimal("1000"))
        cr = make_approved_request(amount=Decimal("50"), requested_by=finance)

        resp = bulk_pay(finance, tenant, {"cash_requests": [str(cr.id)], "payment_method": "cash"})
        assert resp.status_code == 400
        assert resp.data["error_code"] == "NO_BRANCH_ASSIGNED"


def test_validate_payment_reports_no_branch_assigned():
    tenant = make_tenant("t_validate_no_branch")
    finance = make_finance_user("validate_no_branch_finance", tenant)
    with schema_context(tenant.schema_name):
        cr = make_approved_request(amount=Decimal("50"), requested_by=finance)
        resp = validate_payment(finance, tenant, cr.id, "payment_method=cash")
        assert resp.status_code == 200
        assert resp.data["can_process"] is False
        assert resp.data["error_code"] == "NO_BRANCH_ASSIGNED"


# ── Cancellation ──────────────────────────────────────────────────────────

def test_single_payment_cancel_credits_branch_back():
    tenant = make_tenant("t_cancel_single")
    finance = make_finance_user("cancel_single_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="CNCL1", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)
        assert bulk_pay(finance, tenant, {"cash_requests": [str(cr.id)], "branch": str(branch.id), "payment_method": "cash"}).status_code == 201

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("400")

        resp = cancel_payment(finance, tenant, cr.id, {"reason": "duplicate"})
        assert resp.status_code == 200

        branch.refresh_from_db()
        cr.refresh_from_db()
        assert branch.balance_usd == Decimal("500")  # fully restored
        assert cr.payment_status == "not_paid"
        assert cr.amount_paid == Decimal("0.00")


def test_cancel_single_partial_payment_leaves_the_other():
    tenant = make_tenant("t_cancel_tranche")
    finance = make_finance_user("cancel_tranche_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="CNCLT", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)
        pay = lambda data: call_cr_action("pay", "post", finance, tenant, pk=cr.id, data=data)
        assert pay({"payment_method": "cash", "amount": "40"}).status_code == 200
        assert pay({"payment_method": "cash", "amount": "60"}).status_code == 200
        cr.refresh_from_db()
        assert cr.payment_status == "paid"
        assert cr.amount_paid == Decimal("100")

        payments_req = APIRequestFactory().get("/")
        payments_req.tenant = tenant
        force_authenticate(payments_req, user=finance)
        listed = CashRequestViewSet.as_view({"get": "payments"})(payments_req, pk=str(cr.id))
        assert listed.status_code == 200
        active = [p for p in listed.data if not p["is_reversed"]]
        assert len(active) == 2

        first_id = active[0]["id"]
        resp = cancel_payment(finance, tenant, cr.id, {"transaction_id": first_id, "reason": "wrong tranche"})
        assert resp.status_code == 200
        cr.refresh_from_db()
        branch.refresh_from_db()
        assert cr.amount_paid == Decimal("60")
        assert cr.payment_status == "partially_paid"
        assert branch.balance_usd == Decimal("440")  # 500 - 60 remaining paid


def test_cancel_with_no_payment_is_rejected():
    tenant = make_tenant("t_cancel_no_payment")
    finance = make_finance_user("cancel_no_payment_finance", tenant)
    with schema_context(tenant.schema_name):
        cr = make_approved_request(amount=Decimal("50"), requested_by=finance)
        resp = cancel_payment(finance, tenant, cr.id)
        assert resp.status_code == 400


def test_bulk_cancel_reverses_all_requests_and_shared_charges():
    tenant = make_tenant("t_bulk_cancel")
    finance = make_finance_user("bulk_cancel_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BCNCL1", balance_usd=Decimal("1000"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr1 = make_approved_request(amount=Decimal("100"), requested_by=finance)
        cr2 = make_approved_request(amount=Decimal("200"), requested_by=finance)

        pay_resp = bulk_pay(finance, tenant, {
            "cash_requests": [str(cr1.id), str(cr2.id)], "branch": str(branch.id),
            "payment_method": "cash", "total_charges": "10",
        })
        assert pay_resp.status_code == 201
        batch_id = pay_resp.data["batch"]["id"]

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("690")  # 1000 - 100 - 200 - 10

        cancel_resp = cancel_batch(finance, tenant, batch_id, {"reason": "batch error"})
        assert cancel_resp.status_code == 200

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("1000")  # fully restored

        cr1.refresh_from_db()
        cr2.refresh_from_db()
        assert cr1.payment_status == "not_paid"
        assert cr2.payment_status == "not_paid"

        batch = BulkPaymentBatch.objects.get(pk=batch_id)
        assert batch.cancelled_at is not None
        assert batch.cancelled_by_id == finance.id


def test_bulk_cancel_twice_is_rejected():
    tenant = make_tenant("t_bulk_cancel_twice")
    finance = make_finance_user("bulk_cancel_twice_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="BCNCL2", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("50"), requested_by=finance)
        pay_resp = bulk_pay(finance, tenant, {"cash_requests": [str(cr.id)], "branch": str(branch.id), "payment_method": "cash"})
        batch_id = pay_resp.data["batch"]["id"]

        assert cancel_batch(finance, tenant, batch_id).status_code == 200
        second = cancel_batch(finance, tenant, batch_id)
        assert second.status_code == 400


# ── Pre-payment validation (advisory) ──────────────────────────────────────

def test_validate_payment_reports_insufficient_funds_without_mutating():
    tenant = make_tenant("t_validate_insufficient")
    finance = make_finance_user("validate_insufficient_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="VAL1", balance_usd=Decimal("30"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)

        resp = validate_payment(finance, tenant, cr.id, "payment_method=cash")
        assert resp.status_code == 200
        assert resp.data["can_process"] is False
        assert resp.data["error_code"] == "INSUFFICIENT_FUNDS"

        branch.refresh_from_db()
        cr.refresh_from_db()
        assert branch.balance_usd == Decimal("30")  # untouched — advisory only
        assert cr.payment_status == "not_paid"


def test_validate_payment_reports_success():
    tenant = make_tenant("t_validate_ok")
    finance = make_finance_user("validate_ok_finance", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="VAL2", balance_usd=Decimal("500"))
        BranchAuthorization.objects.create(branch=branch, user=finance)
        cr = make_approved_request(amount=Decimal("100"), requested_by=finance)

        resp = validate_payment(finance, tenant, cr.id, "payment_method=cash")
        assert resp.status_code == 200
        assert resp.data["can_process"] is True
        assert resp.data["branch_name"] == "HQ"


# ── Stats ───────────────────────────────────────────────────────────────────

def test_stats_aggregates_by_status_and_classification():
    tenant = make_tenant("t_stats")
    finance = make_finance_user("stats_finance", tenant)
    with schema_context(tenant.schema_name):
        cr1 = CashRequest.objects.create(
            description="Office supplies", currency="USD", amount_requested=Decimal("40"),
            requested_by=finance, is_office_request=True,
        )
        cr2 = CashRequest.objects.create(
            description="Transport", currency="USD", amount_requested=Decimal("60"),
            requested_by=finance, is_transportation_request=True,
        )
        cr2.approve(finance, amount=Decimal("60"))

        resp = stats(finance, tenant)
        assert resp.status_code == 200
        assert resp.data["overall"]["total_requests"] == 2
        assert resp.data["overall"]["total_amount"] == Decimal("100")
        assert resp.data["by_classification"]["office"] == 1
        assert resp.data["by_classification"]["transportation"] == 1
        status_counts = {row["approval_status"]: row["count"] for row in resp.data["by_approval_status"]}
        assert status_counts.get("pending") == 1
        assert status_counts.get("approved") == 1

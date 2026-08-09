"""Module 1 / Phase C — BranchTransaction ledger: deposits, transfers,
Finance-HOD approval, and the concurrency guarantees around shared balances.
"""
import threading
import uuid
from decimal import Decimal

import pytest
from django.apps import apps as django_apps
from django.db import connections
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

# `transaction=True` tests need real cross-thread commits (see the
# concurrency tests below), but pytest-django's/Django's own teardown flush
# for such tests fails in this project specifically: TRUNCATE without
# CASCADE is rejected by Postgres because tenant-app tables (e.g.
# fleet.Vehicle) hold an FK to the shared-schema accounts.User — a
# structural property of the shared/tenant schema split, present regardless
# of what any individual test does. Passing `available_apps` (the full
# installed-app list, so nothing is actually restricted) is Django's own
# documented switch for `allow_cascade=True` on that teardown flush.
_ALL_APP_NAMES = [app_config.name for app_config in django_apps.get_app_configs()]

from apps.accounts.models import Membership, User
from apps.branches.models import Branch, BranchTransaction
from apps.branches.views import BranchTransactionViewSet, BranchViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password="x")


def make_hof(username, tenant):
    user = make_user(username)
    Membership.objects.create(user=user, tenant=tenant, role="staff", archetype="finance", status="active")
    return user


def request_for(user, tenant, data=None):
    req = APIRequestFactory().post("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return req


def approve(user, tenant, txn_id, reason=""):
    view = BranchTransactionViewSet.as_view({"post": "approve"})
    return view(request_for(user, tenant, {"reason": reason}), pk=str(txn_id))


def reject(user, tenant, txn_id, reason=""):
    view = BranchTransactionViewSet.as_view({"post": "reject"})
    return view(request_for(user, tenant, {"reason": reason}), pk=str(txn_id))


# ── Approve: deposit ─────────────────────────────────────────────────────

def test_approve_deposit_updates_balance_with_correct_before_after_snapshot():
    tenant = make_tenant("t_approve_deposit")
    hof = make_hof("hof_deposit", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="DEP1", balance_usd=Decimal("100"))
        txn = BranchTransaction.objects.create(
            branch=branch, transaction_type="deposit", currency="USD", amount=Decimal("50"),
            status="Pending", current_status="Pending Approval",
        )

        resp = approve(hof, tenant, txn.id)
        assert resp.status_code == 200

        branch.refresh_from_db()
        txn.refresh_from_db()
        assert branch.balance_usd == Decimal("150")
        assert txn.balance_before == Decimal("100")
        assert txn.balance_after == Decimal("150")
        assert txn.status == "Active"
        assert txn.current_status == "Approved"
        assert txn.decided_by_id == hof.id


def test_reject_deposit_leaves_balance_untouched():
    tenant = make_tenant("t_reject_deposit")
    hof = make_hof("hof_reject", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="REJ1", balance_usd=Decimal("100"))
        txn = BranchTransaction.objects.create(
            branch=branch, transaction_type="deposit", currency="USD", amount=Decimal("50"),
            status="Pending", current_status="Pending Approval",
        )

        resp = reject(hof, tenant, txn.id, reason="duplicate request")
        assert resp.status_code == 200

        branch.refresh_from_db()
        txn.refresh_from_db()
        assert branch.balance_usd == Decimal("100")  # untouched
        assert txn.status == "Canceled"
        assert txn.current_status == "Rejected"
        assert "duplicate request" in txn.description


def test_approve_or_reject_on_non_pending_transaction_returns_404():
    tenant = make_tenant("t_not_pending")
    hof = make_hof("hof_not_pending", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="NP1")
        txn = BranchTransaction.objects.create(
            branch=branch, transaction_type="deposit", currency="USD", amount=Decimal("10"),
            status="Active", current_status="Approved",  # already decided
        )
        assert approve(hof, tenant, txn.id).status_code == 404
        assert reject(hof, tenant, txn.id).status_code == 404


# ── Approve: transfer ────────────────────────────────────────────────────

def test_approve_transfer_debits_source_credits_destination_and_pairs_transfer_in():
    tenant = make_tenant("t_approve_transfer")
    hof = make_hof("hof_transfer", tenant)
    with schema_context(tenant.schema_name):
        source = Branch.objects.create(name="Source", branch_code="SRC1", balance_usd=Decimal("100"))
        dest = Branch.objects.create(name="Dest", branch_code="DST1", balance_usd=Decimal("20"))
        txn = BranchTransaction.objects.create(
            branch=source, destination_branch=dest, transaction_type="transfer_out",
            currency="USD", amount=Decimal("40"), status="Pending", current_status="Pending Approval",
        )

        resp = approve(hof, tenant, txn.id)
        assert resp.status_code == 200

        source.refresh_from_db()
        dest.refresh_from_db()
        txn.refresh_from_db()
        assert source.balance_usd == Decimal("60")
        assert dest.balance_usd == Decimal("60")
        assert txn.balance_before == Decimal("100")
        assert txn.balance_after == Decimal("60")

        transfer_in = BranchTransaction.objects.get(branch=dest, transaction_type="transfer_in")
        assert transfer_in.balance_before == Decimal("20")
        assert transfer_in.balance_after == Decimal("60")
        assert transfer_in.status == "Active"
        assert transfer_in.amount == Decimal("40")


def test_approve_transfer_rejects_when_source_balance_insufficient():
    tenant = make_tenant("t_transfer_insufficient")
    hof = make_hof("hof_insufficient", tenant)
    with schema_context(tenant.schema_name):
        source = Branch.objects.create(name="Source", branch_code="SRC2", balance_usd=Decimal("30"))
        dest = Branch.objects.create(name="Dest", branch_code="DST2")
        txn = BranchTransaction.objects.create(
            branch=source, destination_branch=dest, transaction_type="transfer_out",
            currency="USD", amount=Decimal("40"), status="Pending", current_status="Pending Approval",
        )

        resp = approve(hof, tenant, txn.id)
        assert resp.status_code == 400

        source.refresh_from_db()
        txn.refresh_from_db()
        assert source.balance_usd == Decimal("30")  # untouched
        assert txn.status == "Pending"  # still pending, not silently marked failed
        assert not BranchTransaction.objects.filter(transaction_type="transfer_in").exists()


def test_approve_transfer_rejects_when_destination_inactive():
    tenant = make_tenant("t_transfer_dest_inactive")
    hof = make_hof("hof_dest_inactive", tenant)
    with schema_context(tenant.schema_name):
        source = Branch.objects.create(name="Source", branch_code="SRC3", balance_usd=Decimal("100"))
        dest = Branch.objects.create(name="Dest", branch_code="DST3")
        dest.suspend()
        txn = BranchTransaction.objects.create(
            branch=source, destination_branch=dest, transaction_type="transfer_out",
            currency="USD", amount=Decimal("10"), status="Pending", current_status="Pending Approval",
        )

        resp = approve(hof, tenant, txn.id)
        assert resp.status_code == 400
        source.refresh_from_db()
        assert source.balance_usd == Decimal("100")


# ── Permission gating ─────────────────────────────────────────────────────

def test_approve_denied_for_non_head_of_finance():
    tenant = make_tenant("t_approve_denied")
    owner = make_user("approve_denied_owner")
    Membership.objects.create(user=owner, tenant=tenant, role="owner", status="active")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="DEN1", balance_usd=Decimal("100"))
        txn = BranchTransaction.objects.create(
            branch=branch, transaction_type="deposit", currency="USD", amount=Decimal("10"),
            status="Pending", current_status="Pending Approval",
        )
        resp = approve(owner, tenant, txn.id)
        assert resp.status_code == 403
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("100")


# ── Deposit / transfer creation ──────────────────────────────────────────

def test_create_deposit_request_does_not_touch_balance():
    tenant = make_tenant("t_create_deposit")
    hof = make_hof("hof_create_deposit", tenant)
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="CD1", balance_usd=Decimal("100"))
        view = BranchViewSet.as_view({"post": "deposits"})
        resp = view(request_for(hof, tenant, {"amount": "25", "currency": "USD"}), pk=str(branch.id))
        assert resp.status_code == 201

        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("100")  # unchanged until approval
        txn = BranchTransaction.objects.get(branch=branch)
        assert txn.status == "Pending"
        assert txn.amount == Decimal("25")


def test_create_deposit_request_denied_for_unauthorized_staff():
    tenant = make_tenant("t_create_deposit_denied")
    staff = make_user("create_deposit_denied_staff")
    Membership.objects.create(user=staff, tenant=tenant, role="staff", status="active")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="HQ", branch_code="CD2")
        view = BranchViewSet.as_view({"post": "deposits"})
        resp = view(request_for(staff, tenant, {"amount": "25", "currency": "USD"}), pk=str(branch.id))
        assert resp.status_code == 403
        assert not BranchTransaction.objects.filter(branch=branch).exists()


def test_create_transfer_request_normalizes_currency_alias():
    tenant = make_tenant("t_create_transfer_alias")
    hof = make_hof("hof_transfer_alias", tenant)
    with schema_context(tenant.schema_name):
        source = Branch.objects.create(name="Source", branch_code="CT1", balance_tzs=Decimal("1000"))
        dest = Branch.objects.create(name="Dest", branch_code="CT2")
        view = BranchViewSet.as_view({"post": "transfers"})
        resp = view(
            request_for(hof, tenant, {"destination_branch": str(dest.id), "amount": "100", "currency": "Tsh"}),
            pk=str(source.id),
        )
        assert resp.status_code == 201
        txn = BranchTransaction.objects.get(branch=source)
        assert txn.currency == "TZS"  # alias normalized to canonical before storage


# ── Concurrency ───────────────────────────────────────────────────────────

@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_transfers_do_not_oversell_branch_balance():
    """Two transfer_out requests for 80 each from a branch holding 100.
    Only one may succeed past the balance check, and the final balance must
    reflect exactly one debit, not a lost update or a double-debit."""
    suffix = uuid.uuid4().hex[:8]
    tenant = Tenant.objects.create(schema_name=f"t_concurrent_transfer_{suffix}", name="t_concurrent_transfer")
    hof = User.objects.create_user(username=f"hof_concurrent_transfer_{suffix}", email=f"hct_{suffix}@example.com", password="x")
    Membership.objects.create(user=hof, tenant=tenant, role="staff", archetype="finance", status="active")

    with schema_context(tenant.schema_name):
        source = Branch.objects.create(name="Source", branch_code="RACE1", balance_usd=Decimal("100"))
        dest = Branch.objects.create(name="Dest", branch_code="RACE2")
        txn1 = BranchTransaction.objects.create(
            branch=source, destination_branch=dest, transaction_type="transfer_out",
            currency="USD", amount=Decimal("80"), status="Pending", current_status="Pending Approval",
        )
        txn2 = BranchTransaction.objects.create(
            branch=source, destination_branch=dest, transaction_type="transfer_out",
            currency="USD", amount=Decimal("80"), status="Pending", current_status="Pending Approval",
        )

    results = {}
    barrier = threading.Barrier(2)

    def worker(txn_id, key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            results[key] = approve(hof, tenant, txn_id).status_code
        connections.close_all()

    t1 = threading.Thread(target=worker, args=(txn1.id, "t1"))
    t2 = threading.Thread(target=worker, args=(txn2.id, "t2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert sorted(results.values()) == [200, 400]  # exactly one succeeds
    with schema_context(tenant.schema_name):
        source.refresh_from_db()
        dest.refresh_from_db()
        assert source.balance_usd == Decimal("20")   # 100 - 80, never negative, never double-debited
        assert dest.balance_usd == Decimal("80")


@pytest.mark.django_db(transaction=True, available_apps=_ALL_APP_NAMES)
def test_concurrent_deposit_approvals_do_not_lose_an_update():
    """Two deposits (30 and 50) approved at the same time against the same
    branch/currency must both land — this is exactly the lost-update shape
    a read-then-write without a row lock would silently drop."""
    suffix = uuid.uuid4().hex[:8]
    tenant = Tenant.objects.create(schema_name=f"t_concurrent_deposit_{suffix}", name="t_concurrent_deposit")
    hof = User.objects.create_user(username=f"hof_concurrent_deposit_{suffix}", email=f"hcd_{suffix}@example.com", password="x")
    Membership.objects.create(user=hof, tenant=tenant, role="staff", archetype="finance", status="active")

    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="Branch", branch_code="RACE3")
        txn1 = BranchTransaction.objects.create(
            branch=branch, transaction_type="deposit", currency="USD", amount=Decimal("30"),
            status="Pending", current_status="Pending Approval",
        )
        txn2 = BranchTransaction.objects.create(
            branch=branch, transaction_type="deposit", currency="USD", amount=Decimal("50"),
            status="Pending", current_status="Pending Approval",
        )

    results = {}
    barrier = threading.Barrier(2)

    def worker(txn_id, key):
        barrier.wait()
        with schema_context(tenant.schema_name):
            results[key] = approve(hof, tenant, txn_id).status_code
        connections.close_all()

    t1 = threading.Thread(target=worker, args=(txn1.id, "t1"))
    t2 = threading.Thread(target=worker, args=(txn2.id, "t2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert sorted(results.values()) == [200, 200]
    with schema_context(tenant.schema_name):
        branch.refresh_from_db()
        assert branch.balance_usd == Decimal("80")  # both credits applied, none lost

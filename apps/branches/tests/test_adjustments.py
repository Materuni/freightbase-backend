"""Branch balance adjustments: requested with a reason, moved only on
Finance-HOD approval, counted by the balance check (Thosmamis parity)."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.branches.models import Branch, BranchAuthorization, BranchTransaction
from apps.branches.services.balance_check import build_balance_check
from apps.branches.views.branch import BranchViewSet
from apps.branches.views.transaction import BranchTransactionViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db
D = Decimal


def _user(name, tenant, **m):
    u = User.objects.create_user(username=name, email=f"{name}@example.com", password="x")
    Membership.objects.create(user=u, tenant=tenant, status="active", **{"role": "staff", **m})
    return u


def _post(view, action, user, tenant, pk, data):
    req = APIRequestFactory().post("/", data, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return view.as_view({"post": action})(req, pk=str(pk))


def test_adjustment_waits_for_approval_then_moves_and_balances():
    tenant = Tenant.objects.create(schema_name="t_adj_flow", name="t_adj_flow")
    with schema_context(tenant.schema_name):
        cashier = _user("adj_cashier", tenant, archetype="cashier")
        head = _user("adj_head", tenant, archetype="finance")
        branch = Branch.objects.create(name="Iringa", branch_code="IRI", balance_tzs=D("1000"))
        BranchAuthorization.objects.create(branch=branch, user=cashier)

        resp = _post(BranchViewSet, "adjustments", cashier, tenant, branch.pk,
                     {"currency": "TZS", "direction": "down", "amount": "250", "reason": "Till count short"})
        assert resp.status_code == 201, resp.data
        branch.refresh_from_db()
        assert branch.balance_tzs == D("1000")                       # nothing moves yet

        txn_id = resp.data["id"]
        assert _post(BranchTransactionViewSet, "approve", head, tenant, txn_id, {"reason": "Counted"}).status_code == 200
        branch.refresh_from_db()
        assert branch.balance_tzs == D("750")
        txn = BranchTransaction.objects.get(pk=txn_id)
        assert (txn.balance_before, txn.balance_after, txn.balance_effect) == (D("1000"), D("750"), "out")

        row = next(r for r in build_balance_check(Branch.objects.all(), "TZS") if r["branch_id"] == str(branch.id))
        assert row["adjustments_out"] == D("250") and row["difference"] == D("0") and row["is_balanced"]


def test_adjustment_needs_reason_and_finance_and_enough_money():
    tenant = Tenant.objects.create(schema_name="t_adj_rules", name="t_adj_rules")
    with schema_context(tenant.schema_name):
        cashier = _user("adj_c2", tenant, archetype="cashier")
        staff = _user("adj_staff", tenant)
        branch = Branch.objects.create(name="Kigoma", branch_code="KIG", balance_tzs=D("100"))
        BranchAuthorization.objects.create(branch=branch, user=cashier)
        BranchAuthorization.objects.create(branch=branch, user=staff)  # authorized, but not finance
        base = {"currency": "TZS", "direction": "up", "amount": "50"}
        assert _post(BranchViewSet, "adjustments", cashier, tenant, branch.pk, base).status_code == 400   # no reason
        assert _post(BranchViewSet, "adjustments", staff, tenant, branch.pk, {**base, "reason": "x"}).status_code == 403
        assert _post(BranchViewSet, "adjustments", cashier, tenant, branch.pk,
                     {**base, "direction": "down", "amount": "500", "reason": "x"}).status_code == 400  # holds only 100


def test_only_head_of_finance_or_branch_cashier():
    tenant = Tenant.objects.create(schema_name="t_adj_who", name="t_adj_who")
    with schema_context(tenant.schema_name):
        owner = _user("adj_owner", tenant, role="owner")
        head = _user("adj_hof", tenant, archetype="finance")
        outside_cashier = _user("adj_c3", tenant, archetype="cashier")   # not authorized on this branch
        branch = Branch.objects.create(name="Tabora", branch_code="TAB", balance_tzs=D("100"))
        body = {"currency": "TZS", "direction": "up", "amount": "10", "reason": "Found in safe"}
        assert _post(BranchViewSet, "adjustments", owner, tenant, branch.pk, body).status_code == 403
        assert _post(BranchViewSet, "adjustments", outside_cashier, tenant, branch.pk, body).status_code == 403
        assert _post(BranchViewSet, "adjustments", head, tenant, branch.pk, body).status_code == 201

"""What the branch pages read: names on transactions, people and counts on a
branch, and daily closing balances across branches."""
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import Membership, User
from apps.branches.models import Branch, BranchAuthorization, BranchTransaction
from apps.branches.views import BranchTransactionViewSet, BranchViewSet
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db

D = Decimal


def make_tenant(prefix):
    name = f"{prefix}_{uuid.uuid4().hex[:8]}"
    return Tenant.objects.create(schema_name=name, name=name)


def make_user(tenant, *, role="staff", archetype="none", first="", last=""):
    name = f"u{uuid.uuid4().hex[:8]}"
    user = User.objects.create_user(username=name, email=f"{name}@example.com", password="x",
                                    first_name=first, last_name=last)
    Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status="active")
    return user


def get(viewset, action, user, tenant, params=None, **kwargs):
    req = APIRequestFactory().get("/", params or {})
    req.tenant = tenant
    force_authenticate(req, user=user)
    resp = viewset.as_view({"get": action})(req, **kwargs)
    assert resp.status_code == 200, resp.data
    return resp.data


def rows(data):
    return data["results"] if isinstance(data, dict) and "results" in data else data


def txn(branch, kind, amount, balance_after, *, days_ago=0, hour=9, currency="TZS", status="Active", **extra):
    row = BranchTransaction.objects.create(
        branch=branch, transaction_type=kind, currency=currency, amount=D(amount),
        balance_after=D(balance_after) if balance_after is not None else None, status=status, **extra,
    )
    when = timezone.make_aware(datetime.combine(timezone.localdate() - timedelta(days=days_ago), datetime.min.time())
                               ) + timedelta(hours=hour)
    BranchTransaction.objects.filter(pk=row.pk).update(created_at=when)
    return row


def test_a_branch_carries_its_manager_parent_and_counts():
    tenant = make_tenant("t_brp_branch")
    owner = make_user(tenant, role="owner")
    manager = make_user(tenant, first="Asha", last="Mrema")
    with schema_context(tenant.schema_name):
        head = Branch.objects.create(name="Dar HQ", branch_code="DAR", is_head_office=True, manager=manager)
        Branch.objects.create(name="Tunduma", branch_code="TUN", parent_branch=head)
        closed = Branch.objects.create(name="Old depot", branch_code="OLD", parent_branch=head)
        closed.archive()
        BranchAuthorization.objects.create(branch=head, user=manager)
        BranchAuthorization.objects.create(branch=head, user=owner)

        data = get(BranchViewSet, "retrieve", owner, tenant, pk=str(head.id))
        assert data["manager_name"] == "Asha Mrema"
        assert data["sub_branches_count"] == 1          # the archived depot is not counted
        assert data["authorized_users_count"] == 2
        assert data["parent_branch_name"] is None

        listed = {b["branch_code"]: b for b in rows(get(BranchViewSet, "list", owner, tenant))}
        assert listed["TUN"]["parent_branch_name"] == "Dar HQ"
        assert listed["TUN"]["manager_name"] is None
        assert listed["TUN"]["sub_branches_count"] == 0


def test_a_transaction_carries_branch_and_people_names():
    tenant = make_tenant("t_brp_txn")
    owner = make_user(tenant, role="owner")
    clerk = make_user(tenant, first="Juma", last="Ally")
    with schema_context(tenant.schema_name):
        dar = Branch.objects.create(name="Dar HQ", branch_code="DAR")
        tun = Branch.objects.create(name="Tunduma", branch_code="TUN")
        txn(dar, "transfer_out", "500", "1500", destination_branch=tun, created_by=clerk, decided_by=owner)
        row = rows(get(BranchTransactionViewSet, "list", owner, tenant))[0]
        assert row["branch_name"] == "Dar HQ"
        assert row["destination_branch_name"] == "Tunduma"
        assert row["created_by_name"] == "Juma Ally"
        assert row["decided_by_name"] == owner.email        # no name on file: the email


def test_daily_balances_close_each_day_and_carry_idle_currencies_forward():
    tenant = make_tenant("t_brp_daily")
    owner = make_user(tenant, role="owner")
    with schema_context(tenant.schema_name):
        dar = Branch.objects.create(name="Dar HQ", branch_code="DAR")
        tun = Branch.objects.create(name="Tunduma", branch_code="TUN")
        txn(dar, "deposit", "900", "900", days_ago=60, currency="USD")      # before the window
        txn(dar, "deposit", "1000", "1000", days_ago=3, hour=8)
        txn(dar, "expense", "300", "700", days_ago=3, hour=15)
        txn(dar, "deposit", "50", "750", days_ago=3, hour=16, status="Pending", )   # not approved
        txn(dar, "transfer_out", "200", "500", days_ago=1)
        txn(tun, "transfer_in", "200", "200", days_ago=1)
        txn(tun, "external_payment", "75", None, days_ago=1)                # bank: never touched the balance

        data = get(BranchViewSet, "daily_balances", owner, tenant)
        got = [(r["branch_code"], r["date"]) for r in data["results"]]
        today = timezone.localdate()
        assert got == [("TUN", str(today - timedelta(days=1))), ("DAR", str(today - timedelta(days=1))),
                       ("DAR", str(today - timedelta(days=3)))]

        dar_first = data["results"][2]
        assert D(dar_first["closing_tzs"]) == D("700")           # the day's last approved balance
        assert D(dar_first["closing_usd"]) == D("900")           # carried in from before the window
        assert dar_first["closing_zmw"] is None                  # never moved
        assert dar_first["money_in"] == {"TZS": "1000.00"} and dar_first["money_out"] == {"TZS": "300.00"}

        dar_last, tun_row = data["results"][1], data["results"][0]
        assert D(dar_last["closing_tzs"]) == D("500") and dar_last["money_out"] == {"TZS": "200.00"}
        assert D(tun_row["closing_tzs"]) == D("200") and tun_row["money_in"] == {"TZS": "200.00"}
        assert {b["branch_code"]: b["days"] for b in data["branches"]} == {"DAR": 2, "TUN": 1}

        only = get(BranchViewSet, "daily_balances", owner, tenant, {"branch": str(tun.id)})
        assert [r["branch_code"] for r in only["results"]] == ["TUN"]
        searched = get(BranchViewSet, "daily_balances", owner, tenant, {"search": "dar"})
        assert {r["branch_code"] for r in searched["results"]} == {"DAR"}
        narrow = get(BranchViewSet, "daily_balances", owner, tenant,
                     {"date_from": str(today - timedelta(days=1)), "date_to": str(today)})
        assert {r["date"] for r in narrow["results"]} == {str(today - timedelta(days=1))}
        assert D(next(r for r in narrow["results"] if r["branch_code"] == "DAR")["closing_usd"]) == D("900")


def test_daily_balances_show_staff_only_their_branches_and_stay_in_the_tenant():
    tenant_a = make_tenant("t_brp_iso_a")
    tenant_b = make_tenant("t_brp_iso_b")
    staff = make_user(tenant_a)
    owner_b = make_user(tenant_b, role="owner")
    with schema_context(tenant_a.schema_name):
        mine = Branch.objects.create(name="Mine", branch_code="MIN")
        other = Branch.objects.create(name="Other", branch_code="OTH")
        BranchAuthorization.objects.create(branch=mine, user=staff)
        txn(mine, "deposit", "10", "10")
        txn(other, "deposit", "99", "99")
        data = get(BranchViewSet, "daily_balances", staff, tenant_a)
        assert [r["branch_code"] for r in data["results"]] == ["MIN"]
        assert [b["branch_code"] for b in data["branches"]] == ["MIN"]
    with schema_context(tenant_b.schema_name):
        data = get(BranchViewSet, "daily_balances", owner_b, tenant_b)
        assert data["results"] == [] and data["branches"] == []


# -- payment method and the paid request ----------------------------------

def _approved_request(user, method="cash", amount="100"):
    from apps.cash.models import CashRequest

    cr = CashRequest.objects.create(
        description="Fuel for T 123 ABC", currency="TZS", amount_requested=D(amount),
        preferred_payment_method=method, requested_by=user,
    )
    cr.approve(user, amount=D(amount))
    return cr


@pytest.mark.parametrize("method, kind", [("cash", "expense"), ("mobile", "expense"),
                                          ("bank", "external_payment"), ("cheque", "external_payment")])
def test_a_paid_cash_request_records_how_it_was_paid(method, kind):
    tenant = make_tenant("t_brp_method")
    finance = make_user(tenant, archetype="finance", first="Neema", last="Kweka")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="Dar HQ", branch_code="DAR", balance_tzs=D("1000"))
        cr = _approved_request(finance, method="cash")
        cr.process_payment(processed_by=finance, branch=branch, payment_method=method)
        txn = BranchTransaction.objects.get(transaction_type=kind)
        assert txn.payment_method == method

        cr.cancel_payment(cancelled_by=finance, reason="Paid twice")
        reversal = BranchTransaction.objects.get(transaction_type="reversal")
        assert reversal.payment_method == method          # a reversal carries its original's method

        row = rows(get(BranchTransactionViewSet, "list", finance, tenant))
        assert {r["payment_method"] for r in row} == {method}


def test_deposit_and_transfer_keep_the_chosen_method_and_the_transfer_in_follows():
    from apps.branches.views import BranchViewSet as Branches

    tenant = make_tenant("t_brp_method_dep")
    owner = make_user(tenant, role="owner")
    hof = make_user(tenant, archetype="finance", role="hod")
    with schema_context(tenant.schema_name):
        dar = Branch.objects.create(name="Dar HQ", branch_code="DAR", balance_tzs=D("1000"))
        tun = Branch.objects.create(name="Tunduma", branch_code="TUN")

        def post(viewset, action, user, data, pk):
            req = APIRequestFactory().post("/", data, format="json")
            req.tenant = tenant
            force_authenticate(req, user=user)
            return viewset.as_view({"post": action})(req, pk=str(pk))

        dep = post(Branches, "deposits", owner, {"amount": "50", "currency": "TZS", "payment_method": "bank"}, dar.id)
        assert dep.status_code == 201, dep.data
        assert dep.data["payment_method"] == "bank"
        plain = post(Branches, "deposits", owner, {"amount": "5", "currency": "TZS"}, dar.id)
        assert plain.data["payment_method"] == "cash"
        bad = post(Branches, "deposits", owner, {"amount": "5", "currency": "TZS", "payment_method": "barter"}, dar.id)
        assert bad.status_code == 400

        out = post(Branches, "transfers", owner,
                   {"amount": "100", "currency": "TZS", "destination_branch": str(tun.id), "payment_method": "mobile"}, dar.id)
        assert out.status_code == 201, out.data
        approved = post(BranchTransactionViewSet, "approve", hof, {}, out.data["id"])
        assert approved.status_code == 200, approved.data
        assert BranchTransaction.objects.get(transaction_type="transfer_in").payment_method == "mobile"


def test_transaction_details_show_the_cash_request_it_paid():
    tenant = make_tenant("t_brp_source")
    finance = make_user(tenant, archetype="finance", first="Neema", last="Kweka")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="Dar HQ", branch_code="DAR", balance_tzs=D("1000"))
        cr = _approved_request(finance, amount="250")
        cr.process_payment(processed_by=finance, branch=branch, payment_method="cash", transaction_charges=D("5"))
        txn = BranchTransaction.objects.get(transaction_type="expense")

        detail = get(BranchTransactionViewSet, "retrieve", finance, tenant, pk=str(txn.id))
        assert D(detail["principal_amount"]) == D("250") and D(detail["fee_amount"]) == D("5")
        src = detail["source"]
        assert src["kind"] == "cashrequest" and src["label"] == "Cash request"
        assert src["title"] == cr.request_number and src["id"] == str(cr.id)
        assert src["description"] == "Fuel for T 123 ABC"
        assert D(src["amount_approved"]) == D("250") and D(src["amount_paid"]) == D("250")
        assert src["requested_by"] == "Neema Kweka" and src["approved_by"] == "Neema Kweka"

        # The list never reads the source (no query per row).
        assert "source" not in rows(get(BranchTransactionViewSet, "list", finance, tenant))[0]

        plain = BranchTransaction.objects.create(branch=branch, transaction_type="deposit", currency="TZS", amount=D("1"))
        assert get(BranchTransactionViewSet, "retrieve", finance, tenant, pk=str(plain.id))["source"] is None


def test_every_balance_move_keeps_a_snapshot_and_says_which_way_it_went():
    """The money lines (sum of in − out) and the balance must agree. A
    reversal puts money back only when the payment it undid came out of the
    branch; reversing a bank payment changes nothing, and says so."""
    tenant = make_tenant("t_brp_effect")
    finance = make_user(tenant, archetype="finance", first="Neema", last="Kweka")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="Dar HQ", branch_code="DAR", balance_tzs=D("1000"))
        cash = _approved_request(finance, amount="100")
        cash.process_payment(processed_by=finance, branch=branch, payment_method="cash")
        cash.cancel_payment(cancelled_by=finance, reason="Paid twice")
        bank = _approved_request(finance, amount="40")
        bank.process_payment(processed_by=finance, branch=branch, payment_method="bank")
        bank.cancel_payment(cancelled_by=finance, reason="Wrong account")

        listed = rows(get(BranchTransactionViewSet, "list", finance, tenant))
        by = {(r["transaction_type"], r["payment_method"]): r for r in listed}
        assert by[("expense", "cash")]["balance_effect"] == "out"
        assert by[("reversal", "cash")]["balance_effect"] == "in"
        assert D(by[("reversal", "cash")]["balance_before"]) == D("900")
        assert D(by[("reversal", "cash")]["balance_after"]) == D("1000")
        assert by[("external_payment", "bank")]["balance_effect"] == "none"
        assert by[("reversal", "bank")]["balance_effect"] == "none"
        assert by[("reversal", "bank")]["balance_after"] is None

        net = sum((D(r["amount"]) * {"in": 1, "out": -1, "none": 0}[r["balance_effect"]]) for r in listed)
        branch.refresh_from_db()
        assert D("1000") + net == branch.balance_tzs      # opening + net movement = balance


def test_the_snapshot_backfill_walks_back_from_todays_balance():
    import importlib

    from django.apps import apps as django_apps

    backfill = importlib.import_module("apps.branches.migrations.0008_backfill_balance_snapshots").backfill
    tenant = make_tenant("t_brp_backfill")
    with schema_context(tenant.schema_name):
        branch = Branch.objects.create(name="Dar HQ", branch_code="DAR", balance_tzs=D("850"))
        txn(branch, "deposit", "1000", "1000", days_ago=5, balance_before=D("0"))           # has its snapshot
        paid = txn(branch, "expense", "200", None, days_ago=4)                                # written without one
        back = txn(branch, "reversal", "200", None, days_ago=3, is_reversal=True)
        BranchTransaction.objects.filter(pk=paid.pk).update(reversed_by=back)
        txn(branch, "external_payment", "75", None, days_ago=2)                               # bank: no move
        txn(branch, "expense", "150", None, days_ago=1)                                       # e.g. fuel top-up
        txn(branch, "deposit", "999", None, days_ago=1, status="Pending")                    # not approved

        backfill(django_apps, None)

        got = {r.transaction_type + str(r.amount): (r.balance_before, r.balance_after)
               for r in BranchTransaction.objects.all()}
        assert got["deposit1000.00"] == (D("0"), D("1000"))
        assert got["expense200.00"] == (D("1000"), D("800"))
        assert got["reversal200.00"] == (D("800"), D("1000"))
        assert got["external_payment75.00"] == (None, None)
        assert got["expense150.00"] == (D("1000"), D("850"))
        assert got["deposit999.00"] == (None, None)

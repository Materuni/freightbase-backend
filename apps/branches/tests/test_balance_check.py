"""Branch balance check: opening + in − out = expected; snapshots unbroken."""
from decimal import Decimal

import pytest
from django_tenants.utils import schema_context

from apps.branches.models import Branch, BranchTransaction
from apps.branches.services.balance_check import build_balance_check
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db
D = Decimal


def _tx(branch, kind, amount, before, after, **kw):
    return BranchTransaction.objects.create(branch=branch, transaction_type=kind, currency="TZS", amount=D(amount),
                                            status="Active", balance_before=D(before), balance_after=D(after), **kw)


def _row(results, branch):
    return next(r for r in results if r["branch_id"] == str(branch.id) and r["currency"] == "TZS")


def test_balanced_ledger_and_bank_payments_ignored():
    tenant = Tenant.objects.create(schema_name="t_bc_ok", name="t_bc_ok")
    with schema_context(tenant.schema_name):
        b = Branch.objects.create(name="HQ", branch_code="HQ1", balance_tzs=D("1300"))
        _tx(b, "deposit", "1000", "500", "1500")
        _tx(b, "expense", "200", "1500", "1300")
        BranchTransaction.objects.create(branch=b, transaction_type="external_payment", currency="TZS",
                                         amount=D("999"), status="Active")  # bank: never touches the till
        r = _row(build_balance_check(Branch.objects.all(), "TZS"), b)
        assert r["opening_balance"] == D("500")
        assert r["money_in"] == D("1000") and r["money_out"] == D("200")
        assert r["expected_current_balance"] == D("1300")
        assert r["difference"] == D("0") and r["is_balanced"] is True
        assert r["outside_till"] == D("999")


def test_manual_edit_shows_as_off_and_gap_is_found():
    tenant = Tenant.objects.create(schema_name="t_bc_off", name="t_bc_off")
    with schema_context(tenant.schema_name):
        b = Branch.objects.create(name="Mbeya", branch_code="MB1", balance_tzs=D("1450"))  # edited by hand: +150
        _tx(b, "deposit", "1000", "0", "1000")
        _tx(b, "expense", "100", "1200", "1100")  # snapshot jumped 200 with nothing recorded
        r = _row(build_balance_check(Branch.objects.all(), "TZS"), b)
        assert r["is_balanced"] is False
        assert r["difference"] == D("550")  # 1450 held vs 0 + 1000 − 100
        assert r["break_count"] == 1 and r["breaks"][0]["kind"] == "gap" and r["breaks"][0]["gap"] == D("200")

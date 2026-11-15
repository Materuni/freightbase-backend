"""Branch balance check: does the ledger add up to the balance we hold?
(Port of Thosmamis apps/accounts/services/balance_check.py.)

For each branch and currency it answers three questions:

1. Movement: opening + money in − money out = expected balance.
2. Is the ledger unbroken? Each row should move the balance by exactly its own
   amount (balance_after − balance_before), and each row's balance_before
   should equal the previous row's balance_after. A gap means the balance
   changed with nothing recorded behind it (a manual edit, or a code path that
   moved money without a transaction) or a row carries a wrong snapshot.
3. Does the branch's stored balance today match what the ledger says?

Only approved rows count (status "Active"). Deposits and outgoing transfers
touch the balance when approved, so they sit in the ledger at their approval
time; everything else at creation. Bank/cheque payments (external_payment) and
their reversals never touch the till.
"""
from collections import defaultdict
from decimal import Decimal

from apps.branches.models import Branch, BranchTransaction

ZERO = Decimal("0.00")
CURRENCY_FIELD = {"TZS": "balance_tzs", "USD": "balance_usd", "ZMW": "balance_kwacha"}
APPROVAL_TIMED = ("deposit", "transfer_out", "adjustment_in", "adjustment_out")
MAX_BREAKS_LISTED = 10


def signed_change(tx):
    """What this row should do to the till, by its kind (not by its snapshot)."""
    amount = tx.amount or ZERO
    if tx.transaction_type in BranchTransaction.MONEY_IN:
        return amount
    if tx.transaction_type in BranchTransaction.MONEY_OUT:
        return -amount
    if tx.transaction_type == "reversal":
        undone = getattr(tx, "reverses", None)
        return amount if undone is not None and undone.transaction_type == "expense" else ZERO
    return ZERO  # external_payment: settled outside the branch till


def _at(tx):
    if tx.transaction_type in APPROVAL_TIMED and tx.updated_at:
        return tx.updated_at
    return tx.created_at


def _find_breaks(rows):
    breaks, previous = [], None
    for tx in rows:
        change = signed_change(tx)
        if change == ZERO:
            continue  # bank/cheque payment or its reversal: not part of the till
        if tx.balance_before is not None and tx.balance_after is not None:
            recorded = tx.balance_after - tx.balance_before
            if recorded != change:
                breaks.append({"kind": "row_mismatch", "transaction_id": str(tx.id), "transaction_type": tx.transaction_type,
                               "at": _at(tx), "expected_change": change, "recorded_change": recorded, "gap": recorded - change})
        if (previous is not None and tx.balance_before is not None
                and tx.balance_before != previous.balance_after):
            breaks.append({"kind": "gap", "transaction_id": str(tx.id), "transaction_type": tx.transaction_type,
                           "at": _at(tx), "previous_transaction_id": str(previous.id),
                           "previous_balance_after": previous.balance_after, "balance_before": tx.balance_before,
                           "gap": tx.balance_before - previous.balance_after})
        if tx.balance_after is not None and change != ZERO:
            previous = tx
    return breaks


def build_balance_check(branches, currency=None):
    """branches: Branch queryset the user may see. Checks the whole history."""
    currencies = [currency] if currency in CURRENCY_FIELD else list(CURRENCY_FIELD)
    branches = list(branches.order_by("name"))
    rows = (BranchTransaction.objects.filter(status="Active", branch__in=branches, currency__in=currencies)
            .select_related("reverses").only(
                "id", "branch_id", "transaction_type", "currency", "amount", "balance_before", "balance_after",
                "created_at", "updated_at", "reverses__transaction_type"))
    groups = defaultdict(list)
    for tx in rows:
        groups[(tx.branch_id, tx.currency)].append(tx)

    results = []
    for cur in currencies:
        for branch in branches:
            current = getattr(branch, CURRENCY_FIELD[cur]) or ZERO
            ordered = sorted(groups.get((branch.id, cur), []), key=lambda t: (_at(t), str(t.id)))
            if not ordered and current == ZERO:
                continue  # nothing held, nothing moved: not worth a row
            totals = defaultdict(lambda: ZERO)
            outside = ZERO
            for tx in ordered:
                change = signed_change(tx)
                if change == ZERO:
                    outside += tx.amount or ZERO
                else:
                    totals[tx.transaction_type] += tx.amount or ZERO
            money_in = sum((totals[t] for t in BranchTransaction.MONEY_IN), ZERO) + totals["reversal"]
            money_out = sum((totals[t] for t in BranchTransaction.MONEY_OUT), ZERO)
            net = money_in - money_out

            movers = [tx for tx in ordered if signed_change(tx) != ZERO]
            first = next((tx for tx in movers if tx.balance_before is not None), None)
            opening_assumed = first is None
            opening = ZERO if first is None else first.balance_before
            if first is not None:
                for tx in movers:  # movements recorded before the first snapshot
                    if tx is first:
                        break
                    opening -= signed_change(tx)
            expected = opening + net
            difference = current - expected
            breaks = _find_breaks(ordered)
            results.append({
                "branch_id": str(branch.id), "branch_name": branch.name, "branch_active": branch.status == "active",
                "currency": cur, "transactions": len(ordered),
                "opening_balance": opening, "opening_assumed": opening_assumed,
                "deposits": totals["deposit"], "transfers_in": totals["transfer_in"], "reversals": totals["reversal"],
                "money_in": money_in,
                "adjustments_in": totals["adjustment_in"], "adjustments_out": totals["adjustment_out"],
                "expenses": totals["expense"], "transfers_out": totals["transfer_out"], "money_out": money_out,
                "outside_till": outside, "net_movement": net,
                "expected_current_balance": expected, "current_balance": current, "difference": difference,
                "is_balanced": difference == ZERO and not breaks,
                "break_count": len(breaks), "breaks": breaks[:MAX_BREAKS_LISTED],
            })
    return results


def serialize(results):
    def convert(v):
        if isinstance(v, Decimal):
            return str(v)
        if hasattr(v, "isoformat"):
            return v.isoformat()
        if isinstance(v, list):
            return [convert(x) for x in v]
        if isinstance(v, dict):
            return {k: convert(x) for k, x in v.items()}
        return v
    return [convert(r) for r in results]

from decimal import Decimal

from django.db import migrations

FIELD = {"TZS": "balance_tzs", "USD": "balance_usd", "ZMW": "balance_kwacha"}


def effect(row, undone_type):
    """Same rule as BranchTransaction.balance_effect, for rows without a
    snapshot (historical models carry no properties)."""
    if row.transaction_type in ("deposit", "transfer_in"):
        return 1
    if row.transaction_type in ("expense", "transfer_out"):
        return -1
    if row.transaction_type == "reversal" and undone_type == "expense":
        return 1
    return 0


def backfill(apps, schema_editor):
    """Give a balance snapshot to approved rows that moved a branch balance
    but were written without one: reversals of cash payments, bulk-payment
    charges, and fuel-provider top-ups and repayments.

    Walks each branch's rows in one currency from newest to oldest, starting
    at today's balance: a row that has a snapshot re-anchors the walk on its
    `balance_before`; one without gets `after = running`, `before = running −
    its effect`. Rows that already have a snapshot are never changed."""
    Branch = apps.get_model("branches", "Branch")
    BranchTransaction = apps.get_model("branches", "BranchTransaction")
    undone = dict(
        BranchTransaction.objects.filter(reversed_by__isnull=False).values_list("reversed_by_id", "transaction_type")
    )
    for branch in Branch.objects.all():
        for currency, field in FIELD.items():
            running = getattr(branch, field) or Decimal("0.00")
            rows = BranchTransaction.objects.filter(branch=branch, currency=currency, status="Active").order_by("-created_at", "-id")
            for row in rows:
                if row.balance_before is not None and row.balance_after is not None:
                    running = row.balance_before
                    continue
                sign = effect(row, undone.get(row.id))
                if sign == 0:
                    continue
                after = running
                before = after - sign * row.amount
                BranchTransaction.objects.filter(pk=row.pk).update(balance_before=before, balance_after=after)
                running = before


class Migration(migrations.Migration):
    dependencies = [("branches", "0007_branchtransaction_payment_method")]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]

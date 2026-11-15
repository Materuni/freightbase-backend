from django.db import models

from apps.core.models import StatusModel


class SettlementLedgerEntry(StatusModel):
    """An immutable audit-trail row for a FuelProvider cash/credit balance
    change. Matches Thosmamis's live `SettlementLedgerEntry`
    (`apps/fuel_management/models/ledger.py`) for its cash/credit fields;
    `medium` is kept (not just `entry_type`) so a future tire-barter phase
    (Module 13) is purely additive -- start creating `medium='tire'` rows
    then, no migration needed on this model. `tire_specification`/
    `tire_inventory_lot`/`quantity_tires` deliberately not ported this
    phase -- see rules.md.

    `fuel_order` is a real FK, not Thosmamis's JSON `metadata` blob
    (`metadata={'fuel_order_id': ...}`) -- a deliberate improvement: a
    queryable FK is strictly better than an unindexed JSON key for "which
    entries came from this order," and this program has already made the
    same call elsewhere (e.g. `DeductionPayment.salary`, Module 5)."""

    ENTRY_TYPE = [
        ("deposit", "Deposit"), ("withdrawal", "Withdrawal"),
        ("credit_purchase", "Credit Purchase"), ("credit_repayment", "Credit Repayment"),
        ("adjustment", "Adjustment"),
    ]
    MEDIUM = [("cash", "Cash"), ("tire", "Tire")]

    provider = models.ForeignKey("fuel.FuelProvider", on_delete=models.PROTECT, related_name="ledger_entries")
    fuel_order = models.ForeignKey(
        "fuel.FuelOrder", null=True, blank=True, on_delete=models.SET_NULL, related_name="ledger_entries",
    )
    entry_type = models.CharField(max_length=20, choices=ENTRY_TYPE)
    medium = models.CharField(max_length=10, choices=MEDIUM, default="cash")
    amount_currency = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, default="TZS")
    balance_before = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    balance_after = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    reference_code = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="settlement_ledger_entries")
    # One per deposit/repayment attempt (apps.core.payments): the same attempt
    # sent twice finds this entry instead of crediting the provider again.
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["provider", "entry_type"])]

    def __str__(self):
        return f"{self.provider.name} - {self.entry_type} - {self.amount_currency} {self.currency}"

    def save(self, *args, **kwargs):
        if self._state.adding and self.idempotency_key is None:
            from apps.core.payments import take_payment_key
            self.idempotency_key = take_payment_key()
        super().save(*args, **kwargs)

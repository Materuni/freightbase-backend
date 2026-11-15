from decimal import Decimal

from django.db import models, transaction
from apps.core.models import StatusModel
from apps.core.payments import locked_payment, non_negative_charges


class FuelProvider(StatusModel):
    """A fuel supplier the tenant buys from -- cash + credit financial
    account, matching Thosmamis's live `FuelProvider`
    (`apps/fuel_management/models/provider.py`). Tire-barter fields
    (`cached_tire_*`, `settlement_medium`) deliberately not ported this
    phase -- see Module 6's rules.md, deferred until Module 13 (Inventory)
    exists."""

    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    name = models.CharField(max_length=150)
    contact_phone = models.CharField(max_length=20, blank=True)
    account_reference = models.CharField(max_length=100, blank=True)

    default_currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    cached_cash_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    cached_amount_owed = models.DecimalField(
        max_digits=14, decimal_places=2, default=Decimal("0.00"),
        help_text="Amount the tenant owes this provider (credit balance).",
    )
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    allows_credit = models.BooleanField(default=False, help_text="Whether this provider extends credit (fuel now, pay later).")

    def __str__(self):
        return self.name

    def payment_key_used(self, key):
        """Idempotency for deposits/repayments (apps.core.payments): the key
        lives on the ledger entry, which exists with or without a source branch."""
        from apps.fuel.models import SettlementLedgerEntry
        entry = SettlementLedgerEntry.all_objects.filter(idempotency_key=key).only("provider_id").first()
        if entry is None:
            return False
        if entry.provider_id != self.pk:
            raise ValueError("This payment key belongs to another provider.")
        return True

    @locked_payment
    def deposit_cash(self, *, amount, processed_by, currency=None, source_branch=None, reference_code="", notes=""):
        """Credit this provider's cash balance. If `source_branch` is
        given, debits it for real via the same `Branch.update_balance`/
        `BranchTransaction` pattern Modules 5/8 already use -- matches
        Thosmamis's `SettlementLedgerService.record_cash_deposit()`."""
        from django.contrib.contenttypes.models import ContentType

        from apps.branches.models import Branch, BranchTransaction
        from apps.fuel.models.settlement_ledger import SettlementLedgerEntry

        amount = Decimal(str(amount))
        if amount <= 0:
            raise ValueError("Deposit amount must be positive.")
        currency = currency or self.default_currency

        with transaction.atomic():
            if source_branch is not None:
                locked_branch = Branch.objects.select_for_update().get(pk=source_branch.pk)
                if not locked_branch.has_sufficient_balance(currency, amount):
                    available = locked_branch.get_balance_by_currency(currency)
                    raise ValueError(f"Insufficient branch balance. Required: {currency} {amount}, Available: {currency} {available}")
                branch_before = locked_branch.get_balance_by_currency(currency)
                locked_branch.update_balance(currency, amount, operation="subtract")
                branch_after = locked_branch.get_balance_by_currency(currency)

            provider = FuelProvider.objects.select_for_update().get(pk=self.pk)
            before = provider.cached_cash_balance
            provider.cached_cash_balance = before + amount
            provider.save(update_fields=["cached_cash_balance", "updated_at"])

            ledger_entry = SettlementLedgerEntry.objects.create(
                provider=provider, entry_type="deposit", medium="cash", amount_currency=amount, currency=currency,
                balance_before=before, balance_after=provider.cached_cash_balance,
                reference_code=reference_code, description=notes or f"Cash deposit: {amount} {currency}",
                created_by=processed_by,
            )

            if source_branch is not None:
                BranchTransaction.objects.create(
                    branch=locked_branch, transaction_type="expense", currency=currency, amount=amount,
                    balance_before=branch_before, balance_after=branch_after,
                    status="Active", current_status="Approved",
                    description=notes or f"Fuel provider deposit: {provider.name}",
                    source_content_type=ContentType.objects.get_for_model(ledger_entry), source_object_id=str(ledger_entry.id),
                    created_by=processed_by, decided_by=processed_by,
                )

        self.refresh_from_db()
        return ledger_entry

    @locked_payment
    def repay_credit(self, *, amount, processed_by, currency=None, source_branch=None, reference_code="", notes=""):
        """Reduce `cached_amount_owed`. Same optional branch-debit shape as
        `deposit_cash()` -- matches Thosmamis's
        `SettlementLedgerService.record_credit_repayment()`."""
        from django.contrib.contenttypes.models import ContentType

        from apps.branches.models import Branch, BranchTransaction
        from apps.fuel.models.settlement_ledger import SettlementLedgerEntry

        amount = Decimal(str(amount))
        if amount <= 0:
            raise ValueError("Repayment amount must be positive.")
        currency = currency or self.default_currency

        with transaction.atomic():
            provider = FuelProvider.objects.select_for_update().get(pk=self.pk)
            if provider.cached_amount_owed < amount:
                raise ValueError(f"Repayment exceeds amount owed. Owed: {provider.cached_amount_owed}, Requested: {amount}")

            if source_branch is not None:
                locked_branch = Branch.objects.select_for_update().get(pk=source_branch.pk)
                if not locked_branch.has_sufficient_balance(currency, amount):
                    available = locked_branch.get_balance_by_currency(currency)
                    raise ValueError(f"Insufficient branch balance. Required: {currency} {amount}, Available: {currency} {available}")
                branch_before = locked_branch.get_balance_by_currency(currency)
                locked_branch.update_balance(currency, amount, operation="subtract")
                branch_after = locked_branch.get_balance_by_currency(currency)

            before = provider.cached_amount_owed
            provider.cached_amount_owed = before - amount
            provider.save(update_fields=["cached_amount_owed", "updated_at"])

            ledger_entry = SettlementLedgerEntry.objects.create(
                provider=provider, entry_type="credit_repayment", medium="cash", amount_currency=amount, currency=currency,
                balance_before=before, balance_after=provider.cached_amount_owed,
                reference_code=reference_code, description=notes or f"Credit repayment: {amount} {currency}",
                created_by=processed_by,
            )

            if source_branch is not None:
                BranchTransaction.objects.create(
                    branch=locked_branch, transaction_type="expense", currency=currency, amount=amount,
                    balance_before=branch_before, balance_after=branch_after,
                    status="Active", current_status="Approved",
                    description=notes or f"Credit repayment: {provider.name}",
                    source_content_type=ContentType.objects.get_for_model(ledger_entry), source_object_id=str(ledger_entry.id),
                    created_by=processed_by, decided_by=processed_by,
                )

        self.refresh_from_db()
        return ledger_entry

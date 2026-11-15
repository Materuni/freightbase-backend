from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone

from apps.core.models import TimeStampedModel
from apps.core.payments import non_negative_charges


class SalaryBulkPaymentBatch(TimeStampedModel):
    """A group of approved salaries paid together (one bank transfer),
    with shared transaction charges. Mirrors
    apps.cash.models.bulk_payment.BulkPaymentBatch's shape and reasoning --
    including its fix for a real bug in Thosmamis's own bulk salary
    payment: Thosmamis marks every salary Paid without ever debiting the
    branch for any salary's principal, only the shared total_charges. See
    memory.md. pay()/cancel() reuse Salary.process_payment()/
    cancel_payment() so every salary in the batch gets a real debit."""

    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]

    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="salary_bulk_payment_batches")
    currency = models.CharField(max_length=3, choices=CURRENCY)
    total_charges = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHOD, default="bank")
    processed_by = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="salary_bulk_payments_processed")
    reference_number = models.CharField(max_length=100, blank=True)
    notes = models.TextField(blank=True)

    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancelled_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="salary_bulk_payments_cancelled",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Salary bulk payment {self.id} - {self.branch.branch_code}"

    @classmethod
    def pay(cls, *, salaries, branch, processed_by, payment_method="bank", total_charges=None,
            reference_number="", notes=""):
        """Pay every salary in `salaries` from `branch`. All-or-nothing --
        one outer atomic block wrapping N calls to the already-locked
        Salary.process_payment()."""
        from apps.branches.models import Branch, BranchTransaction

        if not salaries:
            raise ValueError("No salaries given to pay.")

        currency = salaries[0].currency
        for s in salaries:
            if s.currency != currency:
                raise ValueError("All salaries in a bulk payment must share the same currency.")
            if not s.is_approved():
                raise ValueError(f"Salary {s.id} is not approved for payment.")
            if s.payment_status == "paid":
                raise ValueError(f"Salary {s.id} has already been paid.")

        charges = non_negative_charges(total_charges, "Shared charges")

        with transaction.atomic():
            batch = cls.objects.create(
                branch=branch, currency=currency, total_charges=charges, payment_method=payment_method,
                processed_by=processed_by, reference_number=reference_number, notes=notes,
            )

            for s in salaries:
                s.process_payment(processed_by=processed_by, branch=branch, payment_method=payment_method)
                s.bulk_payment_batch = batch
                s.save(update_fields=["bulk_payment_batch", "updated_at"])

            if charges > 0:
                debits_branch_cash = payment_method in ("cash", "mobile")
                before = after = None
                if debits_branch_cash:
                    locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
                    before = locked_branch.get_balance_by_currency(currency)
                    locked_branch.update_balance(currency, charges, operation="subtract")
                    after = locked_branch.get_balance_by_currency(currency)
                    txn_type = "expense"
                else:
                    txn_type = "external_payment"

                BranchTransaction.objects.create(
                    branch=branch, transaction_type=txn_type, currency=currency, amount=charges,
                    balance_before=before, balance_after=after,
                    payment_method=payment_method,
                    status="Active", current_status="Approved",
                    description=f"Bulk salary payment charges for {len(salaries)} salaries" + (f" - {notes}" if notes else ""),
                    source_content_type=ContentType.objects.get_for_model(batch),
                    source_object_id=str(batch.id),
                    created_by=processed_by, decided_by=processed_by,
                )

        return batch

    def cancel(self, *, cancelled_by, reason=""):
        """Reverse every salary's payment in this batch, plus the shared
        charges -- atomically."""
        from apps.branches.models import Branch, BranchTransaction

        if self.cancelled_at is not None:
            raise ValueError("This batch has already been cancelled.")

        salaries = list(self.salaries.filter(payment_status="paid"))
        if not salaries:
            raise ValueError("No paid salaries found in this batch to reverse.")

        with transaction.atomic():
            for s in salaries:
                s.bulk_payment_batch = None
                s.cancel_payment(cancelled_by=cancelled_by, reason=reason or "Bulk payment cancelled")

            if self.total_charges > 0:
                content_type = ContentType.objects.get_for_model(self)
                original = BranchTransaction.objects.select_for_update().filter(
                    source_content_type=content_type, source_object_id=str(self.id),
                    is_reversal=False, reversed_by__isnull=True,
                ).first()
                if original:
                    # Only a cash/mobile payment came out of the branch balance, so
                    # only its reversal puts money back and gets a balance snapshot.
                    before = after = None
                    if original.transaction_type == "expense":
                        locked_branch = Branch.objects.select_for_update().get(pk=original.branch_id)
                        before = locked_branch.get_balance_by_currency(original.currency)
                        locked_branch.update_balance(original.currency, original.amount, operation="add")
                        after = locked_branch.get_balance_by_currency(original.currency)
                    reversal = BranchTransaction.objects.create(
                        branch_id=original.branch_id, transaction_type="reversal", currency=original.currency,
                        amount=original.amount, payment_method=original.payment_method, is_reversal=True, balance_before=before, balance_after=after, status="Active", current_status="Approved",
                        description=f"Reversed bulk salary payment charges: {reason or 'Bulk payment cancelled'}",
                        source_content_type=content_type, source_object_id=str(self.id),
                        created_by=cancelled_by, decided_by=cancelled_by,
                    )
                    original.reversed_by = reversal
                    original.save(update_fields=["reversed_by"])

            self.cancelled_at = timezone.now()
            self.cancelled_by = cancelled_by
            self.save(update_fields=["cancelled_at", "cancelled_by", "updated_at"])

        return salaries

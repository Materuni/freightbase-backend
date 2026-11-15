from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models

from apps.core.models import TimeStampedModel


class BranchTransaction(TimeStampedModel):
    """A branch deposit, inter-branch transfer, or external debit, pending
    Finance-HOD approval (deposit/transfer) or already final at creation
    (expense/external_payment — see below). Deliberately not a `StatusModel`
    — its `status` values (Pending/Active/Canceled) are this record's own
    approval lifecycle, not the generic draft/active/suspended/archived/
    deleted lifecycle `StatusModel` provides for CRUD-managed resources;
    reusing it here would make `.suspend()`/`.archive()` exist on a model
    where they mean nothing.

    `deposit`/`transfer_out` are created Pending and go through the approval
    flow in views/transaction.py. `transfer_in` is created by that same
    approval view as the paired record on the destination branch — never
    created standalone. `expense`/`external_payment` (added for Module 8's
    cash-request payments, and — per this module's design.md §6 — intended
    for Module 5's payroll/loan disbursements too) are created directly
    Active/Approved: the "approval" for a cash-request payment already
    happened via that module's own approval chain before payment is ever
    attempted, so there's no second Pending state to model here — the branch
    debit itself is the final, atomic act, not a request for one.

    `reversal` (added for Module 8 Phase B's payment cancellation) undoes an
    earlier `expense` row — also created Active/Approved, same reasoning.
    """

    TRANSACTION_TYPES = [
        ("deposit", "Deposit"),
        ("transfer_out", "Transfer Out"),
        ("transfer_in", "Transfer In"),
        ("expense", "Expense"),
        ("external_payment", "External Payment"),
        ("reversal", "Reversal"),
        # Corrections to a branch balance (Thosmamis BranchAdjustment): requested
        # with a reason, moved only on Finance-HOD approval, like a deposit.
        ("adjustment_in", "Adjustment Up"),
        ("adjustment_out", "Adjustment Down"),
    ]
    CURRENCY_CHOICES = [
        ("TZS", "Tanzanian Shilling"),
        ("USD", "US Dollar"),
        ("ZMW", "Zambian Kwacha"),
    ]
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Active", "Active"),
        ("Canceled", "Canceled"),
    ]
    PAYMENT_METHODS = [
        ("cash", "Cash"),
        ("bank", "Bank"),
        ("mobile", "Mobile"),
        ("cheque", "Cheque"),
    ]

    branch = models.ForeignKey("branches.Branch", on_delete=models.CASCADE, related_name="transactions")
    transaction_type = models.CharField(max_length=20, choices=TRANSACTION_TYPES)
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    amount = models.DecimalField(max_digits=15, decimal_places=2)

    # Only set for transaction_type='transfer_out' — the branch being
    # credited if/when this transfer is approved. Not part of the original
    # phases.md field list verbatim, but required to represent the state
    # machine design.md already describes ("Approve a transfer whose
    # destination branch is missing/inactive: rejected"); see memory.md.
    destination_branch = models.ForeignKey(
        "branches.Branch", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="incoming_transfer_requests",
    )

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Pending")
    current_status = models.CharField(max_length=50, blank=True)
    previous_status = models.CharField(max_length=50, blank=True)

    balance_before = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    balance_after = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)

    principal_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)
    fee_amount = models.DecimalField(max_digits=15, decimal_places=2, null=True, blank=True)

    description = models.TextField(blank=True)

    # How the money moved. Cash and mobile money go through the branch's own
    # balance (expense); bank and cheque settle outside it (external_payment).
    # Set by whoever creates the row from the payment it records; a reversal
    # carries its original's method; anything that does not say defaults by
    # type (see save()).
    payment_method = models.CharField(max_length=10, choices=PAYMENT_METHODS, blank=True, default="")

    # True for a 'reversal' row that undoes an earlier expense/external_payment
    # (Phase B, Module 8's cancel_payment()).
    is_reversal = models.BooleanField(default=False)
    # Set on the ORIGINAL row once it's been reversed, so a second cancel
    # attempt can be rejected outright instead of double-crediting the branch.
    reversed_by = models.OneToOneField(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="reverses",
    )

    # Generic link back to whatever initiated an expense/external_payment
    # (a CashRequest today; a salary/loan disbursement once Module 5 needs
    # this same shape — design.md §6). Deliberately generic rather than a
    # direct FK to apps.cash.CashRequest: Module 1 is the foundation every
    # other module depends on, and a direct FK here would flip that
    # dependency backwards (this app would have to import a later module's
    # model). Left null for deposit/transfer/transfer_in, which don't
    # originate from another module's record.
    source_content_type = models.ForeignKey(ContentType, on_delete=models.SET_NULL, null=True, blank=True)
    source_object_id = models.CharField(max_length=64, null=True, blank=True)
    source = GenericForeignKey("source_content_type", "source_object_id")

    # One per payment attempt (apps.core.payments.locked_payment): the same
    # attempt sent twice finds this row instead of paying again.
    idempotency_key = models.CharField(max_length=64, unique=True, null=True, blank=True, editable=False)

    created_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="branch_transactions_created",
    )
    decided_by = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="branch_transactions_decided",
    )

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["branch", "created_at"]),
            models.Index(fields=["source_content_type", "source_object_id"]),
        ]

    def __str__(self):
        return f"{self.branch_id} - {self.transaction_type} - {self.amount} {self.currency}"

    #: What each kind does to its branch's balance once approved. A reversal
    #: is decided by the payment it undoes (see `balance_effect`); a bank or
    #: cheque payment (`external_payment`) never touches it.
    MONEY_IN = ("deposit", "transfer_in", "adjustment_in")
    MONEY_OUT = ("expense", "transfer_out", "adjustment_out")
    ADJUSTMENT_TYPES = ("adjustment_in", "adjustment_out")
    #: Created Pending and decided by the Finance HOD.
    APPROVABLE_TYPES = ("deposit", "transfer_out", "adjustment_in", "adjustment_out")

    @property
    def balance_effect(self):
        """"in", "out" or "none": what this row did to the branch balance.

        The rule the money lines and the balance must agree on: balance =
        opening + every "in" − every "out". A row with a balance snapshot
        moved it, and the snapshot says which way. Without one (pending,
        rejected, or older rows written before every move kept a snapshot)
        the kind decides — and a reversal only put money back when the
        payment it undid was a cash/mobile `expense`; reversing a bank
        payment changes nothing, as the payment itself didn't.
        """
        if self.status != "Active":
            return "none"
        if self.balance_before is not None and self.balance_after is not None:
            if self.balance_after == self.balance_before:
                return "none"
            return "in" if self.balance_after > self.balance_before else "out"
        if self.transaction_type in self.MONEY_IN:
            return "in"
        if self.transaction_type in self.MONEY_OUT:
            return "out"
        if self.transaction_type == "reversal":
            try:
                undone = self.reverses
            except BranchTransaction.DoesNotExist:
                return "none"
            return "in" if undone.transaction_type == "expense" else "none"
        return "none"

    def save(self, *args, **kwargs):
        if (self._state.adding and not self.is_reversal and self.idempotency_key is None
                and self.transaction_type in ("expense", "external_payment")):
            from apps.core.payments import take_payment_key
            self.idempotency_key = take_payment_key()
        if self._state.adding and not self.payment_method:
            self.payment_method = "bank" if self.transaction_type == "external_payment" else "cash"
        super().save(*args, **kwargs)

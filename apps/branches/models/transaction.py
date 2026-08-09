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
    """

    TRANSACTION_TYPES = [
        ("deposit", "Deposit"),
        ("transfer_out", "Transfer Out"),
        ("transfer_in", "Transfer In"),
        ("expense", "Expense"),
        ("external_payment", "External Payment"),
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

    description = models.TextField(blank=True)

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

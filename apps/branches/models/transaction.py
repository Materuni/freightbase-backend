from django.db import models

from apps.core.models import TimeStampedModel


class BranchTransaction(TimeStampedModel):
    """A branch deposit or inter-branch transfer, pending Finance-HOD
    approval. Deliberately not a `StatusModel` — its `status` values
    (Pending/Active/Canceled) are this record's own approval lifecycle, not
    the generic draft/active/suspended/archived/deleted lifecycle
    `StatusModel` provides for CRUD-managed resources; reusing it here would
    make `.suspend()`/`.archive()` exist on a model where they mean nothing.

    Only `deposit` and `transfer_out` are ever created directly; `transfer_in`
    is created by the approval view as the paired record on the destination
    branch when a transfer_out is approved — never created standalone.
    """

    TRANSACTION_TYPES = [
        ("deposit", "Deposit"),
        ("transfer_out", "Transfer Out"),
        ("transfer_in", "Transfer In"),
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
        indexes = [models.Index(fields=["branch", "created_at"])]

    def __str__(self):
        return f"{self.branch_id} - {self.transaction_type} - {self.amount} {self.currency}"

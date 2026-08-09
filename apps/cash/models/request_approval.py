from django.db import models


class RequestApproval(models.Model):
    """One approval-level decision on a CashRequest. Created at the moment
    the decision is made (approve or reject) — unlike Thosmamis's version,
    there's no separate 'Pending' placeholder row created ahead of time and
    mutated later; the row's existence *is* the record of a completed
    action, which is simpler and matches how a single HTTP call naturally
    maps to one decision."""

    LEVEL_CHOICES = [(1, "First Level"), (2, "Second Level")]
    STATUS_CHOICES = [("approved", "Approved"), ("rejected", "Rejected")]

    cash_request = models.ForeignKey("cash.CashRequest", on_delete=models.CASCADE, related_name="approvals")
    level = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES)
    approver = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="cash_request_approvals")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    approved_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["level", "decided_at"]
        unique_together = ("cash_request", "level")

    def __str__(self):
        return f"{self.cash_request.request_number} — level {self.level} — {self.status}"

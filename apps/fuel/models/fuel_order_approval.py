from django.db import models


class FuelOrderApproval(models.Model):
    """One approval-level decision on a FuelOrder. Mirrors
    apps.cash.models.request_approval.RequestApproval field-for-field
    (liters instead of an amount) -- the row's existence is the record of
    a completed decision, no pre-created 'Pending' placeholder row the
    way Thosmamis's version works."""

    LEVEL_CHOICES = [(1, "First Level"), (2, "Second Level")]
    STATUS_CHOICES = [("approved", "Approved"), ("rejected", "Rejected")]

    fuel_order = models.ForeignKey("fuel.FuelOrder", on_delete=models.CASCADE, related_name="approvals")
    level = models.PositiveSmallIntegerField(choices=LEVEL_CHOICES)
    approver = models.ForeignKey("accounts.User", on_delete=models.PROTECT, related_name="fuel_order_approvals")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    approved_liters = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    decided_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["level", "decided_at"]
        unique_together = ("fuel_order", "level")

    def __str__(self):
        return f"{self.fuel_order.order_number} — level {self.level} — {self.status}"

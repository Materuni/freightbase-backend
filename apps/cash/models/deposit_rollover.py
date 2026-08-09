from django.db import models

from apps.core.models import TimeStampedModel


class DepositRollOver(TimeStampedModel):
    """Links a container deposit to the clearance file it was rolled
    forward to apply toward — created when a deposit's status is updated to
    'rolled_over'. Matches Thosmamis's actual, working DepositRollOver model
    (deposit -> clearance_file); this module's architecture.md originally
    described it more loosely as "new deposit or period," which doesn't
    match the real, working reference implementation — corrected."""

    container_deposit = models.ForeignKey(
        "cash.ContainerDeposit", on_delete=models.CASCADE, related_name="rollovers",
    )
    clearance_file = models.ForeignKey(
        "operations.ClearanceFile", on_delete=models.CASCADE, related_name="deposit_rollovers",
    )
    reason = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.container_deposit_id} -> {self.clearance_file_id}"

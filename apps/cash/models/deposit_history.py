from django.db import models

from apps.core.models import TimeStampedModel


class ContainerDepositStatusHistory(TimeStampedModel):
    """Audit trail of ContainerDeposit.deposit_status changes. Written only
    by ContainerDeposit.set_status()/mark_refunded()/roll_over() — never
    created directly, so it can only ever reflect changes that actually
    went through one of those methods."""

    container_deposit = models.ForeignKey(
        "cash.ContainerDeposit", on_delete=models.CASCADE, related_name="status_history",
    )
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20)
    changed_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.container_deposit_id}: {self.from_status or '—'} -> {self.to_status}"

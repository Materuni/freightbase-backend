from django.db import models
from django.utils import timezone
from apps.core.models import StatusModel


class ContainerDeposit(StatusModel):
    """A refundable deposit paid to a shipping line for container use — a
    distinct cash flow from a plain expense request: it's expected back,
    either as a refund or rolled into the next shipment."""

    DEPOSIT_STATUS = [
        ("pending", "Pending"), ("paid", "Paid"), ("cleared", "Cleared"),
        ("rolled_over", "Rolled Over"), ("refunded", "Refunded"),
    ]

    cash_request = models.OneToOneField("cash.CashRequest", null=True, blank=True, on_delete=models.SET_NULL, related_name="container_deposit")
    shipping_line = models.ForeignKey("cash.ShippingLine", on_delete=models.PROTECT, related_name="container_deposits")
    container_size = models.PositiveIntegerField(null=True, blank=True, help_text="Container size in feet, e.g. 20 or 40")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    deposit_status = models.CharField(max_length=20, choices=DEPOSIT_STATUS, default="pending")
    refunded_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.shipping_line} deposit ({self.amount})"

    def set_status(self, new_status, *, changed_by=None, notes=""):
        """The only path that changes deposit_status — logs a
        ContainerDepositStatusHistory row every time, which is what makes
        the audit trail actually trustworthy rather than a second,
        silently-bypassable way to reach the same states (deposit_status is
        read-only on the serializer for exactly this reason)."""
        if new_status not in dict(self.DEPOSIT_STATUS):
            raise ValueError(f"Invalid deposit status: {new_status}")

        from .deposit_history import ContainerDepositStatusHistory
        ContainerDepositStatusHistory.objects.create(
            container_deposit=self, from_status=self.deposit_status, to_status=new_status,
            changed_by=changed_by, notes=notes,
        )
        self.deposit_status = new_status
        self.save(update_fields=["deposit_status", "updated_at"])

    def mark_refunded(self, *, changed_by=None, notes=""):
        self.set_status("refunded", changed_by=changed_by, notes=notes)
        self.refunded_at = timezone.now()
        self.save(update_fields=["refunded_at", "updated_at"])

    def roll_over(self, *, clearance_file, changed_by=None, reason=""):
        from .deposit_rollover import DepositRollOver
        self.set_status("rolled_over", changed_by=changed_by, notes=reason)
        return DepositRollOver.objects.create(
            container_deposit=self, clearance_file=clearance_file, reason=reason, created_by=changed_by,
        )

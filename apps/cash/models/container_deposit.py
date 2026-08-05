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

    def mark_refunded(self):
        self.deposit_status = "refunded"
        self.refunded_at = timezone.now()
        self.save(update_fields=["deposit_status", "refunded_at", "updated_at"])

    def roll_over(self):
        self.deposit_status = "rolled_over"
        self.save(update_fields=["deposit_status", "updated_at"])

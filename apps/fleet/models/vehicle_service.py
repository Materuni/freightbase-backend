from datetime import date, timedelta
from decimal import Decimal

from django.contrib.contenttypes.models import ContentType
from django.db import models, transaction
from django.utils import timezone
from apps.core.models import StatusModel
from apps.core.payments import locked_payment, non_negative_charges, reverse_branch_payments


class VehicleService(StatusModel):
    """Vehicle service/maintenance record with a create→verify→approve→pay
    workflow. Matches Thosmamis's live `VehicleService`
    (`apps/transportation/models/service.py`) — confirmed real, including
    the verify step an earlier, wrong-repo pass at this phase assumed
    didn't exist (it claimed the pipeline was only two steps). Multi-vehicle
    linking (`VehicleServiceItem`) not ported — a secondary convenience
    beyond this phase's scope, same reasoning as `VehicleInsurance`."""

    SERVICE_VALIDITY_DAYS = 30

    SERVICE_CATEGORY = [("general", "General Service"), ("transportation", "Transportation Service")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]
    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("partially_paid", "Partially Paid"), ("paid", "Paid")]

    vehicle = models.ForeignKey("fleet.Vehicle", on_delete=models.CASCADE, related_name="services")
    service_date = models.DateField()
    service_category = models.CharField(max_length=20, choices=SERVICE_CATEGORY, default="general")
    service_types = models.ManyToManyField("fleet.ServiceType", related_name="vehicle_services")
    service_description = models.TextField()
    service_provider = models.CharField(max_length=200, blank=True)
    service_cost = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")

    approval_status = models.CharField(max_length=10, choices=APPROVAL_STATUS, default="pending")
    feedback_description = models.TextField(blank=True)
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="vehicle_services_approved")

    payment_status = models.CharField(max_length=15, choices=PAYMENT_STATUS, default="not_paid")
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.PROTECT, related_name="vehicle_services")

    invoice_number = models.CharField(max_length=100, blank=True)

    linked_trip = models.ForeignKey("transportation.Trip", null=True, blank=True, on_delete=models.SET_NULL, related_name="linked_services")

    is_verified = models.BooleanField(default=False)
    verified_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="vehicle_services_verified")
    verification_date = models.DateTimeField(null=True, blank=True)
    verification_notes = models.TextField(blank=True)

    next_service_due_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)

    created_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="vehicle_services_created")

    class Meta:
        ordering = ["-service_date", "-created_at"]
        indexes = [
            models.Index(fields=["vehicle", "service_date"]),
            models.Index(fields=["is_verified"]),
            models.Index(fields=["approval_status"]),
        ]

    def __str__(self):
        return f"{self.vehicle.name} - Service on {self.service_date}"

    def save(self, *args, **kwargs):
        if self.service_date:
            self.next_service_due_date = self.service_date + timedelta(days=self.SERVICE_VALIDITY_DAYS)
        super().save(*args, **kwargs)

    def verify(self, user, notes=""):
        if self.is_verified:
            raise ValueError("This service has already been verified.")
        self.is_verified = True
        self.verified_by = user
        self.verification_date = timezone.now()
        if notes:
            self.verification_notes = notes
        self.save(update_fields=["is_verified", "verified_by", "verification_date", "verification_notes", "updated_at"])

    def approve(self, user, notes=""):
        if self.approval_status != "pending":
            raise ValueError("This service has already been processed.")
        self.approval_status = "approved"
        if notes:
            self.feedback_description = notes
        self.save(update_fields=["approval_status", "feedback_description", "updated_at"])

    def reject(self, user, notes):
        if self.approval_status != "pending":
            raise ValueError("This service has already been processed.")
        if not notes:
            raise ValueError("A rejection reason is required.")
        self.approval_status = "rejected"
        self.feedback_description = notes
        self.save(update_fields=["approval_status", "feedback_description", "updated_at"])

    @locked_payment
    def process_payment(self, *, processed_by, branch, amount=None, notes=""):
        """Full or partial payment for an approved service — real branch
        debit via select_for_update, matching CashRequest.process_payment()
        (Module 8), not Thosmamis's actual TranchePaymentMixin/signal
        mechanism. Supports partial payment same as Thosmamis's own model."""
        from apps.branches.models import Branch, BranchTransaction

        if self.approval_status != "approved":
            raise ValueError("Service must be approved before payment.")
        if self.payment_status == "paid":
            raise ValueError("This service has already been fully paid.")

        remaining = Decimal(str(self.service_cost)) - Decimal(str(self.amount_paid))
        if remaining <= 0:
            raise ValueError("No remaining amount to pay on this service.")
        pay_amount = Decimal(str(amount)) if amount is not None else remaining
        if pay_amount <= 0:
            raise ValueError("Payment amount must be greater than zero.")
        if pay_amount > remaining:
            raise ValueError(f"Payment amount exceeds remaining balance ({remaining}).")

        with transaction.atomic():
            locked_branch = Branch.objects.select_for_update().get(pk=branch.pk)
            before = locked_branch.get_balance_by_currency(self.currency)
            locked_branch.update_balance(self.currency, pay_amount, operation="subtract")
            after = locked_branch.get_balance_by_currency(self.currency)

            BranchTransaction.objects.create(
                branch=locked_branch,
                transaction_type="expense",
                currency=self.currency,
                amount=pay_amount,
                balance_before=before,
                balance_after=after,
                status="Active",
                current_status="Approved",
                description=f"Vehicle service payment: {self.vehicle.plate_number}" + (f" — {notes}" if notes else ""),
                source_content_type=ContentType.objects.get_for_model(self),
                source_object_id=str(self.id),
                created_by=processed_by,
                decided_by=processed_by,
            )

            self.amount_paid = Decimal(str(self.amount_paid)) + pay_amount
            self.payment_status = "paid" if self.amount_paid >= Decimal(str(self.service_cost)) else "partially_paid"
            self.branch = locked_branch
            self.save(update_fields=["amount_paid", "payment_status", "branch", "updated_at"])

        return self

    @locked_payment
    def cancel_payment(self, *, cancelled_by, reason=""):
        """Undo every payment on this service (partial ones included): the
        branch gets the money back and the service is unpaid again."""
        if self.payment_status == "not_paid" or Decimal(str(self.amount_paid)) <= 0:
            raise ValueError("This service has not been paid.")
        with transaction.atomic():
            reverse_branch_payments(self, cancelled_by=cancelled_by, reason=reason, label="vehicle service payment")
            self.amount_paid = Decimal("0.00")
            self.payment_status = "not_paid"
            self.save(update_fields=["amount_paid", "payment_status", "updated_at"])
        return self

from django.db import models
from django.utils import timezone

from apps.core.models import StatusModel


class AdvanceSalaryRequest(StatusModel):
    """An employee's request for an advance against their salary, deducted
    in the month it's issued. Matches Thosmamis's live
    `AdvanceSalaryRequest` (`apps/finance/models/advance_salary.py`).
    Approval is Management-only (Freightbase's Owner/Admin, the closest
    analogue to Thosmamis's MD). Unlike Thosmamis, which checks
    `approved_by_user.is_md()` inside the model itself, `approve()`/
    `reject()` here only enforce workflow state (already-decided guards) --
    the role check is the view's job via `apps.finance.permissions.
    is_management`, matching Salary.approve()/VehicleFine.process_payment()'s
    established split in this codebase rather than Thosmamis's own layering."""

    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected")]
    PAYMENT_STATUS = [("not_paid", "Not Paid"), ("paid", "Paid")]
    PAYMENT_METHOD = [("cash", "Cash"), ("bank", "Bank Transfer"), ("cheque", "Cheque"), ("mobile", "Mobile Money")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    employee = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="advance_requests")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    request_date = models.DateField()
    description = models.TextField()

    approval_status = models.CharField(max_length=20, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="advances_approved")
    approval_comment = models.TextField(blank=True)
    approval_timestamp = models.DateTimeField(null=True, blank=True)

    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS, default="not_paid")
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="bank")
    is_deducted = models.BooleanField(default=False, help_text="Whether this advance has been deducted from a salary run.")
    paid_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="advances_processed")
    paid_at = models.DateTimeField(null=True, blank=True)
    branch = models.ForeignKey("branches.Branch", null=True, blank=True, on_delete=models.SET_NULL, related_name="advance_requests")

    class Meta:
        ordering = ["-request_date", "-created_at"]
        indexes = [models.Index(fields=["employee", "status"])]

    def __str__(self):
        return f"{self.employee_id} - Advance {self.amount} {self.currency} - {self.request_date}"

    def is_approved(self):
        return self.approval_status == "approved"

    def approve(self, approved_by, comment=""):
        if self.approval_status != "pending":
            raise ValueError(f"Advance request is already {self.approval_status}.")
        self.approval_status = "approved"
        self.approved_by = approved_by
        self.approval_comment = comment
        self.approval_timestamp = timezone.now()
        self.save()

    def reject(self, rejected_by, reason):
        if self.approval_status != "pending":
            raise ValueError(f"Advance request is already {self.approval_status}.")
        self.approval_status = "rejected"
        self.approved_by = rejected_by
        self.approval_comment = reason
        self.approval_timestamp = timezone.now()
        self.save()

    def mark_as_paid(self, paid_by, branch=None):
        if self.approval_status != "approved":
            raise ValueError("Advance must be approved before payment.")
        if self.payment_status == "paid":
            raise ValueError("Advance has already been marked as paid.")
        self.payment_status = "paid"
        self.paid_by = paid_by
        self.paid_at = timezone.now()
        if branch is not None:
            self.branch = branch
        self.save()
        return self

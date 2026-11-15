from datetime import date

from django.db import models
from django.utils import timezone
from apps.core.models import StatusModel
from apps.sequences.prefixed import register_prefixed, save_with_number


class Letter(StatusModel):
    """Official outgoing correspondence — the record of what was sent, to
    whom, and its approve/sign/send trail."""

    LANGUAGE_CHOICES = [("english", "English"), ("swahili", "Swahili")]
    APPROVAL_STATUS = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("sent", "Sent")]

    reference_number = models.CharField(max_length=50, unique=True, editable=False)
    subject = models.CharField(max_length=300, blank=True)
    content = models.TextField()

    sent_to = models.ForeignKey("letters.Organization", on_delete=models.PROTECT, related_name="letters")
    department_address = models.ForeignKey("letters.Address", null=True, blank=True, on_delete=models.SET_NULL, related_name="letters")
    category = models.ForeignKey("letters.LetterCategory", on_delete=models.PROTECT, related_name="letters")
    language = models.CharField(max_length=10, choices=LANGUAGE_CHOICES, default="english")

    approval_status = models.CharField(max_length=10, choices=APPROVAL_STATUS, default="pending")
    approved_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="letters_approved")
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.TextField(blank=True)
    signed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="letters_signed")
    signed_at = models.DateTimeField(null=True, blank=True)

    letter_date = models.DateField(default=date.today)
    sent_date = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="letters_created")

    class Meta:
        ordering = ["-letter_date", "-created_at"]

    def __str__(self):
        return self.reference_number

    def approve(self, user):
        if self.approval_status != "pending":
            raise ValueError("Letter must be pending to be approved.")
        self.approval_status = "approved"
        self.approved_by = user
        self.approved_at = timezone.now()
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "updated_at"])

    def reject(self, user, reason=""):
        if self.approval_status != "pending":
            raise ValueError("Letter must be pending to be rejected.")
        self.approval_status = "rejected"
        self.approved_by = user
        self.approved_at = timezone.now()
        self.rejection_reason = reason
        self.save(update_fields=["approval_status", "approved_by", "approved_at", "rejection_reason", "updated_at"])

    def sign(self, user):
        if self.approval_status != "approved":
            raise ValueError("Letter must be approved before signing.")
        self.signed_by = user
        self.signed_at = timezone.now()
        self.save(update_fields=["signed_by", "signed_at", "updated_at"])

    def mark_sent(self):
        if self.approval_status != "approved":
            raise ValueError("Letter must be approved before it can be sent.")
        self.approval_status = "sent"
        self.sent_date = timezone.now()
        self.save(update_fields=["approval_status", "sent_date", "updated_at"])

    def save(self, *args, **kwargs):
        if not self.reference_number:
            return save_with_number(
                self, "reference_number", key="letter", code="LTR",
                save=lambda: super(Letter, self).save(*args, **kwargs),
            )
        return super().save(*args, **kwargs)


register_prefixed(Letter, "reference_number", key="letter", code="LTR", label="Letters")

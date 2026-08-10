from django.db import models
from apps.core.models import TimeStampedModel


class ClearanceFileCreationDocument(TimeStampedModel):
    """Documents captured at clearance file creation time. Kept separate
    from the generic `apps.documents.Document` model (used for later,
    ad-hoc attachments) so the initial intake packet can be tracked
    independently — matches Thosmamis's live model exactly (confirmed in
    `thosmamis_backend`'s `apps/clearance/models/clearance_file.py`, not a
    Freightbase invention)."""

    clearance_file = models.ForeignKey(
        "clearance.ClearanceFile", on_delete=models.CASCADE, related_name="creation_documents",
    )
    file = models.FileField(upload_to="clearance_files/creation_documents/")
    original_filename = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(
        "accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="uploaded_clearance_creation_documents",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.clearance_file_id} - {self.original_filename}"

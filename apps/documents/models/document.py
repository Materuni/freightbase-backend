import os

from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models
from apps.core.models import StatusModel
from .utils import document_upload_path


class Document(StatusModel):
    """A file attached to any other tenant-scoped record (a clearance file,
    a bond file, a cash request, ...) via Django's generic-relation
    framework — one upload/download surface instead of a bespoke file field
    on every model that might need attachments."""

    DOCUMENT_TYPES = [
        ("invoice", "Invoice"), ("receipt", "Receipt"),
        ("clearance_document", "Clearance Document"), ("bond_document", "Bond Document"),
        ("trip_document", "Trip Document"), ("fuel_receipt", "Fuel Receipt"),
        ("cash_receipt", "Cash Receipt"), ("letter", "Letter"), ("other", "Other"),
    ]

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.CharField(max_length=64)
    related_object = GenericForeignKey("content_type", "object_id")

    file = models.FileField(upload_to=document_upload_path, max_length=500)
    original_filename = models.CharField(max_length=255)
    file_size = models.PositiveIntegerField(default=0)
    mime_type = models.CharField(max_length=100, blank=True)
    document_type = models.CharField(max_length=30, choices=DOCUMENT_TYPES, default="other")
    description = models.TextField(blank=True)
    uploaded_by = models.ForeignKey("accounts.User", on_delete=models.SET_NULL, null=True, blank=True, related_name="documents_uploaded")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return self.original_filename

    def file_size_display(self) -> str:
        size = float(self.file_size)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    def file_extension(self) -> str:
        return os.path.splitext(self.original_filename)[1].lower().lstrip(".")

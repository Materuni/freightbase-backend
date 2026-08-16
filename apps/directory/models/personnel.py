from django.db import models
from apps.core.models import StatusModel


class ClientPersonnel(StatusModel):
    """A named contact person for a client. A client can have multiple
    contacts with different service-specific roles (clearance, transportation,
    payment) and one designated primary contact."""

    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="personnel")
    name = models.CharField(max_length=255)
    title = models.CharField(max_length=100, blank=True, help_text="e.g. 'Logistics Manager'")
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True)
    department = models.CharField(max_length=100, blank=True)

    contact_for_clearance = models.BooleanField(default=False)
    contact_for_transportation = models.BooleanField(default=False)
    contact_for_payment = models.BooleanField(default=False)
    is_primary_contact = models.BooleanField(default=False)

    notes = models.TextField(blank=True)

    class Meta:
        unique_together = ("client", "phone")
        indexes = [
            models.Index(fields=["client", "status"]),
            models.Index(fields=["contact_for_clearance"]),
            models.Index(fields=["contact_for_transportation"]),
            models.Index(fields=["is_primary_contact"]),
        ]

    def __str__(self):
        return f"{self.name} - {self.client.name}"

    def get_contact_roles(self):
        roles = []
        if self.contact_for_clearance:
            roles.append("clearance")
        if self.contact_for_transportation:
            roles.append("transportation")
        if self.contact_for_payment:
            roles.append("payment")
        return roles

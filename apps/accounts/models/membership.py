from django.db import models
from apps.core.models import StatusModel
from .user import User


class Membership(StatusModel):
    """Links a User to a Tenant with a role. Lives in the public schema so login
    can resolve which tenant a user belongs to before the schema is set."""

    ROLE_CHOICES = [
        ("owner", "Owner"),
        ("admin", "Administrator"),
        ("staff", "Staff"),
        ("viewer", "Viewer"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="staff")

    class Meta:
        unique_together = ("user", "tenant")

    def __str__(self):
        return f"{self.user} @ {self.tenant} ({self.role})"

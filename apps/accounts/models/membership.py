from django.db import models
from apps.core.models import StatusModel
from .user import User


class Membership(StatusModel):
    """Links a User to a Tenant with a role. Lives in the public schema so login
    can resolve which tenant a user belongs to before the schema is set."""

    ROLE_CHOICES = [
        ("owner", "Owner"),
        ("admin", "Administrator"),
        ("staff", "Member"),
        ("viewer", "Viewer"),
    ]

    # Operational archetype, independent of the workspace-admin `role` above.
    # `role` governs team/billing/workspace management; `archetype` governs
    # approval authority in business processes (branch transactions, cash
    # requests, fuel orders, ...) — the equivalent of Thosmamis's job_title
    # dimension. Kept as a separate field (not folded into ROLE_CHOICES) so a
    # user can be e.g. role="owner" and archetype="finance" at once, matching
    # the "unless also Head of Finance" language in Module 1's design.md
    # permission matrix. Fixed set for launch, not tenant-configurable — see
    # docs/gap-closure/modules/01-accounts-branches/rules.md.
    ARCHETYPE_CHOICES = [
        ("none", "None"),
        ("hod", "Head of Department"),
        ("finance", "Head of Finance"),
        ("cashier", "Cashier"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="memberships")
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.CASCADE, related_name="memberships")
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default="staff")
    archetype = models.CharField(max_length=20, choices=ARCHETYPE_CHOICES, default="none")

    class Meta:
        unique_together = ("user", "tenant")

    def __str__(self):
        return f"{self.user} @ {self.tenant} ({self.role})"

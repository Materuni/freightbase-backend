from django.db import models

from apps.core.models import StatusModel


class Department(StatusModel):
    """A tenant's organizational department (Operations, Finance, ...).
    Tenant-scoped (own `apps.departments` app, a `TENANT_APPS` entry) — same
    placement reasoning as Module 1's `Branch`: `accounts` is shared-schema,
    but a department is each tenant's own org structure."""

    CATEGORY_CHOICES = [
        ("operations", "Operations"),
        ("finance", "Finance"),
        ("declaration", "Declaration"),
        ("transport", "Transport"),
        ("administration", "Administration"),
        ("human_resources", "Human Resources"),
        ("bonding", "Bonding"),
        ("other", "Other"),
    ]

    name = models.CharField(max_length=100, unique=True)
    code = models.CharField(max_length=20, unique=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default="other")
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def get_employee_count(self, tenant):
        """Active members assigned to this department, *in `tenant`
        specifically* — `Membership` is shared-schema, so a user's
        membership status has to be checked against the right tenant
        explicitly rather than "any active membership anywhere"; a user
        active in a different tenant but suspended in this one must not
        count here."""
        from apps.accounts.models import Membership
        user_ids = self.assignments.values_list("user_id", flat=True)
        return Membership.objects.filter(user_id__in=user_ids, tenant=tenant, status="active").count()


class JobCategory(StatusModel):
    """A job title under a department (Cashier, Accountant, Secretary, …).

    Seat (Member vs Head) stays on the assignment. Approval authority stays
    on Membership archetypes. This flag is who may disburse cash — not who
    approves.
    """

    name = models.CharField(max_length=100)
    department = models.ForeignKey("departments.Department", on_delete=models.CASCADE, related_name="job_categories")
    description = models.TextField(blank=True)
    can_process_payments = models.BooleanField(default=False)

    class Meta:
        ordering = ["department", "name"]
        unique_together = ("name", "department")

    def __str__(self):
        return f"{self.name} — {self.department.name}"

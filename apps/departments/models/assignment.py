from django.db import models


class DepartmentAssignment(models.Model):
    """Which department (and, optionally, job category) a user belongs to
    in this tenant.

    Tenant-scoped (`apps.departments`), not a FK on `Membership` — same
    reasoning as Module 1's `BranchAuthorization`: `Membership` is
    shared-schema (needed for login-before-schema-switch), while
    `Department` is each tenant's own org structure. A FK from the shared
    `Membership` to a tenant-scoped `Department` would have exactly
    `BranchAuthorization`'s problem: the through-table would live in the
    public schema but reference rows that only mean something in whichever
    tenant schema happened to be active when the row was written. A
    `OneToOneField` on `user` (not `Membership`) keeps this simple: at most
    one department per user *within this tenant's own schema* — a user
    who's also a member of another tenant gets that tenant's own,
    independent `DepartmentAssignment` row in that tenant's own schema.
    """

    user = models.OneToOneField("accounts.User", on_delete=models.CASCADE, related_name="department_assignment")
    department = models.ForeignKey("departments.Department", on_delete=models.PROTECT, related_name="assignments")
    job_category = models.ForeignKey(
        "departments.JobCategory", null=True, blank=True, on_delete=models.SET_NULL, related_name="assignments",
    )

    def __str__(self):
        return f"{self.user} — {self.department}"

from django.db import models


class BranchAuthorization(models.Model):
    """Which users may operate in which branch (payments, approvals, ...).

    Thosmamis represents this as a plain ManyToManyField on User
    (`authorized_branches`). That doesn't port directly here: User lives in
    `apps.accounts` (SHARED_APPS, public schema — visible from every
    tenant), while Branch is tenant-scoped (private schema, one set of rows
    per tenant). A M2M field on User would need its through table in the
    public schema, but that table would hold Branch UUIDs that only mean
    something inside whichever tenant schema happened to be active when the
    row was written — there's no schema-scoped enforcement stopping it from
    ending up storing (or being queried against) another tenant's branch
    IDs entirely. Putting the through model here instead, in the tenant
    schema, means each tenant's authorizations physically live only in that
    tenant's own schema, so cross-tenant leakage isn't just filtered against,
    it's structurally impossible. See
    docs/gap-closure/modules/01-accounts-branches/memory.md (Phase B entry)
    for the fuller reasoning.
    """

    branch = models.ForeignKey("branches.Branch", on_delete=models.CASCADE, related_name="authorized_users")
    user = models.ForeignKey("accounts.User", on_delete=models.CASCADE, related_name="branch_authorizations")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("branch", "user")

    def __str__(self):
        return f"{self.user} @ {self.branch}"

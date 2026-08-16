from django.contrib.auth.models import AbstractUser
from django.db import models
from apps.core.models import UUIDModel


class User(AbstractUser, UUIDModel):
    """Platform user. Keeps Django's own is_active (auth backend needs it).
    Tenant membership lives on Membership, not here."""
    phone = models.CharField(max_length=20, blank=True)
    is_platform_admin = models.BooleanField(default=False)

    def __str__(self):
        return self.get_username()

    @property
    def display_name(self) -> str:
        """First + last name for UI; falls back to email when unset."""
        name = f"{self.first_name} {self.last_name}".strip()
        return name or self.email

    def _membership_for(self, tenant):
        """Active Membership row for this user on `tenant`, or None.

        Role-archetype checks below all take an explicit `tenant` rather than
        reading request-local state: this is a shared-schema model, and a
        stateless "is this user an HOD anywhere" check would leak a role held
        at one tenant into an unrelated tenant's authorization decision (see
        docs/gap-closure/modules/01-accounts-branches/architecture.md §3).
        """
        if tenant is None:
            return None
        from apps.accounts.models import Membership
        return Membership.objects.filter(user=self, tenant=tenant, status="active").first()

    def is_md(self, tenant):
        """Managing-Director-equivalent for `tenant`. Owner is the closest
        Freightbase analogue to Thosmamis's MD job title — the workspace's
        top authority."""
        m = self._membership_for(tenant)
        return bool(m and m.role == "owner")

    def is_hod(self, tenant):
        """Head-of-Department-equivalent for `tenant`."""
        m = self._membership_for(tenant)
        return bool(m and m.archetype == "hod")

    def is_finance(self, tenant):
        """Finance-equivalent for `tenant` (Thosmamis's ACCOUNTS/CASHIER job titles)."""
        m = self._membership_for(tenant)
        return bool(m and m.archetype == "finance")

    def can_operate_in_branch(self, branch):
        """Whether this user may operate in `branch` (payments, approvals).
        No `tenant` argument here, unlike the role-archetype methods above:
        `branch` is a `branches.Branch` instance, which — being tenant-scoped
        — can only ever be an instance from whichever tenant schema is
        currently active on this DB connection, so there's no cross-tenant
        ambiguity to resolve."""
        if self.is_platform_admin:
            return True
        if branch.manager_id == self.id:
            return True
        return branch.authorized_users.filter(user=self).exists()

    def get_accessible_branches(self):
        """Branches (in the current tenant schema) this user can operate
        in: those they manage, plus those they're explicitly authorized on."""
        from apps.branches.models import Branch

        if self.is_platform_admin:
            return Branch.objects.all()
        managed = Branch.objects.filter(manager=self)
        authorized = Branch.objects.filter(authorized_users__user=self)
        return (managed | authorized).distinct()

    def is_head_of_finance(self, tenant):
        """Final approver for branch transactions (and, later, cash/fuel
        requests) at `tenant`. Thosmamis derives this from HOD-of-the-Finance-
        department (job_title='HOD' AND department.code in ('FIN','FINANCE'));
        Freightbase's launch scope collapses that two-dimensional check into
        the single 'finance' archetype (see rules.md's fixed-archetype
        decision) — holding the archetype directly grants this authority, no
        separate department model required. Single fixed rule, not weakened
        by role: Owner/Admin do NOT get this for free (see design.md §4)."""
        m = self._membership_for(tenant)
        return bool(m and m.archetype == "finance")

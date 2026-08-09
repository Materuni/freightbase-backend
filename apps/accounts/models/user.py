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

from django.db import models


def default_payment_processor_roles():
    """Kept for cash.0004 historical migration default. Prefer JobCategory.can_process_payments."""
    return ["finance", "cashier"]


class CashSystemConfiguration(models.Model):
    """A tenant's cash-request approval and payment policy. Genuine per-tenant
    singleton — one row per tenant schema, since `apps.cash` is tenant-scoped.

    Unlike Thosmamis's equivalent (`SystemConfiguration`), the per-level
    approver role here is actually enforced by the approval flow, not just
    stored — see docs/gap-closure/modules/08-cash-management/memory.md's
    2026-08-09 finding: Thosmamis's `first_level_approver_role`/
    `second_level_approver_role` fields are serialized and displayed but
    never consulted by the real eligibility check, which hardcodes
    "level 1 = any HOD, level 2 = Head of Finance" regardless of what those
    fields say. `rules.md` already called this config "the clearest case of
    port this as configurable, don't hardcode it" — this is that, actually
    done.

    Clients pick a shape, not a hardcoded Thosmamis clone, e.g.:
    - one level, Head of Finance only
    - one level, any HOD
    - two levels, any HOD then Head of Finance (Thosmamis)
    - two levels, any HOD at both steps

    Who may pay: Head of Finance (this flag) plus any job title with
    `JobCategory.can_process_payments`. Owner may still record bank payments.
    """

    APPROVER_ROLE_CHOICES = [
        ("owner", "Owner"),
        ("hod", "Any Head of Department"),
        ("finance", "Head of Finance"),
    ]

    approval_levels = models.PositiveSmallIntegerField(choices=[(1, "Single Level"), (2, "Two Level")], default=1)

    first_level_approver_role = models.CharField(max_length=20, choices=APPROVER_ROLE_CHOICES, default="hod")
    first_level_max_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    second_level_approver_role = models.CharField(max_length=20, choices=APPROVER_ROLE_CHOICES, default="finance")
    second_level_max_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)

    head_of_finance_can_pay = models.BooleanField(default=True)

    default_currency = models.CharField(max_length=3, default="TZS")

    def __str__(self):
        return f"Cash config ({self.get_approval_levels_display()})"

    def required_levels_for(self, amount):
        """How many approval levels `amount` needs, given this config.
        Level 1 is always required; level 2 only kicks in for a two-level
        config once `amount` exceeds first_level_max_amount (unlimited if
        that's unset)."""
        if self.approval_levels != 2:
            return 1
        if self.first_level_max_amount is not None and amount <= self.first_level_max_amount:
            return 1
        return 2

    def role_for_level(self, level):
        if level == 1:
            return self.first_level_approver_role
        if level == 2:
            return self.second_level_approver_role
        raise ValueError(f"Invalid approval level: {level}")

    @classmethod
    def get_or_create_default(cls):
        """Fetch this tenant schema's singleton config, creating the
        Thosmamis-equivalent defaults (single-level, HOD) if none exists
        yet — mirrors Thosmamis's own `get_active_config()` fallback so a
        tenant that hasn't touched this setting still gets sane behavior."""
        config = cls.objects.first()
        return config or cls.objects.create()

from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models

from apps.core.models import StatusModel
from apps.branches.exceptions import InsufficientBalance


class Branch(StatusModel):
    """A tenant's office/branch location with multi-currency balances.

    Tenant-scoped (lives in `apps.branches`, a TENANT_APPS entry) rather than
    in `apps.accounts` — `accounts` is a SHARED_APPS app (User/Membership must
    be visible from the public schema for login), but Branch balances are
    each tenant's own money and must not be reachable across schemas. See
    docs/gap-closure/modules/01-accounts-branches/architecture.md §4.

    Currency set (TZS/USD/ZMW, matching Thosmamis exactly, confirmed with the
    business 2026-08-09 — see rules.md) is a fixed field map, not a
    tenant-configurable list, for the same reason Thosmamis hardcodes it:
    adding a currency later is a migration either way, so a free-text
    currency field would only buy fragility (typos, no validation) for no
    real flexibility today.
    """

    COUNTRY_CHOICES = [
        ("TZ", "Tanzania"),
        ("ZM", "Zambia"),
    ]

    CURRENCY_BALANCE_FIELD_MAP = {
        "TZS": "balance_tzs",
        "Tsh": "balance_tzs",
        "USD": "balance_usd",
        "Dollar": "balance_usd",
        "ZMW": "balance_kwacha",
        "Kwacha": "balance_kwacha",
    }

    name = models.CharField(max_length=100, unique=True)
    branch_code = models.CharField(max_length=20, unique=True)
    country = models.CharField(max_length=2, choices=COUNTRY_CHOICES, default="TZ")

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    physical_address = models.TextField(blank=True)

    balance_tzs = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Balance in Tanzanian Shillings",
    )
    balance_usd = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Balance in US Dollars",
    )
    balance_kwacha = models.DecimalField(
        max_digits=15, decimal_places=2, default=Decimal("0.00"),
        validators=[MinValueValidator(Decimal("0.00"))],
        help_text="Balance in Zambian Kwacha",
    )

    is_head_office = models.BooleanField(default=False)
    parent_branch = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="sub_branches",
    )
    manager = models.ForeignKey(
        "accounts.User", on_delete=models.SET_NULL, null=True, blank=True,
        related_name="managed_branches",
    )

    class Meta:
        ordering = ["country", "name"]
        verbose_name_plural = "Branches"

    def __str__(self):
        return f"{self.name} ({self.country})"

    def get_balance_by_currency(self, currency):
        field_name = self.CURRENCY_BALANCE_FIELD_MAP.get(currency)
        return getattr(self, field_name) if field_name else Decimal("0.00")

    def has_sufficient_balance(self, currency, amount):
        return self.get_balance_by_currency(currency) >= amount

    def update_balance(self, currency, amount, *, operation="subtract"):
        """Read-then-write balance update for the caller's already-locked
        row. Callers touching a shared balance under possible concurrent
        requests (deposit/transfer approval) must `select_for_update()` the
        Branch row themselves before calling this — this method does not
        lock on its own, matching how the approval view composes it inside
        its own atomic/locked block."""
        field_name = self.CURRENCY_BALANCE_FIELD_MAP.get(currency)
        if not field_name:
            raise ValueError(f"Unsupported currency: {currency}")

        current_balance = getattr(self, field_name)
        if operation == "subtract":
            if current_balance < amount:
                raise InsufficientBalance(
                    f"Insufficient {currency} balance. Current: {current_balance}, Required: {amount}",
                    available=current_balance, required=amount,
                )
            new_balance = current_balance - amount
        else:
            new_balance = current_balance + amount

        setattr(self, field_name, new_balance)
        self.save(update_fields=[field_name, "updated_at"])
        return new_balance

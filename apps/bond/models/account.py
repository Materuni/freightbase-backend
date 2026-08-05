from django.db import models
from apps.core.models import StatusModel


class BondAccount(StatusModel):
    """A customs security/guarantee account (CB3/CB4/CB6/CB8) that in-bond
    files draw against."""

    BOND_TYPES = [("CB3", "CB3"), ("CB4", "CB4"), ("CB6", "CB6"), ("CB8", "CB8")]

    account_number = models.CharField(max_length=50, unique=True)
    bond_type = models.CharField(max_length=10, choices=BOND_TYPES)
    taxpayer_tin = models.CharField(max_length=20, blank=True)
    valid_from = models.DateField()
    valid_to = models.DateField()
    unlimited_guarantee = models.BooleanField(default=False)
    guarantee_amount = models.DecimalField(max_digits=16, decimal_places=2, default=0)
    current_balance = models.DecimalField(max_digits=16, decimal_places=2, default=0)

    def __str__(self):
        return f"{self.account_number} ({self.bond_type})"

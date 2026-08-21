from django.db import models

from apps.core.models import StatusModel


class PayrollProfile(StatusModel):
    """Tenant-scoped compensation row for one employee.

    Thosmamis stores `base_salary` / `payment_method` / `account_number` on
    `User`. Freightbase's User/Membership live in the public schema, so pay
    data cannot live there without leaking across tenants. One row per
    employee in this tenant schema is the isolation boundary — see
    docs/gap-closure/modules/05-finance-payroll/rules.md.
    """

    PAYMENT_METHOD = [
        ("cash", "Cash"),
        ("bank", "Bank Transfer"),
        ("cheque", "Cheque"),
        ("mobile", "Mobile Money"),
    ]
    CURRENCY = [
        ("TZS", "Tanzanian Shilling"),
        ("USD", "US Dollar"),
        ("ZMW", "Zambian Kwacha"),
    ]

    employee = models.OneToOneField(
        "accounts.User", on_delete=models.CASCADE, related_name="payroll_profile",
    )
    base_salary = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD, default="bank")
    account_number = models.CharField(max_length=50, blank=True)

    class Meta:
        ordering = ["employee__first_name", "employee__last_name", "employee__email"]

    def __str__(self):
        return f"{self.employee_id} — {self.base_salary} {self.currency}"

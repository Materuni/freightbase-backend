from django.db import models
from apps.core.models import StatusModel


class Invoice(StatusModel):
    """A client invoice (against a clearance file or trip). Tenant-scoped."""
    INVOICE_TYPE = [("clearance", "Clearance"), ("transport", "Transport"), ("other", "Other")]
    INVOICE_STATUS = [("draft", "Draft"), ("sent", "Sent"), ("partially_paid", "Partially Paid"),
                      ("paid", "Paid"), ("overdue", "Overdue"), ("cancelled", "Cancelled")]
    CURRENCY = [("TZS", "Tanzanian Shilling"), ("USD", "US Dollar"), ("ZMW", "Zambian Kwacha")]

    invoice_number = models.CharField(max_length=50, unique=True)
    client = models.ForeignKey("directory.Client", on_delete=models.CASCADE, related_name="invoices")
    invoice_type = models.CharField(max_length=20, choices=INVOICE_TYPE, default="clearance")
    clearance_file = models.ForeignKey("clearance.ClearanceFile", null=True, blank=True,
                                       on_delete=models.SET_NULL, related_name="invoices")
    trip = models.ForeignKey("transportation.Trip", null=True, blank=True,
                             on_delete=models.SET_NULL, related_name="invoices")
    invoice_status = models.CharField(max_length=20, choices=INVOICE_STATUS, default="draft")
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, choices=CURRENCY, default="TZS")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    @property
    def outstanding_amount(self):
        return self.total_amount - self.paid_amount

    def __str__(self):
        return self.invoice_number

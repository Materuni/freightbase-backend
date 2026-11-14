import django_filters
from django.db.models import F
from django.utils import timezone

from apps.finance.models import Invoice

#: An invoice the client has been asked to pay and has not fully paid.
OPEN_INVOICE_STATUSES = ("sent", "partially_paid", "overdue")


def outstanding_invoices(queryset):
    """Invoices with money still owed: sent, not cancelled, not fully paid.
    The one definition behind the Outstanding tab and the receivables totals,
    so the list and the figure above it agree."""
    return queryset.filter(invoice_status__in=OPEN_INVOICE_STATUSES, total_amount__gt=F("paid_amount"))


def overdue_invoices(queryset):
    """Outstanding invoices whose due date has passed."""
    return outstanding_invoices(queryset).filter(due_date__lt=timezone.localdate())


class InvoiceFilter(django_filters.FilterSet):
    outstanding = django_filters.BooleanFilter(method="filter_outstanding")
    overdue = django_filters.BooleanFilter(method="filter_overdue")
    invoice_date_after = django_filters.DateFilter(field_name="invoice_date", lookup_expr="gte")
    invoice_date_before = django_filters.DateFilter(field_name="invoice_date", lookup_expr="lte")

    class Meta:
        model = Invoice
        fields = ["invoice_status", "invoice_type", "client", "trip", "clearance_file", "currency"]

    def filter_outstanding(self, queryset, name, value):
        return outstanding_invoices(queryset) if value else queryset

    def filter_overdue(self, queryset, name, value):
        return overdue_invoices(queryset) if value else queryset

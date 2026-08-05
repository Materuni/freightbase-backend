from datetime import date
from decimal import Decimal
from django.db.models import Sum, Count, Q
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import Invoice, Payment
from apps.finance.serializers import InvoiceSerializer


class InvoiceViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["invoice_status", "invoice_type", "client"]
    search_fields = ["invoice_number"]

    def get_queryset(self):
        return Invoice.internal.all()

    @action(detail=True, methods=["post"], url_path="record-payment")
    def record_payment(self, request, pk=None):
        """Record a payment against an invoice: creates a Payment and updates the
        invoice's paid_amount + status (paid / partially_paid). Core AR workflow."""
        invoice = self.get_object()
        try:
            amount = Decimal(str(request.data.get("amount", "0")))
        except Exception:
            return Response({"detail": "Invalid amount."}, status=status.HTTP_400_BAD_REQUEST)
        if amount <= 0:
            return Response({"detail": "Amount must be positive."}, status=status.HTTP_400_BAD_REQUEST)

        Payment.objects.create(
            invoice=invoice, amount=amount,
            payment_date=request.data.get("payment_date") or date.today(),
            method=request.data.get("method", "bank"),
            reference=request.data.get("reference", ""),
        )
        invoice.paid_amount = (invoice.paid_amount or 0) + amount
        if invoice.paid_amount >= invoice.total_amount and invoice.total_amount > 0:
            invoice.invoice_status = "paid"
        elif invoice.paid_amount > 0:
            invoice.invoice_status = "partially_paid"
        invoice.save(update_fields=["paid_amount", "invoice_status", "updated_at"])
        return Response(InvoiceSerializer(invoice).data)

    @action(detail=False, methods=["get"], url_path="receivables")
    def receivables(self, request):
        """Accounts-receivable summary: outstanding by aging bucket + top debtors."""
        today = date.today()
        qs = Invoice.objects.exclude(invoice_status__in=["paid", "cancelled", "draft"])
        buckets = {"current": Decimal(0), "d1_30": Decimal(0), "d31_60": Decimal(0), "d60_plus": Decimal(0)}
        for inv in qs:
            out = (inv.total_amount or 0) - (inv.paid_amount or 0)
            if out <= 0:
                continue
            due = inv.due_date or inv.invoice_date
            days = (today - due).days if due else 0
            if days <= 0:
                buckets["current"] += out
            elif days <= 30:
                buckets["d1_30"] += out
            elif days <= 60:
                buckets["d31_60"] += out
            else:
                buckets["d60_plus"] += out
        total = sum(buckets.values())
        return Response({
            "total_outstanding": float(total),
            "aging": [
                {"label": "Current", "value": float(buckets["current"])},
                {"label": "1-30 days", "value": float(buckets["d1_30"])},
                {"label": "31-60 days", "value": float(buckets["d31_60"])},
                {"label": "60+ days", "value": float(buckets["d60_plus"])},
            ],
        })

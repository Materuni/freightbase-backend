from datetime import date
from decimal import Decimal
from django.db.models import Count, F, Sum
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets, status
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsFinance, IsOwnerOrHOD, IsTenantMember
from apps.finance.filters import InvoiceFilter, outstanding_invoices, overdue_invoices
from apps.finance.models import Invoice
from apps.finance.serializers import InvoiceDetailSerializer, InvoiceSerializer


class InvoiceViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = InvoiceSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = InvoiceFilter
    # Found by its own number, the client, or the file / trip it bills.
    search_fields = ["invoice_number", "client__name", "clearance_file__file_ref", "trip__reference"]

    def get_queryset(self):
        return Invoice.internal.select_related("client", "clearance_file", "trip", "sent_by", "cancelled_by")

    def get_serializer_class(self):
        # The invoice's own page gets its lines and payments too.
        return InvoiceDetailSerializer if self.action == "retrieve" else InvoiceSerializer

    def get_permissions(self):
        if self.action in ("send", "cancel"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        if self.action == "record_payment":
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        invoice = self.get_object()
        invoice.mark_as_sent(user=request.user)
        return Response(InvoiceDetailSerializer(invoice).data)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        invoice = self.get_object()
        invoice.cancel(user=request.user, reason=request.data.get("reason", ""))
        return Response(InvoiceDetailSerializer(invoice).data)

    @action(detail=True, methods=["post"], url_path="record-payment")
    def record_payment(self, request, pk=None):
        """Record a payment against an invoice: creates a Payment and updates the
        invoice's paid_amount + status (paid / partially_paid). Core AR workflow."""
        invoice = self.get_object()
        try:
            amount = Decimal(str(request.data.get("amount", "0")))
        except Exception:
            return Response({"detail": "Invalid amount."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            invoice.record_payment(
                amount=amount,
                payment_date=request.data.get("payment_date") or date.today(),
                method=request.data.get("method", "bank"),
                reference=request.data.get("reference", ""),
                notes=request.data.get("notes", ""),
                user=request.user,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(InvoiceSerializer(invoice).data)

    @staticmethod
    def _owed_by_currency():
        """What clients owe, one row per currency (amounts in different
        currencies are never added together), with how much of it is late.
        Same invoices as the list's ?outstanding=true and ?overdue=true."""
        owed = F("total_amount") - F("paid_amount")
        rows = {
            r["currency"]: {"currency": r["currency"], "outstanding": str(r["amount"] or 0), "invoices": r["n"],
                            "overdue": "0", "overdue_invoices": 0}
            for r in outstanding_invoices(Invoice.internal.all()).values("currency")
            .annotate(amount=Sum(owed), n=Count("id")).order_by("currency")
        }
        for r in (overdue_invoices(Invoice.internal.all()).values("currency")
                  .annotate(amount=Sum(owed), n=Count("id"))):
            rows[r["currency"]].update(overdue=str(r["amount"] or 0), overdue_invoices=r["n"])
        return list(rows.values())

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
            "by_currency": self._owed_by_currency(),
            "total_outstanding": float(total),
            "aging": [
                {"label": "Current", "value": float(buckets["current"])},
                {"label": "1-30 days", "value": float(buckets["d1_30"])},
                {"label": "31-60 days", "value": float(buckets["d31_60"])},
                {"label": "60+ days", "value": float(buckets["d60_plus"])},
            ],
        })

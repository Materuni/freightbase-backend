from decimal import Decimal, InvalidOperation

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import BondInvoice, ChassisUnit
from apps.bond.serializers import BondInvoiceSerializer


class BondInvoiceViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only -- invoices are created only via
    InBondFileViewSet.generate_due_invoice(), matching this program's
    established pattern for auto-generated financial documents."""

    serializer_class = BondInvoiceSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["inbond_file", "payment_status"]

    def get_queryset(self):
        return BondInvoice.internal.select_related("inbond_file__client").prefetch_related("payments")

    @action(detail=True, methods=["post"], url_path="add-payment")
    def add_payment(self, request, pk=None):
        invoice = self.get_object()
        try:
            amount_paid = Decimal(str(request.data.get("amount_paid")))
        except (InvalidOperation, TypeError):
            return Response({"detail": "A valid amount_paid is required."}, status=http_status.HTTP_400_BAD_REQUEST)

        chassis_units = None
        raw_ids = request.data.get("chassis_units")
        if raw_ids:
            chassis_units = ChassisUnit.internal.filter(pk__in=raw_ids, inbond_file=invoice.inbond_file)

        try:
            invoice.record_payment(
                amount_paid=amount_paid, processed_by=request.user,
                payment_date=request.data.get("payment_date"),
                payment_method=request.data.get("payment_method", ""),
                chassis_units=chassis_units, notes=request.data.get("notes", ""),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        invoice.refresh_from_db()
        return Response(self.get_serializer(invoice).data)

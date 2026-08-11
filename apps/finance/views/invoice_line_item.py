from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import InvoiceLineItem
from apps.finance.serializers import InvoiceLineItemSerializer


class InvoiceLineItemViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = InvoiceLineItemSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["invoice"]

    def get_queryset(self):
        return InvoiceLineItem.internal.select_related("invoice", "truck_assignment")

    def perform_create(self, serializer):
        line_item = serializer.save()
        if line_item.invoice.sent_date:
            line_item.invoice.mark_amended()

    def perform_update(self, serializer):
        line_item = serializer.save()
        if line_item.invoice.sent_date:
            line_item.invoice.mark_amended()

    def perform_destroy(self, instance):
        invoice = instance.void(changed_by=self.request.user)
        if invoice.sent_date:
            invoice.mark_amended()

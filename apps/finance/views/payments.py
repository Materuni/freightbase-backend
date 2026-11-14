from rest_framework import viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import Payment
from apps.finance.serializers import PaymentSerializer


class PaymentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['method', 'invoice']

    def get_queryset(self):
        return Payment.internal.select_related("receipt")

    def _refuse_receipt_split(self, instance):
        """A split of a client receipt is changed only by cancelling the
        receipt, which also puts the invoice and the trip's record right."""
        if instance.receipt_id:
            raise ValidationError({
                "detail": f"This payment is part of receipt {instance.receipt.receipt_number}. "
                          "Cancel the receipt instead.",
            })

    def perform_update(self, serializer):
        self._refuse_receipt_split(serializer.instance)
        super().perform_update(serializer)

    def perform_destroy(self, instance):
        self._refuse_receipt_split(instance)
        invoice = instance.invoice
        instance.delete()
        invoice.update_status_from_payments()

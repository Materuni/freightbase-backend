from django.db import transaction
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsFinance, IsTenantMember
from apps.finance.models import Payment
from apps.finance.serializers import PaymentSerializer


class PaymentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['method', 'invoice']

    def get_queryset(self):
        return Payment.internal.select_related("receipt__recorded_by", "recorded_by")

    def get_permissions(self):
        if self.action == "cancel":
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Cancel a payment recorded straight on the invoice: it stops counting,
        the invoice owes it again, and it stays on record as cancelled. A split
        of a client receipt is cancelled with its receipt instead."""
        reason = (request.data.get("reason") or "").strip()
        if not reason:
            return Response({"detail": "Give the reason for cancelling the payment."}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            payment = Payment.internal.select_for_update().filter(pk=pk).first()
            if payment is None:
                return Response({"detail": "This payment is already cancelled or was not found."},
                                status=status.HTTP_404_NOT_FOUND)
            self._refuse_receipt_split(payment)
            payment.cancel_reason = reason
            payment.save(update_fields=["cancel_reason", "updated_at"])
            payment.soft_delete(changed_by=request.user)
            trip_payment = payment.trip_payment
            if trip_payment is not None and trip_payment.payment_status != "cancelled":
                trip_payment.payment_status = "cancelled"
                trip_payment.save(update_fields=["payment_status", "updated_at"])
            payment.invoice.update_status_from_payments()
        return Response({"id": str(payment.id), "cancelled": True})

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

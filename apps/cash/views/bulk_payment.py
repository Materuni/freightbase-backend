from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.cash.models import BulkPaymentBatch
from apps.cash.permissions import can_process_payment
from apps.cash.serializers import BulkPaymentBatchSerializer, CashRequestSerializer


class BulkPaymentBatchViewSet(TenantScopedMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read + cancel only — a batch is created via
    CashRequestViewSet.bulk_pay, never directly against this resource.

    Registered under its own `bulk-payment-batches` prefix rather than
    design.md's originally-sketched `/cash-requests/bulk-pay/<batch_id>/
    cancel/` — a batch id isn't a cash-request id, so nesting it under that
    resource doesn't fit DRF's router the way the rest of that resource's
    detail routes do; a dedicated resource is the more RESTful fit for the
    same operation design.md was describing.
    """

    serializer_class = BulkPaymentBatchSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return BulkPaymentBatch.objects.select_related("branch", "processed_by", "cancelled_by")

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        batch = self.get_object()
        cash_requests_in_batch = list(batch.cash_requests.all())
        for cr in cash_requests_in_batch:
            if not can_process_payment(request, cr):
                return Response({"detail": f"You do not have permission to cancel payment for {cr.request_number}."}, status=403)

        try:
            reversed_requests = batch.cancel(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        return Response({
            "batch": BulkPaymentBatchSerializer(batch).data,
            "cash_requests": CashRequestSerializer(reversed_requests, many=True).data,
        })

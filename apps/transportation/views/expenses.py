from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.transportation.models import TransportationExpense
from apps.transportation.serializers import TransportationExpenseSerializer


class TransportationExpenseViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """A normalized, trip-scoped view of cash.CashRequest disbursements.
    `amount_requested`/`amount_approved`/`currency`/`operational_status`
    are read-only on the API -- they're snapshots kept in sync via
    `sync_from_cash_request()`/the `resync` action, not caller-editable."""

    serializer_class = TransportationExpenseSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["trip", "assignment", "category", "operational_status"]

    def get_queryset(self):
        return TransportationExpense.internal.select_related(
            "trip",
            "assignment__vehicle",
            "assignment__trailer",
            "assignment__driver",
            "cash_request__requested_by",
            "cash_request__category",
        )

    def list(self, request, *args, **kwargs):
        trip_id = request.query_params.get("trip")
        if trip_id:
            from apps.transportation.services.expense_sync import ensure_expenses_for_trip
            ensure_expenses_for_trip(trip_id)
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        cash_request = serializer.validated_data["cash_request"]
        expense = serializer.save(
            amount_requested=cash_request.amount_requested,
            amount_approved=cash_request.amount_approved,
            currency=cash_request.currency,
        )
        expense.sync_from_cash_request()

    @action(detail=True, methods=["post"])
    def resync(self, request, pk=None):
        """Re-pull amount/currency/status from the linked CashRequest --
        for when the cash request's own approval/payment state changed
        after this expense record was created."""
        expense = self.get_object()
        expense.sync_from_cash_request()
        return Response(self.get_serializer(expense).data)

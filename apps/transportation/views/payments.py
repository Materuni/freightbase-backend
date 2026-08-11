from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.transportation.models import TripPayment
from apps.transportation.permissions import can_manage_trip_financials
from apps.transportation.serializers import TripPaymentSerializer


class TripPaymentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TripPaymentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["trip", "payment_type", "payment_status"]

    def get_queryset(self):
        return TripPayment.internal.select_related("trip", "confirmed_by")

    def _check_can_manage(self, request):
        if not can_manage_trip_financials(request):
            self.permission_denied(request, message="Only Owner/Admin, HOD, or Finance can manage trip payments.")

    def perform_create(self, serializer):
        self._check_can_manage(self.request)
        serializer.save()

    def perform_update(self, serializer):
        self._check_can_manage(self.request)
        serializer.save()

    def perform_destroy(self, instance):
        self._check_can_manage(self.request)
        instance.delete()

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        self._check_can_manage(request)
        payment = self.get_object()
        try:
            payment.confirm(confirmed_by=request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(payment).data)

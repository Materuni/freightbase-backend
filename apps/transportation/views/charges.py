from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import Invoice
from apps.transportation.models import Trip, TripAdditionalCharge, TruckAssignment
from apps.transportation.permissions import can_manage_trip_financials
from apps.transportation.serializers import TripAdditionalChargeCreateSerializer, TripAdditionalChargeSerializer
from apps.transportation.services.trip_charge_service import create_trip_charge


class TripAdditionalChargeViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Read/create/cancel only -- charges are never edited in place once
    created (matches Thosmamis: no update view exists for
    TripAdditionalCharge, only list/create/cancel)."""

    serializer_class = TripAdditionalChargeSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["trip", "charge_type"]

    def get_queryset(self):
        return TripAdditionalCharge.internal.select_related("trip", "truck_assignment")

    def get_permissions(self):
        if self.action in ("create", "cancel"):
            return [IsAuthenticated(), IsTenantMember()]
        return super().get_permissions()

    def create(self, request, *args, **kwargs):
        if not can_manage_trip_financials(request):
            self.permission_denied(request, message="Only Owner/Admin, HOD, or Finance can add trip charges.")

        input_serializer = TripAdditionalChargeCreateSerializer(data=request.data)
        input_serializer.is_valid(raise_exception=True)
        data = input_serializer.validated_data

        trip = Trip.internal.filter(pk=data["trip"]).first()
        if not trip:
            return Response({"detail": "Unknown trip."}, status=http_status.HTTP_400_BAD_REQUEST)
        truck_assignment = None
        if data.get("truck_assignment"):
            truck_assignment = TruckAssignment.objects.filter(pk=data["truck_assignment"]).first()
        additional = list(TruckAssignment.objects.filter(pk__in=data.get("additional_truck_assignments") or []))
        invoice = None
        if data.get("invoice"):
            invoice = Invoice.internal.filter(pk=data["invoice"]).first()

        try:
            charge = create_trip_charge(
                trip, request.user, charge_type=data["charge_type"], description=data["description"],
                notes=data.get("notes", ""), period_start_date=data.get("period_start_date"),
                period_end_date=data.get("period_end_date"), amount=data["amount"],
                currency=data.get("currency"), truck_assignment=truck_assignment,
                additional_truck_assignments=additional, invoice=invoice,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)

        return Response(self.get_serializer(charge).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        if not can_manage_trip_financials(request):
            self.permission_denied(request, message="Only Owner/Admin, HOD, or Finance can cancel trip charges.")
        charge = self.get_object()
        reason = request.data.get("reason")
        if not reason or not str(reason).strip():
            return Response({"detail": "A cancellation reason is required."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            charge.cancel(request.user, str(reason).strip())
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(charge).data)

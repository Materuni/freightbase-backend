from datetime import datetime as dt
from decimal import Decimal, InvalidOperation

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import TruckFuelBalance, TruckFuelTransaction
from apps.fuel.permissions import can_manage_fuel_orders
from apps.fuel.serializers import TruckFuelBalanceSerializer, TruckFuelTransactionSerializer
from apps.fuel.services.truck_fuel_service import TruckFuelService
from apps.transportation.models import TruckAssignment


def _parse_decimal(value):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError):
        return None


def _parse_date(value):
    if not value:
        return None
    try:
        return dt.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return None


class TruckFuelBalanceViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Balances are read-only in bulk; all mutation happens through the
    actions below, each delegating to TruckFuelService (matches Phase B's
    FuelProviderViewSet pattern -- no direct create/update on the cached
    balance row)."""

    serializer_class = TruckFuelBalanceSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vehicle"]

    def get_queryset(self):
        return TruckFuelBalance.internal.select_related("vehicle", "reset_by")

    def _check_can_manage(self, request):
        if not can_manage_fuel_orders(request):
            self.permission_denied(request, message="Only Owner/Admin, HOD, or Finance can adjust or reset a truck's fuel counter.")

    def _resolve_truck_assignment(self, request):
        pk = request.data.get("truck_assignment")
        if not pk:
            return None
        return TruckAssignment.objects.filter(pk=pk).first()

    @action(detail=True, methods=["post"], url_path="recalculate")
    def recalculate(self, request, pk=None):
        balance = self.get_object()
        new_balance = balance.recalculate_balance()
        return Response({"new_balance": str(new_balance), "balance": self.get_serializer(balance).data})

    @action(detail=True, methods=["post"], url_path="record-consumption")
    def record_consumption(self, request, pk=None):
        balance = self.get_object()
        liters = _parse_decimal(request.data.get("liters"))
        if liters is None or liters <= 0:
            return Response({"detail": "A positive liters value is required."}, status=http_status.HTTP_400_BAD_REQUEST)

        try:
            txn = TruckFuelService.record_consumption(
                vehicle=balance.vehicle, liters=liters,
                truck_assignment=self._resolve_truck_assignment(request),
                odometer_reading=_parse_decimal(request.data.get("odometer_reading")),
                consumption_location=request.data.get("consumption_location", ""),
                reference_code=request.data.get("reference_code", ""),
                notes=request.data.get("notes", ""), user=request.user,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(TruckFuelTransactionSerializer(txn).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="adjust")
    def adjust(self, request, pk=None):
        self._check_can_manage(request)
        balance = self.get_object()
        liters = _parse_decimal(request.data.get("liters"))
        if liters is None or liters == 0:
            return Response({"detail": "A non-zero liters value is required."}, status=http_status.HTTP_400_BAD_REQUEST)

        try:
            txn = TruckFuelService.record_adjustment(
                vehicle=balance.vehicle, liters=liters,
                truck_assignment=self._resolve_truck_assignment(request),
                reference_code=request.data.get("reference_code", ""),
                notes=request.data.get("notes", ""), user=request.user,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(TruckFuelTransactionSerializer(txn).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="reset")
    def reset(self, request, pk=None):
        self._check_can_manage(request)
        balance = self.get_object()
        opening_liters = _parse_decimal(request.data.get("opening_liters"))
        if opening_liters is None or opening_liters < 0:
            return Response({"detail": "A non-negative opening_liters value is required."}, status=http_status.HTTP_400_BAD_REQUEST)

        try:
            updated = TruckFuelService.reset_fuel_counter(
                vehicle=balance.vehicle, opening_liters=opening_liters,
                notes=request.data.get("notes", ""), user=request.user,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(updated).data)

    @action(detail=True, methods=["get"], url_path="statistics")
    def statistics(self, request, pk=None):
        balance = self.get_object()
        stats = TruckFuelService.get_truck_statistics(balance.vehicle)
        return Response({k: (str(v) if isinstance(v, Decimal) else v) for k, v in stats.items()})

    @action(detail=True, methods=["get"], url_path="statement")
    def statement(self, request, pk=None):
        balance = self.get_object()
        statement = TruckFuelService.get_truck_statement(
            balance.vehicle,
            date_from=_parse_date(request.query_params.get("date_from")),
            date_to=_parse_date(request.query_params.get("date_to")),
        )
        return Response(statement)


class TruckFuelTransactionViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = TruckFuelTransactionSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vehicle", "transaction_type", "truck_assignment", "fuel_order"]

    def get_queryset(self):
        return TruckFuelTransaction.internal.select_related("vehicle", "fuel_order", "truck_assignment", "created_by")

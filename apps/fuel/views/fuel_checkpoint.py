from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models.functions import Coalesce
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelCheckpoint, FuelCheckpointCity, FuelConsumptionCheckpoint, TripFuelCheckpoint
from apps.fuel.serializers import (
    FuelCheckpointCitySerializer, FuelCheckpointSerializer, FuelConsumptionCheckpointSerializer,
    FuelConsumptionCheckpointUpdateSerializer, TripFuelCheckpointSerializer,
)
from apps.transportation.models import TruckAssignment


def _to_decimal(value):
    """Request bodies arrive as JSON-native types (str/number); model
    save() does raw Decimal arithmetic, so values must be coerced before
    they reach objects.create() -- Django doesn't coerce field values on
    plain attribute assignment the way form/serializer validation does."""
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


class FuelCheckpointCityViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelCheckpointCitySerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["country"]

    def get_queryset(self):
        return FuelCheckpointCity.internal.all()


class FuelCheckpointViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelCheckpointSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["from_location", "to_location", "truck_type", "fuel_ratio"]

    def get_queryset(self):
        return FuelCheckpoint.internal.select_related("from_location", "to_location")


class TripFuelCheckpointViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Planned route segments for a trip."""

    serializer_class = TripFuelCheckpointSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["trip"]

    def get_queryset(self):
        return TripFuelCheckpoint.internal.select_related("fuel_checkpoint__from_location", "fuel_checkpoint__to_location")


class FuelConsumptionCheckpointViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Consumption records. `create()` auto-derives `from_odometer_reading`
    from the truck assignment's previous checkpoint when not supplied
    (chaining), locking the assignment row so two concurrent creations
    can't both chain off the same stale previous checkpoint -- matches
    Thosmamis's `FuelConsumptionCheckpointCreateSerializer.create()`."""

    serializer_class = FuelConsumptionCheckpointSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["truck_assignment", "fuel_checkpoint"]

    def get_queryset(self):
        return FuelConsumptionCheckpoint.internal.select_related(
            "truck_assignment__vehicle", "truck_assignment__driver", "truck_assignment__trip",
            "fuel_checkpoint__from_location", "fuel_checkpoint__to_location", "recorded_by",
        )

    def get_serializer_class(self):
        if self.action in ("update", "partial_update"):
            return FuelConsumptionCheckpointUpdateSerializer
        return FuelConsumptionCheckpointSerializer

    @staticmethod
    def _last_checkpoint(assignment):
        return (
            FuelConsumptionCheckpoint.objects.filter(truck_assignment=assignment)
            .annotate(effective_date=Coalesce("checkpoint_date", "created_at"))
            .order_by("-effective_date", "-created_at").first()
        )

    def create(self, request, *args, **kwargs):
        truck_assignment_id = request.data.get("truck_assignment")
        fuel_checkpoint_id = request.data.get("fuel_checkpoint")
        if not truck_assignment_id or not fuel_checkpoint_id:
            return Response({"detail": "truck_assignment and fuel_checkpoint are required."}, status=http_status.HTTP_400_BAD_REQUEST)

        with transaction.atomic():
            try:
                assignment = TruckAssignment.objects.select_for_update().get(pk=truck_assignment_id)
            except TruckAssignment.DoesNotExist:
                return Response({"detail": "Unknown truck assignment."}, status=http_status.HTTP_400_BAD_REQUEST)
            try:
                fuel_checkpoint = FuelCheckpoint.internal.get(pk=fuel_checkpoint_id)
            except FuelCheckpoint.DoesNotExist:
                return Response({"detail": "Unknown fuel checkpoint segment."}, status=http_status.HTTP_400_BAD_REQUEST)

            from_odo = _to_decimal(request.data.get("from_odometer_reading"))
            if from_odo is None:
                last_cp = self._last_checkpoint(assignment)
                if last_cp is None:
                    return Response(
                        {"detail": "from_odometer_reading is required for the first checkpoint on this assignment."},
                        status=http_status.HTTP_400_BAD_REQUEST,
                    )
                from_odo = last_cp.to_odometer_reading

            to_odo = _to_decimal(request.data.get("to_odometer_reading"))
            if to_odo is not None and from_odo is not None and to_odo < from_odo:
                return Response({"detail": "to_odometer_reading must be greater than or equal to from_odometer_reading."}, status=http_status.HTTP_400_BAD_REQUEST)

            checkpoint = FuelConsumptionCheckpoint.objects.create(
                truck_assignment=assignment, fuel_checkpoint=fuel_checkpoint,
                from_odometer_reading=from_odo, to_odometer_reading=to_odo,
                fuel_ratio_override=_to_decimal(request.data.get("fuel_ratio_override")),
                checkpoint_date=request.data.get("checkpoint_date") or None,
                notes=request.data.get("notes", ""), recorded_by=request.user,
            )
        return Response(self.get_serializer(checkpoint).data, status=http_status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"], url_path="bulk-create-for-trip")
    def bulk_create_for_trip(self, request):
        """Add one route checkpoint to every active truck assignment on a
        trip in one call -- matches Thosmamis's bulk trip-checkpoint
        workflow. `skip_existing_open` (default True) skips assignments
        that already have an open row (no to_odometer yet) for this same
        segment instead of duplicating it."""
        trip_id = request.data.get("trip")
        fuel_checkpoint_id = request.data.get("fuel_checkpoint")
        if not trip_id or not fuel_checkpoint_id:
            return Response({"detail": "trip and fuel_checkpoint are required."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            fuel_checkpoint = FuelCheckpoint.internal.get(pk=fuel_checkpoint_id)
        except FuelCheckpoint.DoesNotExist:
            return Response({"detail": "Unknown fuel checkpoint segment."}, status=http_status.HTTP_400_BAD_REQUEST)

        skip_existing_open = request.data.get("skip_existing_open", True)
        checkpoint_date = request.data.get("checkpoint_date")
        notes = request.data.get("notes", "")

        assignments = TruckAssignment.objects.filter(trip_id=trip_id).exclude(assignment_status="cancelled")
        limit_ids = request.data.get("assignment_ids")
        if limit_ids:
            assignments = assignments.filter(pk__in=limit_ids)

        created = []
        with transaction.atomic():
            for assignment in assignments.select_for_update():
                if skip_existing_open and FuelConsumptionCheckpoint.objects.filter(
                    truck_assignment=assignment, fuel_checkpoint=fuel_checkpoint, to_odometer_reading__isnull=True,
                ).exists():
                    continue
                last_cp = self._last_checkpoint(assignment)
                from_odo = last_cp.to_odometer_reading if last_cp else None
                if from_odo is None:
                    continue  # can't chain without a starting odometer reading -- skip, don't fail the whole batch
                created.append(FuelConsumptionCheckpoint.objects.create(
                    truck_assignment=assignment, fuel_checkpoint=fuel_checkpoint,
                    from_odometer_reading=from_odo, checkpoint_date=checkpoint_date,
                    notes=notes, recorded_by=request.user,
                ))
        return Response(FuelConsumptionCheckpointSerializer(created, many=True).data, status=http_status.HTTP_201_CREATED)

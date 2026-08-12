from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.transportation.models import Trip, TruckAssignment
from apps.transportation.serializers import TripSerializer, TruckAssignmentSerializer
from apps.transportation.services import trip_lifecycle


class TripViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TripSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ['trip_status', 'direction', 'client', 'vehicle']
    search_fields = ["reference", "origin", "destination"]

    def get_queryset(self):
        return Trip.internal.all()

    def get_permissions(self):
        if self.action == "cancel":
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    def _run_transition(self, fn, *args, **kwargs):
        trip = self.get_object()
        try:
            fn(trip, *args, **kwargs)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        trip.refresh_from_db()
        return Response(self.get_serializer(trip).data)

    @action(detail=True, methods=["post"])
    def start(self, request, pk=None):
        return self._run_transition(trip_lifecycle.start_trip, user=request.user)

    @action(detail=True, methods=["post"])
    def deliver(self, request, pk=None):
        return self._run_transition(trip_lifecycle.deliver_trip)

    @action(detail=True, methods=["post"], url_path="return")
    def mark_returning(self, request, pk=None):
        return self._run_transition(trip_lifecycle.mark_returning)

    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        return self._run_transition(
            trip_lifecycle.complete_trip, user=request.user,
            force_complete=bool(request.data.get("force_complete")),
            override_reason=request.data.get("override_reason", ""),
        )

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._run_transition(trip_lifecycle.cancel_trip, reason=request.data.get("reason", ""))


class TruckAssignmentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TruckAssignmentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["trip", "assignment_status"]

    def get_queryset(self):
        return TruckAssignment.objects.select_related("trip", "vehicle", "driver")

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            assignment = trip_lifecycle.create_assignment(
                trip=serializer.validated_data["trip"],
                vehicle=serializer.validated_data["vehicle"],
                driver=serializer.validated_data["driver"],
                quotation_amount=serializer.validated_data.get("quotation_amount", 0),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(assignment).data, status=http_status.HTTP_201_CREATED)

    def perform_destroy(self, instance):
        instance.assignment_status = "cancelled"
        instance.save(update_fields=["assignment_status", "updated_at"])
        trip_lifecycle.sync_vehicle_and_driver_status(instance)
        instance.delete()

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fleet.models import Vehicle
from apps.fleet.serializers import VehicleSerializer


class VehicleViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = VehicleSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ['vehicle_type', 'operational_status']
    search_fields = ["name", "plate_number", "manufacturer", "model"]

    def get_queryset(self):
        return Vehicle.internal.all()

    @action(detail=False, methods=["get"])
    def available(self, request):
        queryset = self.get_queryset().filter(operational_status="available", status="active")
        vehicle_types = request.query_params.get("vehicle_type")
        if vehicle_types:
            types = [t.strip() for t in vehicle_types.split(",") if t.strip()]
            queryset = queryset.filter(vehicle_type__in=types)
        serializer = self.get_serializer(queryset, many=True)
        return Response(serializer.data)

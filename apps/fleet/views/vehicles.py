from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fleet.models import Vehicle
from apps.fleet.serializers import VehicleSerializer


class VehicleViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = VehicleSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['vehicle_type', 'operational_status']

    def get_queryset(self):
        return Vehicle.internal.all()

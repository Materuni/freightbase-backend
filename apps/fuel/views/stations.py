from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelStation
from apps.fuel.serializers import FuelStationSerializer


class FuelStationViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelStationSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['provider']

    def get_queryset(self):
        return FuelStation.internal.all()

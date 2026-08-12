from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelPriceSnapshot
from apps.fuel.serializers import FuelPriceSnapshotSerializer


class FuelPriceSnapshotViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelPriceSnapshotSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["provider", "station", "currency"]

    def get_queryset(self):
        return FuelPriceSnapshot.internal.select_related("provider", "station")

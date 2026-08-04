from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelProvider
from apps.fuel.serializers import FuelProviderSerializer


class FuelProviderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelProviderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return FuelProvider.internal.all()

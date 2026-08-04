from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelOrder
from apps.fuel.serializers import FuelOrderSerializer


class FuelOrderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelOrderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['order_status', 'vehicle', 'provider']

    def get_queryset(self):
        return FuelOrder.internal.all()

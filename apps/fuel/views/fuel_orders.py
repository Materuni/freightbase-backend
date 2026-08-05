from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelOrder
from apps.fuel.serializers import FuelOrderSerializer


class FuelOrderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelOrderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ['order_status', 'vehicle', 'provider']
    search_fields = ["order_number"]

    def get_queryset(self):
        return FuelOrder.internal.all()

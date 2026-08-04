from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.operations.models import Trip
from apps.operations.serializers import TripSerializer


class TripViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TripSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['trip_status', 'direction', 'client', 'vehicle']

    def get_queryset(self):
        return Trip.internal.all()

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.operations.models import Trip
from apps.operations.serializers import TripSerializer


class TripViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = TripSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ['trip_status', 'direction', 'client', 'vehicle']
    search_fields = ["reference", "origin", "destination"]

    def get_queryset(self):
        return Trip.internal.all()

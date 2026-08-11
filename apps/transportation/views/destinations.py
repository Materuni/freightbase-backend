from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.transportation.models import Destination
from apps.transportation.serializers import DestinationSerializer


class DestinationViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """A canonical destination catalog for clean trip stats/reporting.
    Open to any tenant member -- matches Thosmamis's own
    DestinationListView/DestinationCreateView, both just [IsAuthenticated]."""

    serializer_class = DestinationSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return Destination.internal.all()

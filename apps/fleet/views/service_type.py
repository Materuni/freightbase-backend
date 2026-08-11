from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fleet.models import ServiceType
from apps.fleet.serializers import ServiceTypeSerializer


class ServiceTypeViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ServiceTypeSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ServiceType.internal.all()

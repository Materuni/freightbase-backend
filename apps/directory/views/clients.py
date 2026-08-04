from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.directory.models import Client
from apps.directory.serializers import ClientSerializer


class ClientViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClientSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["service_type"]

    def get_queryset(self):
        return Client.internal.all()

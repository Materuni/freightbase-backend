from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.directory.models import Client, ClientPersonnel
from apps.directory.serializers import ClientSerializer, ClientPersonnelSerializer


class ClientViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClientSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["service_type"]
    search_fields = ["name", "email", "phone", "tin_number", "city"]

    def get_queryset(self):
        return Client.internal.all()


class ClientPersonnelViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClientPersonnelSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["client", "contact_for_clearance", "contact_for_transportation", "contact_for_payment", "is_primary_contact"]
    search_fields = ["name", "email", "phone"]

    def get_queryset(self):
        return ClientPersonnel.internal.all()

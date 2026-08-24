from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
import django_filters

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.directory.models import Client, ClientPersonnel
from apps.directory.serializers import ClientSerializer, ClientPersonnelSerializer


class ClientFilter(django_filters.FilterSet):
    """Tabs treat clearance/transport as lanes (including `both`); the dropdown
    `service_type` filter stays exact so 'Clearance' vs 'Both' remain distinct."""
    service_tab = django_filters.CharFilter(method="filter_service_tab")
    name = django_filters.CharFilter(lookup_expr="icontains")
    email = django_filters.CharFilter(lookup_expr="icontains")
    phone = django_filters.CharFilter(lookup_expr="icontains")

    class Meta:
        model = Client
        fields = ["service_type", "status", "name", "email", "phone"]

    def filter_service_tab(self, queryset, name, value):
        if value == "clearance":
            return queryset.filter(service_type__in=["clearance", "both"])
        if value == "transport":
            return queryset.filter(service_type__in=["transport", "both"])
        return queryset


class ClientViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClientSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = ClientFilter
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

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.letters.models import Organization, Address
from apps.letters.serializers import OrganizationSerializer, AddressSerializer


class OrganizationViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = OrganizationSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["country"]

    def get_queryset(self):
        return Organization.internal.all()


class AddressViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = AddressSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["organization"]

    def get_queryset(self):
        return Address.internal.select_related("organization")

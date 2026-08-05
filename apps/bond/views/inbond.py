from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import InBondFile
from apps.bond.serializers import InBondFileSerializer


class InBondFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = InBondFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["client", "close_status", "location"]
    search_fields = ["reference_number", "bl_number", "tansad_number"]

    def get_queryset(self):
        return InBondFile.internal.select_related("client", "trip", "bond_account")

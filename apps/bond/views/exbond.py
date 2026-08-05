from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.bond.models import ExBondFile
from apps.bond.serializers import ExBondFileSerializer


class ExBondFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ExBondFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["inbond_file"]

    def get_queryset(self):
        return ExBondFile.internal.select_related("inbond_file")

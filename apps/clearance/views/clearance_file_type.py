from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.clearance.models import ClearanceFileType, ClearanceSubFileType
from apps.clearance.serializers import ClearanceFileTypeSerializer, ClearanceSubFileTypeSerializer


class ClearanceFileTypeViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceFileTypeSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ClearanceFileType.internal.select_related("default_workflow_type").prefetch_related("sub_types")


class ClearanceSubFileTypeViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceSubFileTypeSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["clearance_file_type"]

    def get_queryset(self):
        return ClearanceSubFileType.internal.select_related("clearance_file_type")

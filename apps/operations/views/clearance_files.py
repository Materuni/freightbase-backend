from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.operations.models import ClearanceFile
from apps.operations.serializers import ClearanceFileSerializer


class ClearanceFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['file_type', 'file_status', 'priority', 'client']

    def get_queryset(self):
        return ClearanceFile.internal.all()

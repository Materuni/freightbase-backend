from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.operations.models import ClearanceWorkflowType, ClearanceStage, ClearanceStatusEvent
from apps.operations.serializers import (
    ClearanceWorkflowTypeSerializer, ClearanceStageSerializer, ClearanceStatusEventSerializer,
)


class ClearanceWorkflowTypeViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceWorkflowTypeSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return ClearanceWorkflowType.internal.prefetch_related("stages")


class ClearanceStageViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceStageSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["workflow_type"]

    def get_queryset(self):
        return ClearanceStage.internal.select_related("workflow_type")


class ClearanceStatusEventViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only — events are only ever created as a side effect of
    start_workflow/advance on a ClearanceFile, never directly."""
    serializer_class = ClearanceStatusEventSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["file"]

    def get_queryset(self):
        return ClearanceStatusEvent.objects.select_related("stage", "changed_by")

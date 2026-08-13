from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.clearance.models import ClearanceFile, ClearanceWorkflowType
from apps.clearance.permissions import CanActOnClearanceFile
from apps.clearance.serializers import ClearanceFileSerializer


class ClearanceFileViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ClearanceFileSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ['file_type', 'clearance_sub_type', 'file_status', 'priority', 'client', 'workflow_type']
    search_fields = ["file_number", "bl_number", "origin", "destination", "description"]

    def get_queryset(self):
        return ClearanceFile.internal.select_related(
            "client", "file_type", "clearance_sub_type", "workflow_type", "current_stage", "assigned_to",
        )

    def get_permissions(self):
        if self.action in ("start_workflow", "advance", "assign", "update_declaration_references"):
            return [IsAuthenticated(), IsTenantMember(), CanActOnClearanceFile()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def start_workflow(self, request, pk=None):
        file = self.get_object()
        workflow_type = ClearanceWorkflowType.internal.filter(pk=request.data.get("workflow_type")).first()
        if not workflow_type:
            return Response({"detail": "Unknown workflow type."}, status=400)
        if not workflow_type.stages.filter(status="active").exists():
            return Response({"detail": "That workflow type has no stages configured yet."}, status=400)
        file.start_workflow(workflow_type, request.user)
        return Response(ClearanceFileSerializer(file).data)

    @action(detail=True, methods=["post"])
    def advance(self, request, pk=None):
        file = self.get_object()
        if not file.current_stage:
            return Response({"detail": "This file has no active workflow to advance."}, status=400)
        file.advance_stage(request.user, notes=request.data.get("notes", ""))
        return Response(ClearanceFileSerializer(file).data)

    @action(detail=True, methods=["post"])
    def assign(self, request, pk=None):
        from apps.accounts.models import Membership
        user_id = request.data.get("user_id")
        m = Membership.objects.filter(tenant=request.tenant, user_id=user_id, status="active").first()
        if not m:
            return Response({"detail": "That user isn't an active member of this workspace."}, status=400)
        file = self.get_object()
        file.assign(m.user)
        return Response(ClearanceFileSerializer(file).data)

    @action(detail=True, methods=["patch"], url_path="declaration-references")
    def update_declaration_references(self, request, pk=None):
        file = self.get_object()
        has_pad = "file_reference_pad" in request.data
        has_tansad = "file_reference_tansad" in request.data
        if not has_pad and not has_tansad:
            return Response({"detail": "Provide file_reference_pad and/or file_reference_tansad."}, status=400)
        file.update_declaration_references(
            file_reference_pad=request.data.get("file_reference_pad") if has_pad else None,
            file_reference_tansad=request.data.get("file_reference_tansad") if has_tansad else None,
        )
        return Response(ClearanceFileSerializer(file).data)

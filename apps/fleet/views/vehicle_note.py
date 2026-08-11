from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fleet.models import VehicleNote
from apps.fleet.serializers import VehicleNoteSerializer


class VehicleNoteViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Every tenant member may create/acknowledge/resolve -- matches
    Thosmamis's own design intent ("visible to anyone with transportation
    module read access"), no MD/HOD gate called for."""

    serializer_class = VehicleNoteSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vehicle", "category", "priority", "resolution_status"]

    def get_queryset(self):
        return VehicleNote.objects.select_related("vehicle", "resolved_by", "created_by")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)

    @action(detail=True, methods=["post"])
    def acknowledge(self, request, pk=None):
        note = self.get_object()
        try:
            note.acknowledge(request.user)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(note).data)

    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        note = self.get_object()
        try:
            note.mark_resolved(request.user, resolution_notes=request.data.get("resolution_notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(note).data)

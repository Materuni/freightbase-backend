from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.clearance.models import FileTransfer
from apps.clearance.serializers.file_transfer import FileTransferSerializer
from apps.clearance.services.transfer_service import TransferService
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember


class FileTransferViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = FileTransferSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["file"]

    def get_queryset(self):
        return FileTransfer.objects.select_related(
            "file", "from_user", "to_user", "from_department", "to_department",
        )

    @action(detail=True, methods=["post"])
    def accept(self, request, pk=None):
        transfer = self.get_object()
        if transfer.to_user_id != request.user.id:
            return Response({"detail": "Only the assigned recipient can accept this transfer."}, status=403)
        try:
            TransferService.accept_transfer(transfer, request.user, request.tenant)
            transfer.refresh_from_db()
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(FileTransferSerializer(transfer).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        transfer = self.get_object()
        if transfer.to_user_id != request.user.id:
            return Response({"detail": "Only the assigned recipient can reject this transfer."}, status=403)
        reason = request.data.get("rejection_reason") or request.data.get("reason") or ""
        if not reason.strip():
            return Response({"detail": "rejection_reason is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            new_transfer = TransferService.reject_transfer(transfer, request.user, reason.strip(), request.tenant)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(FileTransferSerializer(new_transfer).data, status=status.HTTP_201_CREATED)

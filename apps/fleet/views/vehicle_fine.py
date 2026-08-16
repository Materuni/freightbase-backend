from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.fleet.models import VehicleFine
from apps.fleet.serializers import VehicleFineSerializer


class VehicleFineViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = VehicleFineSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vehicle", "fine_status", "payment_status"]

    def get_queryset(self):
        return VehicleFine.internal.select_related("vehicle", "trip", "branch")

    def get_permissions(self):
        if self.action == "pay":
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        from apps.branches.models import Branch

        fine = self.get_object()
        branch = Branch.internal.filter(pk=request.data.get("branch")).first()
        if not branch:
            return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            fine.process_payment(processed_by=request.user, branch=branch, notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(fine).data)

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.fleet.models import VehicleFine
from apps.fleet.serializers import VehicleFineSerializer
from apps.branches.exceptions import InsufficientBalance


class VehicleFineViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = VehicleFineSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["vehicle", "fine_status", "payment_status"]

    def get_queryset(self):
        return VehicleFine.internal.select_related("vehicle", "trip", "branch")

    def get_permissions(self):
        if self.action in ("pay", "cancel_payment"):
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
            fine.process_payment(processed_by=request.user, branch=branch, notes=request.data.get("notes", ""),
                                 idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"))
        except (ValueError, InsufficientBalance) as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(fine).data)

    @action(detail=True, methods=["post"], url_path="cancel-payment")
    def cancel_payment(self, request, pk=None):
        """Reverse this payout (a reason is required); the branch gets cash/mobile money back."""
        obj = self.get_object()
        try:
            obj.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except (ValueError, InsufficientBalance) as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(obj).data)

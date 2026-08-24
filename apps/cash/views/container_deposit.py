from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django_filters.rest_framework import DjangoFilterBackend
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.cash.models import ContainerDeposit
from apps.cash.serializers import ContainerDepositSerializer, ContainerDepositStatusHistorySerializer


class ContainerDepositViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = ContainerDepositSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["shipping_line", "deposit_status"]
    search_fields = ["shipping_line__name"]

    def get_queryset(self):
        return ContainerDeposit.internal.select_related("shipping_line", "cash_request")

    @action(detail=True, methods=["post"], url_path="set-status")
    def set_status(self, request, pk=None):
        """The generic transition (pending -> paid -> cleared, or anything
        else that isn't refund/rollover, which have their own actions
        because they need extra data)."""
        deposit = self.get_object()
        new_status = request.data.get("status")
        if not new_status:
            return Response({"detail": "status is required."}, status=400)
        try:
            deposit.set_status(new_status, changed_by=request.user, notes=request.data.get("notes", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(ContainerDepositSerializer(deposit).data)

    @action(detail=True, methods=["post"])
    def refund(self, request, pk=None):
        deposit = self.get_object()
        deposit.mark_refunded(changed_by=request.user, notes=request.data.get("notes", ""))
        return Response(ContainerDepositSerializer(deposit).data)

    @action(detail=True, methods=["post"])
    def rollover(self, request, pk=None):
        deposit = self.get_object()
        clearance_file_id = request.data.get("clearance_file")
        if not clearance_file_id:
            return Response({"detail": "clearance_file is required."}, status=400)

        from apps.clearance.models import ClearanceFile
        clearance_file = ClearanceFile.objects.filter(pk=clearance_file_id).first()
        if not clearance_file:
            return Response({"detail": "Clearance file not found."}, status=404)

        deposit.roll_over(clearance_file=clearance_file, changed_by=request.user, reason=request.data.get("reason", ""))
        return Response(ContainerDepositSerializer(deposit).data)

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        deposit = self.get_object()
        qs = deposit.status_history.select_related("changed_by")
        return Response(ContainerDepositStatusHistorySerializer(qs, many=True).data)

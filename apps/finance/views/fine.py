from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import Fine
from apps.finance.permissions import is_accountant, is_management
from apps.finance.serializers import FineSerializer


class FineViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Create/update/status-change restricted to Finance or Management --
    matches Thosmamis's FineCreateView/FineUpdateView/FineStatusUpdateView
    gates exactly (`user.is_superuser or user.is_md() or user.is_finance()`,
    fine_views.py:55-135). No `pay` action -- fines are paid exclusively
    via salary deductions, see the Fine model's docstring."""

    serializer_class = FineSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["employee", "payment_status", "deduction_status"]

    def get_queryset(self):
        return Fine.internal.select_related("employee")

    def _check_finance_or_management(self, request):
        if not (is_accountant(request) or is_management(request)):
            self.permission_denied(request, message="Only Finance or Management can manage fines.")

    def perform_create(self, serializer):
        self._check_finance_or_management(self.request)
        serializer.save()

    def perform_update(self, serializer):
        self._check_finance_or_management(self.request)
        if serializer.instance.payment_status == "paid":
            self.permission_denied(self.request, message="Paid fines cannot be edited.")
        serializer.save()

    @action(detail=True, methods=["post"], url_path="deduction-status")
    def deduction_status(self, request, pk=None):
        self._check_finance_or_management(request)
        fine = self.get_object()
        new_status = request.data.get("deduction_status")
        if new_status not in dict(Fine.DEDUCTION_STATUS):
            return Response({"detail": "Invalid deduction_status."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            fine.set_deduction_status(new_status)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(fine).data)

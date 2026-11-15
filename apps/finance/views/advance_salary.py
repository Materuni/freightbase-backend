from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsFinance, IsTenantMember
from apps.finance.models import AdvanceSalaryRequest
from apps.finance.permissions import is_management
from apps.finance.serializers import AdvanceSalaryRequestSerializer
from apps.branches.exceptions import InsufficientBalance


class AdvanceSalaryRequestViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = AdvanceSalaryRequestSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["employee", "approval_status", "payment_status"]

    def get_queryset(self):
        return AdvanceSalaryRequest.internal.select_related("employee", "approved_by", "branch")

    def get_permissions(self):
        if self.action in ("mark_paid", "cancel_payment"):
            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    def _check_management(self, request):
        if not is_management(request):
            self.permission_denied(request, message="Only Management can approve advance requests.")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        self._check_management(request)
        advance = self.get_object()
        try:
            advance.approve(approved_by=request.user, comment=request.data.get("comment", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(advance).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        self._check_management(request)
        advance = self.get_object()
        reason = request.data.get("reason", request.data.get("comment", ""))
        try:
            advance.reject(rejected_by=request.user, reason=reason)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(advance).data)

    @action(detail=True, methods=["post"], url_path="mark-paid")
    def mark_paid(self, request, pk=None):
        from apps.branches.models import Branch

        advance = self.get_object()
        branch = Branch.internal.filter(pk=request.data.get("branch")).first() if request.data.get("branch") else None
        try:
            advance.mark_as_paid(paid_by=request.user, branch=branch,
                                 payment_method=request.data.get("payment_method"),
                                 idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"))
        except (ValueError, InsufficientBalance) as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(advance).data)

    @action(detail=True, methods=["post"], url_path="cancel-payment")
    def cancel_payment(self, request, pk=None):
        """Reverse this payout (a reason is required); the branch gets cash/mobile money back."""
        obj = self.get_object()
        try:
            obj.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except (ValueError, InsufficientBalance) as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(obj).data)

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import Loan
from apps.finance.permissions import is_accountant, is_guarantor, is_hod, is_management
from apps.finance.serializers import LoanSerializer
from apps.branches.exceptions import InsufficientBalance

_LEVEL_GATES = {
    "guarantor": lambda request, loan: is_guarantor(request, loan),
    "hod": lambda request, loan: is_hod(request),
    "accountant": lambda request, loan: is_accountant(request),
    "management": lambda request, loan: is_management(request),
}


class LoanViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = LoanSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["employee", "guarantor", "final_approval_status", "payment_status"]

    def get_queryset(self):
        return Loan.internal.select_related("employee", "guarantor", "hod_approved_by", "accountant_approved_by", "management_approved_by", "branch")

    def get_permissions(self):
        if self.action in ("pay", "cancel_payment"):
            from apps.core.permissions import IsFinance

            return [IsAuthenticated(), IsTenantMember(), IsFinance()]
        return super().get_permissions()

    def perform_update(self, serializer):
        loan = serializer.instance
        if loan.employee_id != self.request.user.id:
            raise PermissionDenied("Only the borrower can edit their loan request.")
        if any(
            status != "pending"
            for status in (
                loan.guarantor_approval_status,
                loan.hod_approval_status,
                loan.accountant_approval_status,
                loan.final_approval_status,
            )
        ):
            raise ValidationError("Cannot edit after approval has started.")
        serializer.save()

    @action(detail=False, methods=["get"])
    def mine(self, request):
        """The requesting user's own loans as borrower -- matches
        Thosmamis's `MyLoansView` (loan_views.py:57-65)."""
        loans = self.get_queryset().filter(employee=request.user)
        return Response(self.get_serializer(loans, many=True).data)

    @action(detail=False, methods=["get"], url_path="as-guarantor")
    def as_guarantor(self, request):
        """Loans where the requesting user is named as guarantor --
        matches Thosmamis's `GuarantorLoansView` (loan_views.py:68-85)."""
        loans = self.get_queryset().filter(guarantor=request.user)
        return Response(self.get_serializer(loans, many=True).data)

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """Approve/reject at a specific stage. Body: {"level": "guarantor"
        | "hod" | "accountant" | "management", "action": "approve" |
        "reject", "comment": "..."}. Which permission gate applies depends
        on the requested level -- checked here, inline, rather than via
        static permission_classes, since DRF's declarative permissions
        can't see the request body before dispatch."""
        loan = self.get_object()
        level = request.data.get("level")
        gate = _LEVEL_GATES.get(level)
        if gate is None:
            return Response({"detail": "level must be one of: guarantor, hod, accountant, management."}, status=http_status.HTTP_400_BAD_REQUEST)
        if not gate(request, loan):
            return Response({"detail": f"You are not authorized to approve at the {level} level."}, status=http_status.HTTP_403_FORBIDDEN)

        try:
            loan.approve_at_level(
                level=level, action=request.data.get("action", "approve"),
                user=request.user, comment=request.data.get("comment", ""),
            )
        except PermissionError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_403_FORBIDDEN)
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(loan).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        from apps.branches.models import Branch

        loan = self.get_object()
        branch = Branch.internal.filter(pk=request.data.get("branch")).first()
        if not branch:
            return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            loan.process_payment(
                processed_by=request.user, branch=branch,
                payment_method=request.data.get("payment_method", "cash"),
                idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"),
                reference_number=request.data.get("reference_number", ""),
                notes=request.data.get("notes", ""),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(loan).data)

    @action(detail=True, methods=["post"], url_path="cancel-payment")
    def cancel_payment(self, request, pk=None):
        """Reverse this payout (a reason is required); the branch gets cash/mobile money back."""
        obj = self.get_object()
        try:
            obj.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except (ValueError, InsufficientBalance) as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(obj).data)

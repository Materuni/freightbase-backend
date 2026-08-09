from decimal import Decimal, InvalidOperation

from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.branches.exceptions import InsufficientBalance
from apps.branches.models import Branch
from apps.cash.models import CashRequest
from apps.cash.permissions import can_process_payment
from apps.cash.serializers import CashRequestSerializer


def _is_admin(request):
    from apps.accounts.models import Membership
    return Membership.objects.filter(
        user=request.user, tenant=request.tenant, role__in=["owner", "admin"], status="active"
    ).exists()


class CashRequestViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = CashRequestSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_fields = ["approval_status", "payment_status", "category", "trip", "clearance_file"]
    search_fields = ["request_number", "description"]

    def get_queryset(self):
        return CashRequest.internal.select_related("category", "service_provider", "requested_by")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can approve cash requests."}, status=403)
        cr = self.get_object()
        amount = request.data.get("amount_approved")
        cr.approve(request.user, amount=amount, notes=request.data.get("notes", ""))
        return Response(CashRequestSerializer(cr).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can reject cash requests."}, status=403)
        cr = self.get_object()
        cr.reject(request.user, notes=request.data.get("notes", ""))
        return Response(CashRequestSerializer(cr).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """Validate the named branch's balance and debit it — the module's
        actual core function (see docs/gap-closure/modules/08-cash-management/prd.md
        §1). The branch is named explicitly in the request, not auto-picked
        (see CashRequest.branch's docstring for why)."""
        cr = self.get_object()

        if not can_process_payment(request, cr):
            return Response({"detail": "You do not have permission to process this payment."}, status=403)

        branch_id = request.data.get("branch")
        if not branch_id:
            return Response({"detail": "branch is required."}, status=400)
        branch = Branch.objects.filter(pk=branch_id).first()
        if not branch:
            return Response({"detail": "Branch not found."}, status=404)
        if not getattr(request.user, "is_platform_admin", False) and not request.user.can_operate_in_branch(branch):
            return Response({"detail": "You are not authorized to operate in this branch."}, status=403)

        payment_method = request.data.get("payment_method") or cr.preferred_payment_method
        if payment_method not in dict(CashRequest.PAYMENT_METHOD):
            return Response({"detail": "Invalid payment_method."}, status=400)

        try:
            amount = request.data.get("amount")
            amount = Decimal(str(amount)) if amount not in (None, "") else None
            charges = request.data.get("transaction_charges")
            charges = Decimal(str(charges)) if charges not in (None, "") else None
        except InvalidOperation:
            return Response({"detail": "amount/transaction_charges must be valid numbers."}, status=400)

        remaining = cr.amount_approved - cr.amount_paid

        try:
            cr.process_payment(
                processed_by=request.user, branch=branch, payment_method=payment_method,
                amount=amount, transaction_charges=charges, notes=request.data.get("notes", ""),
            )
        except InsufficientBalance as e:
            max_payable = max(e.available - (charges or Decimal("0.00")), Decimal("0.00"))
            max_payable = min(max_payable, remaining)
            return Response(
                {
                    "detail": str(e),
                    "error_code": "INSUFFICIENT_FUNDS",
                    "available_amount": str(e.available),
                    "max_payable_amount": str(max_payable),
                },
                status=400,
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        return Response(CashRequestSerializer(cr).data)

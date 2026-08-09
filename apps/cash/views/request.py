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
from apps.cash.models import CashRequest, CashSystemConfiguration
from apps.cash.permissions import can_process_payment, can_approve_at_level, is_eligible_approver
from apps.cash.serializers import CashRequestSerializer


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
        """Decide the request's current pending level. Level-aware: a
        two-level config needs this called once per level, in order — this
        replaces the old flat owner/admin-only gate entirely (design.md §1)."""
        cr = self.get_object()
        level = cr.next_required_level()
        if level is None:
            return Response({"detail": "This request is not pending approval."}, status=400)

        config = CashSystemConfiguration.get_or_create_default()
        if not can_approve_at_level(request, config, level):
            return Response({"detail": f"You are not eligible to approve at level {level}."}, status=403)

        amount = request.data.get("amount_approved")
        cr.record_approval_decision(
            level=level, decided_by=request.user, status="approved",
            approved_amount=amount, notes=request.data.get("notes", ""),
        )
        return Response(CashRequestSerializer(cr).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """Reject at the current pending level — halts the chain immediately,
        regardless of how many levels remained (design.md §3)."""
        cr = self.get_object()
        level = cr.next_required_level()
        if level is None:
            return Response({"detail": "This request is not pending approval."}, status=400)

        config = CashSystemConfiguration.get_or_create_default()
        if not can_approve_at_level(request, config, level):
            return Response({"detail": f"You are not eligible to reject at level {level}."}, status=403)

        cr.record_approval_decision(level=level, decided_by=request.user, status="rejected", notes=request.data.get("notes", ""))
        return Response(CashRequestSerializer(cr).data)

    @action(detail=False, methods=["get"], url_path="by-approver")
    def by_approver(self, request):
        """The current user's pending approval queue: every request whose
        next required level this user is eligible to decide."""
        config = CashSystemConfiguration.get_or_create_default()
        if not is_eligible_approver(request, config):
            return Response([])

        pending = self.get_queryset().filter(approval_status="pending")
        queue = [cr for cr in pending if can_approve_at_level(request, config, cr.next_required_level())]
        return Response(CashRequestSerializer(queue, many=True).data)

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

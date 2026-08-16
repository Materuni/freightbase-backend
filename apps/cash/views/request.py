from decimal import Decimal, InvalidOperation

from django.db.models import Count, Sum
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
from apps.cash.models import BulkPaymentBatch, CashRequest, CashSystemConfiguration
from apps.cash.permissions import can_process_payment, can_approve_at_level, is_eligible_approver
from apps.cash.serializers import BulkPaymentBatchSerializer, BulkPaymentSerializer, CashRequestSerializer


def _resolve_authorized_branch(request, branch_id):
    """Shared by pay/bulk_pay: look up `branch_id` and confirm the acting
    user may operate in it. Returns (branch, error_response) — exactly one
    of the two is non-None."""
    if not branch_id:
        return None, Response({"detail": "branch is required."}, status=400)
    branch = Branch.objects.filter(pk=branch_id).first()
    if not branch:
        return None, Response({"detail": "Branch not found."}, status=404)
    if not getattr(request.user, "is_platform_admin", False) and not request.user.can_operate_in_branch(branch):
        return None, Response({"detail": "You are not authorized to operate in this branch."}, status=403)
    return branch, None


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

        branch, error = _resolve_authorized_branch(request, request.data.get("branch"))
        if error:
            return error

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

    @action(detail=True, methods=["get"], url_path="validate-payment")
    def validate_payment(self, request, pk=None):
        """Advisory pre-check, no mutation: would a payment with these
        params succeed right now. Mirrors Thosmamis's real, working
        CashRequestPaymentValidationView — genuine reference code, unlike
        the bulk-pay path (see memory.md). Still advisory only: the actual
        enforcement is the locked check inside process_payment() at
        payment time, which this can't replace (the balance can change
        between this GET and the real POST)."""
        cr = self.get_object()

        if not can_process_payment(request, cr):
            return Response({"can_process": False, "reason": "You do not have permission to process this payment.", "error_code": "PERMISSION_DENIED"})
        if cr.approval_status != "approved":
            return Response({"can_process": False, "reason": "Request must be approved before payment.", "error_code": "NOT_APPROVED"})

        remaining = cr.amount_approved - cr.amount_paid
        if remaining <= 0:
            return Response({"can_process": False, "reason": "No remaining balance to pay on this request.", "error_code": "ALREADY_PAID"})

        branch = None
        branch_id = request.query_params.get("branch")
        if branch_id:
            branch, error = _resolve_authorized_branch(request, branch_id)
            if error:
                return Response({"can_process": False, "reason": "Branch not found or not authorized.", "error_code": "BRANCH_NOT_AUTHORIZED"})

        payment_method = request.query_params.get("payment_method") or cr.preferred_payment_method

        def _parse(value, default):
            try:
                return Decimal(value) if value not in (None, "") else default
            except InvalidOperation:
                return default

        pay_amount = min(_parse(request.query_params.get("amount"), remaining), remaining)
        charges = _parse(request.query_params.get("transaction_charges"), Decimal("0.00"))
        debits_branch_cash = payment_method in ("cash", "mobile")
        required = pay_amount + charges if debits_branch_cash else pay_amount

        payload = {
            "can_process": True,
            "reason": "Payment can be processed." if debits_branch_cash else "Bank/cheque payment — not debited from branch balance.",
            "remaining_balance": str(remaining), "amount_paid": str(cr.amount_paid), "approved_total": str(cr.amount_approved),
            "required_amount": str(required), "payment_method_evaluated": payment_method,
            "skips_branch_balance_check": not debits_branch_cash,
        }
        if debits_branch_cash and branch:
            available = branch.get_balance_by_currency(cr.currency)
            payload["available_balance"] = str(available)
            if available < required:
                max_payable = max(min(available - charges, remaining), Decimal("0.00"))
                payload.update({
                    "can_process": False, "can_process_partial": max_payable > 0,
                    "reason": f"Insufficient funds. Required: {cr.currency} {required}, Available: {cr.currency} {available}",
                    "error_code": "INSUFFICIENT_FUNDS", "max_payable_amount": str(max_payable),
                })
        elif debits_branch_cash and not branch:
            payload.update({"can_process": None, "reason": "Name a branch (?branch=<id>) to check its balance."})
        return Response(payload)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Reverse this request's payment, crediting the branch back.

        Matches the real Thosmamis `CashRequestCancelView` (reverses an
        *already-paid* request, gated the same as paying) — design.md
        originally described this endpoint as "cancel a request not yet
        paid," owner/admin-gated, which doesn't match the live code it was
        supposedly ported from; corrected 2026-08-09, see memory.md."""
        cr = self.get_object()
        if not can_process_payment(request, cr):
            return Response({"detail": "You do not have permission to cancel this payment."}, status=403)
        try:
            cr.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(CashRequestSerializer(cr).data)

    @action(detail=True, methods=["post"])
    def withdraw(self, request, pk=None):
        """Creator-only: cancel a not-yet-approved request."""
        cr = self.get_object()
        try:
            cr.withdraw_request(withdrawn_by=request.user, reason=request.data.get("reason", ""))
        except PermissionError as e:
            return Response({"detail": str(e)}, status=403)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(CashRequestSerializer(cr).data)

    @action(detail=False, methods=["post"], url_path="bulk-pay")
    def bulk_pay(self, request):
        """Pay several approved requests from one branch, atomically —
        genuinely debits each request's principal (Thosmamis's own bulk-pay
        never does; see memory.md's 2026-08-09 finding)."""
        serializer = BulkPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        branch, error = _resolve_authorized_branch(request, str(data["branch"]))
        if error:
            return error

        cash_requests = list(data["cash_requests"])
        for cr in cash_requests:
            if not can_process_payment(request, cr):
                return Response({"detail": f"You do not have permission to pay {cr.request_number}."}, status=403)

        try:
            batch = BulkPaymentBatch.pay(
                cash_requests=cash_requests, branch=branch, processed_by=request.user,
                payment_method=data["payment_method"], total_charges=data.get("total_charges"),
                reference_number=data["reference_number"], notes=data["notes"],
            )
        except InsufficientBalance as e:
            return Response({
                "detail": str(e), "error_code": "INSUFFICIENT_FUNDS",
                "available_amount": str(e.available) if e.available is not None else None,
            }, status=400)
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)

        return Response(
            {"batch": BulkPaymentBatchSerializer(batch).data, "cash_requests": CashRequestSerializer(cash_requests, many=True).data},
            status=201,
        )

    @action(detail=False, methods=["get"])
    def stats(self, request):
        """Aggregate stats — adapted to Freightbase's four classification
        flags (Phase 0), not Thosmamis's single `request_type` field (which
        has no Freightbase equivalent); see memory.md."""
        qs = self.get_queryset()
        overall = qs.aggregate(total_requests=Count("id"), total_amount=Sum("amount_requested"))
        by_payment_status = list(qs.values("payment_status").annotate(count=Count("id"), total_amount=Sum("amount_requested")))
        by_approval_status = list(qs.values("approval_status").annotate(count=Count("id"), total_amount=Sum("amount_requested")))
        by_classification = {
            "office": qs.filter(is_office_request=True).count(),
            "file": qs.filter(is_file_request=True).count(),
            "transportation": qs.filter(is_transportation_request=True).count(),
            "iou": qs.filter(is_iou_request=True).count(),
        }
        by_user = list(
            qs.values("requested_by__email")
            .annotate(count=Count("id"), total_amount=Sum("amount_requested"))
            .order_by("-count")[:10]
        )
        return Response({
            "overall": overall,
            "by_payment_status": by_payment_status,
            "by_approval_status": by_approval_status,
            "by_classification": by_classification,
            "by_user": by_user,
        })

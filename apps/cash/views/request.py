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
from apps.cash.filters import CashRequestFilter
from apps.cash.models import BulkPaymentBatch, CashRequest, CashSystemConfiguration
from apps.cash.permissions import (
    can_process_payment, can_approve_at_level, can_reject_after_approval, is_eligible_approver,
)
from apps.cash.serializers import BulkPaymentBatchSerializer, BulkPaymentSerializer, CashRequestSerializer


def _payer_branch(request):
    """Paying branch is the processor's primary accessible branch — cashiers
    and finance HOD never pick one (Thosmamis get_primary_branch)."""
    branch = request.user.get_primary_branch()
    if not branch:
        return None, Response(
            {
                "detail": "You must be assigned to a branch to process payments.",
                "error_code": "NO_BRANCH_ASSIGNED",
            },
            status=400,
        )
    return branch, None


def _request_payload(request, cr):
    return CashRequestSerializer(cr, context={"request": request}).data


class CashRequestViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = CashRequestSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend, SearchFilter]
    filterset_class = CashRequestFilter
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
        return Response(_request_payload(request, cr))

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """Reject at the current pending level, or after full approval if
        nothing has been paid yet (Thosmamis reject-after-approve)."""
        cr = self.get_object()
        config = CashSystemConfiguration.get_or_create_default()
        if cr.approval_status == "approved":
            # Last-level approver (typically Head of Finance), not every HOD.
            if not can_approve_at_level(request, config, cr.required_approval_levels):
                return Response({"detail": "You are not eligible to reject this request."}, status=403)
            try:
                cr.reject(request.user, notes=request.data.get("notes", ""))
            except ValueError as e:
                return Response({"detail": str(e)}, status=400)
            return Response(_request_payload(request, cr))

        level = cr.next_required_level()
        if level is None:
            return Response({"detail": "This request is not pending approval."}, status=400)

        if not can_approve_at_level(request, config, level):
            return Response({"detail": f"You are not eligible to reject at level {level}."}, status=403)

        cr.record_approval_decision(level=level, decided_by=request.user, status="rejected", notes=request.data.get("notes", ""))
        return Response(_request_payload(request, cr))

    @action(detail=False, methods=["get"], url_path="by-approver")
    def by_approver(self, request):
        """The current user's pending approval queue: every request whose
        next required level this user is eligible to decide."""
        config = CashSystemConfiguration.get_or_create_default()
        if not is_eligible_approver(request, config):
            return Response([])

        pending = self.get_queryset().filter(approval_status="pending")
        queue = [cr for cr in pending if can_approve_at_level(request, config, cr.next_required_level())]
        return Response(CashRequestSerializer(queue, many=True, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """Debit the processor's assigned branch — Thosmamis cashiers and
        finance HOD never name a branch; it is auto-resolved via
        User.get_primary_branch()."""
        cr = self.get_object()

        if not can_process_payment(request, cr):
            return Response({"detail": "You do not have permission to process this payment."}, status=403)

        branch, error = _payer_branch(request)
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
                idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"),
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

        return Response(_request_payload(request, cr))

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

        branch, error = _payer_branch(request)
        if error:
            return Response({
                "can_process": False,
                "reason": "You must be assigned to a branch to process payments.",
                "error_code": "NO_BRANCH_ASSIGNED",
            })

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
            "branch_id": str(branch.id),
            "branch_name": branch.name,
        }
        if debits_branch_cash:
            available = branch.get_balance_by_currency(cr.currency)
            payload["available_balance"] = str(available)
            if available < required:
                max_payable = max(min(available - charges, remaining), Decimal("0.00"))
                payload.update({
                    "can_process": False, "can_process_partial": max_payable > 0,
                    "reason": f"Insufficient funds. Required: {cr.currency} {required}, Available: {cr.currency} {available}",
                    "error_code": "INSUFFICIENT_FUNDS", "max_payable_amount": str(max_payable),
                })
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
            txn_id = request.data.get("transaction_id")
            if txn_id:
                cr.cancel_single_payment(
                    transaction_id=txn_id, cancelled_by=request.user, reason=request.data.get("reason", ""),
                )
            else:
                cr.cancel_payment(cancelled_by=request.user, reason=request.data.get("reason", ""))
        except ValueError as e:
            return Response({"detail": str(e)}, status=400)
        return Response(_request_payload(request, cr))

    @action(detail=True, methods=["get"])
    def payments(self, request, pk=None):
        """List disbursement tranches for this request (for per-payment cancel)."""
        cr = self.get_object()
        rows = []
        for t in cr.payment_transactions():
            principal = t.principal_amount if t.principal_amount is not None else t.amount
            fee = t.fee_amount if t.fee_amount is not None else Decimal("0.00")
            rows.append({
                "id": str(t.id),
                "amount": str(principal),
                "charges": str(fee),
                "currency": t.currency,
                "transaction_type": t.transaction_type,
                "is_reversed": t.reversed_by_id is not None,
                "created_at": t.created_at,
                "description": t.description,
                "branch_name": t.branch.name if t.branch_id else None,
                # How it went out and who paid it, for the request page's payment rows.
                "payment_method": t.payment_method,
                "paid_by": (t.created_by.get_full_name() or t.created_by.email) if t.created_by_id else None,
            })
        return Response(rows)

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
        return Response(_request_payload(request, cr))

    @action(detail=False, methods=["post"], url_path="bulk-pay")
    def bulk_pay(self, request):
        """Pay several approved requests from one branch, atomically —
        genuinely debits each request's principal (Thosmamis's own bulk-pay
        never does; see memory.md's 2026-08-09 finding)."""
        serializer = BulkPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        cash_requests = list(data["cash_requests"])
        for cr in cash_requests:
            if not can_process_payment(request, cr):
                return Response({"detail": f"You do not have permission to pay {cr.request_number}."}, status=403)

        branch, error = _payer_branch(request)
        if error:
            return error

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

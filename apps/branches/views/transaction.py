from django.db import transaction as db_transaction
from rest_framework import mixins, status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember, IsHeadOfFinance
from apps.branches.exceptions import InsufficientBalance
from apps.branches.models import Branch, BranchTransaction
from apps.branches.serializers import (
    BranchTransactionApprovalSerializer, BranchTransactionDetailSerializer, BranchTransactionSerializer,
)


class BranchTransactionViewSet(TenantScopedMixin, mixins.RetrieveModelMixin, mixins.ListModelMixin, viewsets.GenericViewSet):
    """Read + approve/reject only — creation happens via
    BranchViewSet.deposits/transfers, never directly against this resource."""

    serializer_class = BranchTransactionSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return BranchTransaction.objects.select_related("branch", "destination_branch", "created_by", "decided_by", "reverses")

    def get_serializer_class(self):
        if self.action == "retrieve":
            return BranchTransactionDetailSerializer
        return BranchTransactionSerializer

    def get_permissions(self):
        if self.action in ("approve", "reject"):
            return [IsAuthenticated(), IsTenantMember(), IsHeadOfFinance()]
        return super().get_permissions()

    @action(detail=False, methods=["get"], url_path="balance-check")
    def balance_check(self, request):
        """Per branch and currency: opening + in − out = expected balance, the
        stored balance, the difference, and any breaks in the ledger (Thosmamis
        BranchBalanceCheck). Owner/Admin and Head of Finance only: it shows
        every branch's balance. ?branch=<id>&currency=TZS|USD|ZMW narrow it."""
        from apps.accounts.models import Membership
        from apps.branches.services.balance_check import build_balance_check, serialize

        m = Membership.objects.filter(user=request.user, tenant=request.tenant, status="active").first()
        allowed = getattr(request.user, "is_platform_admin", False) or bool(
            m and (m.role in ("owner", "admin") or m.archetype == "finance"))
        if not allowed:
            return Response({"detail": "Only owners, admins and the Head of Finance can see the balance check."}, status=403)
        branches = Branch.objects.all()
        if request.query_params.get("branch"):
            branches = branches.filter(pk=request.query_params["branch"])
        results = build_balance_check(branches, request.query_params.get("currency") or None)
        return Response({"results": serialize(results)})

    @staticmethod
    def _lock_pending(pk):
        # No select_related: FOR UPDATE can't lock the nullable side of a join.
        return BranchTransaction.objects.select_for_update().filter(
            pk=pk, status="Pending", transaction_type__in=BranchTransaction.APPROVABLE_TYPES,
        ).first()

    def _pending_or_404(self, pk):
        return BranchTransaction.objects.select_related("branch", "destination_branch").filter(
            pk=pk, status="Pending", transaction_type__in=BranchTransaction.APPROVABLE_TYPES,
        ).first()

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        serializer = BranchTransactionApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["reason"]

        txn = self._pending_or_404(pk)
        if txn is None:
            return Response({"detail": "Pending branch transaction not found."}, status=http_status.HTTP_404_NOT_FOUND)

        with db_transaction.atomic():
            # Re-read under a row lock: a second approve (double click, two
            # tabs) waits here, then finds it already decided -- it must not
            # credit the branch a second time.
            txn = self._lock_pending(txn.pk)
            if txn is None:
                return Response({"detail": "This transaction has already been decided."}, status=http_status.HTTP_409_CONFLICT)
            if txn.transaction_type in BranchTransaction.ADJUSTMENT_TYPES:
                # A balance correction: the balance moves only now, on approval.
                branch = Branch.objects.select_for_update().get(pk=txn.branch_id)
                before = branch.get_balance_by_currency(txn.currency)
                up = txn.transaction_type == "adjustment_in"
                try:
                    branch.update_balance(txn.currency, txn.amount, operation="add" if up else "subtract")
                except InsufficientBalance:
                    return Response({"detail": f"{branch.name} holds only {txn.currency} {before:,.2f}."},
                                    status=http_status.HTTP_400_BAD_REQUEST)
                txn.balance_before = before
                txn.balance_after = branch.get_balance_by_currency(txn.currency)
                self._mark_approved(txn, reason, request.user)
                txn.save(update_fields=[
                    "balance_before", "balance_after", "previous_status", "current_status",
                    "status", "description", "decided_by", "updated_at",
                ])
            elif txn.transaction_type == "deposit":
                branch = Branch.objects.select_for_update().get(pk=txn.branch_id)
                before = branch.get_balance_by_currency(txn.currency)
                branch.update_balance(txn.currency, txn.amount, operation="add")
                after = branch.get_balance_by_currency(txn.currency)

                txn.balance_before = before
                txn.balance_after = after
                self._mark_approved(txn, reason, request.user)
                txn.save(update_fields=[
                    "balance_before", "balance_after", "previous_status", "current_status",
                    "status", "description", "decided_by", "updated_at",
                ])
            else:
                destination = txn.destination_branch
                if destination is None or not destination.is_active:
                    return Response(
                        {"detail": "Destination branch for this transfer is missing or inactive."},
                        status=http_status.HTTP_400_BAD_REQUEST,
                    )

                # Lock both branches, in a fixed order (ascending pk), so two
                # concurrent transfers can never deadlock by locking the same
                # pair in opposite order. Locking the destination too (not
                # just the source) closes a lost-update race present in
                # Thosmamis's own approval view, which only locks the source
                # and writes the destination's balance via a plain read-then-
                # write — two transfers landing on the same destination at
                # once could otherwise drop one of the credits.
                lock_ids = sorted([str(txn.branch_id), str(destination.id)])
                locked = {str(b.id): b for b in Branch.objects.select_for_update().filter(id__in=lock_ids)}
                source = locked[str(txn.branch_id)]
                destination = locked[str(destination.id)]

                source_before = source.get_balance_by_currency(txn.currency)
                dest_before = destination.get_balance_by_currency(txn.currency)

                try:
                    source.update_balance(txn.currency, txn.amount, operation="subtract")
                except InsufficientBalance:
                    return Response({"detail": "Insufficient balance."}, status=http_status.HTTP_400_BAD_REQUEST)
                destination.update_balance(txn.currency, txn.amount, operation="add")

                source_after = source.get_balance_by_currency(txn.currency)
                dest_after = destination.get_balance_by_currency(txn.currency)

                txn.balance_before = source_before
                txn.balance_after = source_after
                self._mark_approved(txn, reason, request.user)
                txn.save(update_fields=[
                    "balance_before", "balance_after", "previous_status", "current_status",
                    "status", "description", "decided_by", "updated_at",
                ])

                BranchTransaction.objects.create(
                    branch=destination,
                    transaction_type="transfer_in",
                    currency=txn.currency,
                    amount=txn.amount,
                    payment_method=txn.payment_method,
                    balance_before=dest_before,
                    balance_after=dest_after,
                    status="Active",
                    current_status="Approved",
                    description=f"Approved transfer from {source.name} ({source.branch_code}).",
                    created_by=txn.created_by,
                    decided_by=request.user,
                )

        return Response(BranchTransactionSerializer(txn).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        serializer = BranchTransactionApprovalSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["reason"]

        txn = self._pending_or_404(pk)
        if txn is None:
            return Response({"detail": "Pending branch transaction not found."}, status=http_status.HTTP_404_NOT_FOUND)

        with db_transaction.atomic():
            txn = self._lock_pending(txn.pk)
            if txn is None:
                return Response({"detail": "This transaction has already been decided."}, status=http_status.HTTP_409_CONFLICT)
            txn.previous_status = txn.current_status
            txn.current_status = "Rejected"
            txn.status = "Canceled"
            if reason:
                txn.description = f"{txn.description}\nRejected reason: {reason}".strip()
            txn.decided_by = request.user
            txn.save(update_fields=["previous_status", "current_status", "status", "description", "decided_by", "updated_at"])
        return Response(BranchTransactionSerializer(txn).data)

    @staticmethod
    def _mark_approved(txn, reason, user):
        txn.previous_status = txn.current_status
        txn.current_status = "Approved"
        txn.status = "Active"
        if reason:
            txn.description = f"{txn.description}\nApproval note: {reason}".strip()
        txn.decided_by = user

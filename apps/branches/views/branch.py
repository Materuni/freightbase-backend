import csv

from django.http import HttpResponse
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember, IsOwnerOrHOD
from apps.branches.models import Branch, BranchTransaction
from apps.branches.permissions import can_request_branch_transaction, can_view_all_branch_balances
from apps.branches.serializers import (
    BranchSerializer, BranchDepositSerializer, BranchTransferSerializer, BranchTransactionSerializer,
)


class BranchViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Branch CRUD is tenant-isolated for free: `apps.branches` is a
    TENANT_APPS entry, so the DB connection is already switched to this
    tenant's private schema before `get_queryset()` runs — there is no other
    tenant's Branch row this query could possibly return. See design.md §5's
    permission matrix: only Owner/Admin/HOD may create/edit/delete; any
    tenant member may read."""

    serializer_class = BranchSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return Branch.objects.select_related("manager", "parent_branch")

    def get_permissions(self):
        if self.action in ("create", "update", "partial_update", "destroy"):
            return [IsAuthenticated(), IsTenantMember(), IsOwnerOrHOD()]
        return super().get_permissions()

    @action(detail=False, methods=["get"])
    def accessible(self, request):
        """Branches the current user can operate in (manages, or explicitly
        authorized on) — see User.get_accessible_branches()."""
        branches = request.user.get_accessible_branches().select_related("manager", "parent_branch")
        return Response(BranchSerializer(branches, many=True).data)

    @action(detail=True, methods=["get"])
    def transactions(self, request, pk=None):
        branch = self.get_object()
        qs = branch.transactions.select_related("branch", "destination_branch", "created_by", "decided_by")

        if request.GET.get("format") == "csv":
            return self._transactions_csv(branch, qs)

        limit = int(request.GET.get("limit", 50))
        return Response(BranchTransactionSerializer(qs[:limit], many=True).data)

    @staticmethod
    def _transactions_csv(branch, queryset):
        response = HttpResponse(content_type="text/csv")
        response["Content-Disposition"] = f'attachment; filename="{branch.branch_code}-transactions.csv"'
        writer = csv.writer(response)
        writer.writerow([
            "id", "transaction_type", "currency", "amount", "status", "current_status",
            "balance_before", "balance_after", "description", "created_by", "created_at",
        ])
        for txn in queryset:
            writer.writerow([
                txn.id, txn.transaction_type, txn.currency, txn.amount, txn.status, txn.current_status,
                txn.balance_before, txn.balance_after, txn.description,
                txn.created_by.get_username() if txn.created_by else "",
                txn.created_at.isoformat(),
            ])
        return response

    @action(detail=True, methods=["get"], url_path="daily-balance")
    def daily_balance(self, request, pk=None):
        """Per-day closing balance for one currency, derived from approved
        transactions' `balance_after` snapshots (the last one recorded each
        day) — not a separately persisted daily-snapshot model. Every value
        this needs already exists on BranchTransaction from the approval
        flow; a second, independently-maintained snapshot table would just
        be a second place for the same number to drift out of sync."""
        branch = self.get_object()
        currency = request.GET.get("currency", "TZS")
        date_from = request.GET.get("date_from")
        date_to = request.GET.get("date_to")

        qs = branch.transactions.filter(status="Active", currency=currency).order_by("created_at")
        if date_from:
            qs = qs.filter(created_at__date__gte=date_from)
        if date_to:
            qs = qs.filter(created_at__date__lte=date_to)

        by_day = {}
        for txn in qs:
            by_day[txn.created_at.date().isoformat()] = str(txn.balance_after)

        return Response({
            "branch": branch.branch_code,
            "currency": currency,
            "current_balance": str(branch.get_balance_by_currency(currency)),
            "daily_closing_balances": [{"date": d, "closing_balance": v} for d, v in sorted(by_day.items())],
        })

    @action(detail=False, methods=["get"], url_path="balances-summary")
    def balances_summary(self, request):
        if can_view_all_branch_balances(request):
            branches = Branch.objects.all()
        else:
            branches = request.user.get_accessible_branches()

        return Response([
            {
                "id": str(b.id), "name": b.name, "branch_code": b.branch_code,
                "balance_tzs": str(b.balance_tzs), "balance_usd": str(b.balance_usd),
                "balance_kwacha": str(b.balance_kwacha),
            }
            for b in branches
        ])

    @action(detail=True, methods=["post"])
    def deposits(self, request, pk=None):
        """Create a Pending deposit request. Doesn't touch the balance —
        that only happens on Finance-HOD approval (BranchTransactionViewSet.approve)."""
        branch = self.get_object()
        if not can_request_branch_transaction(request, branch):
            return Response(
                {"detail": "You do not have permission to deposit into this branch."},
                status=http_status.HTTP_403_FORBIDDEN,
            )

        serializer = BranchDepositSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        transaction = BranchTransaction.objects.create(
            branch=branch,
            transaction_type="deposit",
            currency=data["currency"],
            amount=data["amount"],
            description=data["description"],
            status="Pending",
            current_status="Pending Approval",
            created_by=request.user,
        )
        return Response(BranchTransactionSerializer(transaction).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def transfers(self, request, pk=None):
        """Create a Pending transfer request from this branch (the source)
        to another. Doesn't touch either balance yet."""
        source_branch = self.get_object()
        if not can_request_branch_transaction(request, source_branch):
            return Response(
                {"detail": "You do not have permission to transfer from this branch."},
                status=http_status.HTTP_403_FORBIDDEN,
            )

        serializer = BranchTransferSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        destination_branch = data["destination_branch"]

        if destination_branch.id == source_branch.id:
            return Response(
                {"detail": "Source and destination branch must be different."},
                status=http_status.HTTP_400_BAD_REQUEST,
            )

        transaction = BranchTransaction.objects.create(
            branch=source_branch,
            destination_branch=destination_branch,
            transaction_type="transfer_out",
            currency=data["currency"],
            amount=data["amount"],
            description=data["description"] or f"Transfer to {destination_branch.name}",
            status="Pending",
            current_status="Pending Approval",
            created_by=request.user,
        )
        return Response(BranchTransactionSerializer(transaction).data, status=http_status.HTTP_201_CREATED)

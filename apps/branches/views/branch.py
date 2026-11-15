import csv
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q
from django.http import HttpResponse
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.pagination import StandardPageNumberPagination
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
        return Branch.objects.select_related("manager", "parent_branch").annotate(
            sub_branches_total=Count("sub_branches", filter=Q(sub_branches__status="active"), distinct=True),
            authorized_users_total=Count("authorized_users", distinct=True),
        )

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
                txn.created_by.email if txn.created_by else "",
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

    @extend_schema(
        summary="Daily closing balances, every branch the user may see",
        description=(
            "One row per branch and day that had approved transactions, newest first: the closing balance "
            "in each currency at the end of that day (carried forward from the last day it moved), and the "
            "money in and out that day per currency. Derived from approved transactions, like the "
            "single-branch daily-balance action."
        ),
        parameters=[
            OpenApiParameter("branch", str), OpenApiParameter("search", str, description="Branch name or code."),
            OpenApiParameter("date_from", str, description="Defaults to 30 days ago."),
            OpenApiParameter("date_to", str, description="Defaults to today."),
            OpenApiParameter("page", int), OpenApiParameter("page_size", int),
        ],
        responses={200: dict},
    )
    @action(detail=False, methods=["get"], url_path="daily-balances")
    def daily_balances(self, request):
        if can_view_all_branch_balances(request):
            branches = Branch.objects.all()
        else:
            branches = request.user.get_accessible_branches()
        search = (request.GET.get("search") or "").strip()
        if search:
            branches = branches.filter(Q(name__icontains=search) | Q(branch_code__icontains=search))
        branches = list(branches.order_by("name"))
        today = timezone.localdate()
        date_to = parse_date(request.GET.get("date_to") or "") or today
        date_from = parse_date(request.GET.get("date_from") or "") or (date_to - timedelta(days=30))

        zero = Decimal("0.00")
        rows = []
        # Every approved transaction up to date_to, oldest first: balances
        # before date_from are only carried forward, never listed.
        transactions = (
            BranchTransaction.objects.filter(
                branch__in=branches, status="Active", balance_after__isnull=False,
                created_at__date__lte=date_to,
            )
            .order_by("created_at")
            .values_list("branch_id", "currency", "transaction_type", "amount", "balance_before", "balance_after", "created_at")
        )
        closing = {}      # (branch, currency) -> last balance seen
        days = {}         # (branch, day) -> row being built
        for branch_id, currency, kind, amount, balance_before, balance_after, created_at in transactions:
            closing[(branch_id, currency)] = balance_after
            day = timezone.localtime(created_at).date()
            if day < date_from:
                continue
            row = days.get((branch_id, day))
            if row is None:
                row = days[(branch_id, day)] = {"branch_id": branch_id, "date": day, "in": {}, "out": {}}
            # Which way it went: read off the snapshot when both halves are
            # there, else from the kind — the rule of
            # BranchTransaction.balance_effect. Every row here has a
            # snapshot, so a reversal in this loop did put money back.
            if balance_before is not None:
                direction = "in" if balance_after > balance_before else "out" if balance_after < balance_before else None
            else:
                direction = "in" if kind in ("deposit", "transfer_in", "reversal") else "out" if kind in ("expense", "transfer_out") else None
            if direction == "in":
                row["in"][currency] = row["in"].get(currency, zero) + amount
            elif direction == "out":
                row["out"][currency] = row["out"].get(currency, zero) + amount
            # Snapshot of all three currencies as they stand after this
            # transaction; the day's last transaction leaves the closing one.
            row["closing"] = {c: closing.get((branch_id, c)) for c in ("TZS", "USD", "ZMW")}

        names = {b.id: b for b in branches}
        wanted = request.GET.get("branch")
        for (branch_id, day), row in days.items():
            if wanted and str(branch_id) != wanted:
                continue
            branch = names[branch_id]
            rows.append({
                "branch": str(branch_id), "branch_name": branch.name, "branch_code": branch.branch_code,
                "date": day.isoformat(),
                **{f"closing_{c.lower()}": (str(v) if v is not None else None) for c, v in row["closing"].items()},
                "money_in": {c: str(v) for c, v in row["in"].items()},
                "money_out": {c: str(v) for c, v in row["out"].items()},
            })
        rows.sort(key=lambda r: (r["date"], r["branch_name"]), reverse=True)

        counts = {}
        for (branch_id, _day) in days:
            counts[str(branch_id)] = counts.get(str(branch_id), 0) + 1
        paginator = StandardPageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return Response({
            "date_from": date_from.isoformat(), "date_to": date_to.isoformat(),
            "branches": [
                {"id": str(b.id), "name": b.name, "branch_code": b.branch_code, "days": counts.get(str(b.id), 0)}
                for b in branches
            ],
            "count": paginator.page.paginator.count,
            "next": paginator.get_next_link(), "previous": paginator.get_previous_link(),
            "results": page,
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
            payment_method=data["payment_method"],
            description=data["description"],
            status="Pending",
            current_status="Pending Approval",
            created_by=request.user,
        )
        return Response(BranchTransactionSerializer(transaction).data, status=http_status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"])
    def adjustments(self, request, pk=None):
        """Request a correction to this branch's balance (Thosmamis
        BranchAdjustmentCreateView). Body: currency, direction "up"|"down",
        amount, reason. Recorded Pending as adjustment_in / adjustment_out and,
        like a deposit, moves nothing until the Finance HOD approves it. The
        reason is required: it is the audit trail for why the money changed.
        Only the Head of Finance, or a cashier authorized on this branch, may
        request one -- not owners/admins or other staff."""
        from decimal import Decimal, InvalidOperation
        from apps.core.permissions import _active_membership

        branch = self.get_object()
        m = _active_membership(request)
        head_of_finance = bool(m and m.archetype == "finance")
        branch_cashier = bool(m and m.archetype == "cashier" and request.user.can_operate_in_branch(branch))
        if not (getattr(request.user, "is_platform_admin", False) or head_of_finance or branch_cashier):
            return Response({"detail": "Only the Head of Finance or a cashier authorized on this branch can request a balance adjustment."},
                            status=http_status.HTTP_403_FORBIDDEN)
        currency = str(request.data.get("currency") or "").upper()
        if currency not in ("TZS", "USD", "ZMW"):
            return Response({"detail": "Choose TZS, USD or ZMW."}, status=http_status.HTTP_400_BAD_REQUEST)
        direction = str(request.data.get("direction") or "").lower()
        if direction not in ("up", "down"):
            return Response({"detail": "Say whether the balance goes up or down."}, status=http_status.HTTP_400_BAD_REQUEST)
        try:
            amount = Decimal(str(request.data.get("amount")).replace(",", "")).quantize(Decimal("0.01"))
        except (InvalidOperation, TypeError, ValueError):
            return Response({"detail": "Amount must be a number."}, status=http_status.HTTP_400_BAD_REQUEST)
        if amount <= 0:
            return Response({"detail": "Amount must be more than zero."}, status=http_status.HTTP_400_BAD_REQUEST)
        reason = str(request.data.get("reason") or "").strip()
        if not reason:
            return Response({"detail": "Give the reason for the adjustment."}, status=http_status.HTTP_400_BAD_REQUEST)
        held = branch.get_balance_by_currency(currency)
        if direction == "down" and held < amount:
            return Response({"detail": f"{branch.name} holds only {currency} {held:,.2f}."},
                            status=http_status.HTTP_400_BAD_REQUEST)

        transaction = BranchTransaction.objects.create(
            branch=branch,
            transaction_type="adjustment_in" if direction == "up" else "adjustment_out",
            currency=currency, amount=amount, payment_method="cash",
            description=f"Balance adjustment: {reason}",
            status="Pending", current_status="Pending Approval", created_by=request.user,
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
            payment_method=data["payment_method"],
            description=data["description"] or f"Transfer to {destination_branch.name}",
            status="Pending",
            current_status="Pending Approval",
            created_by=request.user,
        )
        return Response(BranchTransactionSerializer(transaction).data, status=http_status.HTTP_201_CREATED)

from decimal import Decimal, InvalidOperation

from rest_framework import status as http_status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import FuelProvider
from apps.fuel.permissions import can_manage_fuel_orders
from apps.fuel.serializers import FuelProviderSerializer


class FuelProviderViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = FuelProviderSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get_queryset(self):
        return FuelProvider.internal.all()

    def _check_can_manage(self, request):
        if not can_manage_fuel_orders(request):
            self.permission_denied(request, message="Only Owner/Admin, HOD, or Finance can manage provider financial accounts.")

    def _parse_amount(self, request):
        try:
            return Decimal(str(request.data.get("amount")))
        except (InvalidOperation, TypeError):
            return None

    @action(detail=True, methods=["post"], url_path="deposit-cash")
    def deposit_cash(self, request, pk=None):
        from apps.branches.models import Branch

        self._check_can_manage(request)
        provider = self.get_object()
        amount = self._parse_amount(request)
        if amount is None or amount <= 0:
            return Response({"detail": "A positive amount is required."}, status=http_status.HTTP_400_BAD_REQUEST)

        source_branch = None
        if request.data.get("source_branch"):
            source_branch = Branch.internal.filter(pk=request.data["source_branch"]).first()
            if not source_branch:
                return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)

        try:
            provider.deposit_cash(
                amount=amount, processed_by=request.user, currency=request.data.get("currency"),
                source_branch=source_branch, reference_code=request.data.get("reference_code", ""),
                notes=request.data.get("notes", ""), idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(provider).data)

    @action(detail=True, methods=["post"], url_path="repay-credit")
    def repay_credit(self, request, pk=None):
        from apps.branches.models import Branch

        self._check_can_manage(request)
        provider = self.get_object()
        amount = self._parse_amount(request)
        if amount is None or amount <= 0:
            return Response({"detail": "A positive amount is required."}, status=http_status.HTTP_400_BAD_REQUEST)

        source_branch = None
        if request.data.get("source_branch"):
            source_branch = Branch.internal.filter(pk=request.data["source_branch"]).first()
            if not source_branch:
                return Response({"detail": "Unknown branch."}, status=http_status.HTTP_400_BAD_REQUEST)

        try:
            provider.repay_credit(
                amount=amount, processed_by=request.user, currency=request.data.get("currency"),
                source_branch=source_branch, reference_code=request.data.get("reference_code", ""),
                notes=request.data.get("notes", ""), idempotency_key=request.data.get("idempotency_key") or request.headers.get("Idempotency-Key"),
            )
        except ValueError as e:
            return Response({"detail": str(e)}, status=http_status.HTTP_400_BAD_REQUEST)
        return Response(self.get_serializer(provider).data)

    @action(detail=False, methods=["get"], url_path="balances")
    def balances(self, request):
        """Provider balance report -- cash + credit columns only, matching
        Phase B's scope (see rules.md)."""
        rows = [
            {
                "id": str(p.id), "name": p.name,
                "cached_cash_balance": str(p.cached_cash_balance),
                "cached_amount_owed": str(p.cached_amount_owed),
                "credit_limit": str(p.credit_limit) if p.credit_limit is not None else None,
                "allows_credit": p.allows_credit,
                "default_currency": p.default_currency,
            }
            for p in self.get_queryset()
        ]
        return Response(rows)

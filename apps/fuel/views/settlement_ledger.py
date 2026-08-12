from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.fuel.models import SettlementLedgerEntry
from apps.fuel.serializers import SettlementLedgerEntrySerializer


class SettlementLedgerEntryViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only -- entries are created internally by
    FuelProvider.deposit_cash()/repay_credit() and FuelOrder.issue(), not
    via a direct create endpoint (matches this program's established
    pattern for internal audit-trail records, e.g. LoanPayment/
    DeductionPayment in Module 5)."""

    serializer_class = SettlementLedgerEntrySerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["provider", "fuel_order", "entry_type"]

    def get_queryset(self):
        return SettlementLedgerEntry.internal.select_related("provider", "fuel_order", "created_by")

from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import LoanPayment
from apps.finance.serializers import LoanPaymentSerializer


class LoanPaymentViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Read-only -- LoanPayment rows are created internally by
    Salary._apply_payment_deduction_side_effects(), matching Thosmamis's
    own design (no create/update view exists for LoanPayment there
    either -- LoanPaymentRecordSerializer is defined but never wired to a
    view, confirmed by grepping loan_views.py)."""

    serializer_class = LoanPaymentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ["loan"]

    def get_queryset(self):
        return LoanPayment.internal.select_related("loan")

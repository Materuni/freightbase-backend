from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated
from apps.core.mixins import TenantScopedMixin
from apps.core.permissions import IsTenantMember
from apps.finance.models import Payment
from apps.finance.serializers import PaymentSerializer


class PaymentViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    serializer_class = PaymentSerializer
    permission_classes = [IsAuthenticated, IsTenantMember]
    filterset_fields = ['method', 'invoice']

    def get_queryset(self):
        return Payment.internal.all()

    def perform_destroy(self, instance):
        invoice = instance.invoice
        instance.delete()
        invoice.update_status_from_payments()

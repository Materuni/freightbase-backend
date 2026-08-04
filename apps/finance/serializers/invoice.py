from rest_framework import serializers
from apps.finance.models import Invoice


class InvoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Invoice
        fields = ["id", "invoice_number", "client", "invoice_type", "clearance_file", "trip", "invoice_status", "invoice_date", "due_date", "currency", "subtotal", "tax_amount", "total_amount", "paid_amount", "outstanding_amount", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at", "outstanding_amount"]

from rest_framework import serializers
from apps.finance.models import Invoice


class InvoiceSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "client", "client_name", "invoice_type", "clearance_file", "trip",
            "invoice_status", "invoice_date", "due_date", "currency", "subtotal", "tax_amount",
            "total_amount", "paid_amount", "outstanding_amount", "notes",
            "sent_date", "sent_by", "cancelled_date", "cancelled_by", "cancellation_reason",
            "is_amended", "amended_at", "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "invoice_number", "invoice_status", "subtotal", "total_amount", "paid_amount", "outstanding_amount",
            "sent_date", "sent_by", "cancelled_date", "cancelled_by", "cancellation_reason",
            "is_amended", "amended_at", "status", "created_at", "updated_at",
        ]

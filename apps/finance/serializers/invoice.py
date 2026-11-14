from rest_framework import serializers
from apps.finance.models import Invoice


class InvoiceSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    # What the invoice is for, as its own list shows it ("406/2026", "001/2026").
    clearance_file_ref = serializers.CharField(source="clearance_file.file_ref", read_only=True, default=None)
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)
    is_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "client", "client_name", "invoice_type",
            "clearance_file", "clearance_file_ref", "trip", "trip_reference",
            "invoice_status", "invoice_date", "due_date", "currency", "subtotal", "tax_amount",
            "total_amount", "paid_amount", "outstanding_amount", "is_overdue", "notes",
            "sent_date", "sent_by", "cancelled_date", "cancelled_by", "cancellation_reason",
            "is_amended", "amended_at", "status", "created_at", "updated_at",
        ]
        read_only_fields = [
            "id", "invoice_number", "invoice_status", "subtotal", "total_amount", "paid_amount", "outstanding_amount",
            "sent_date", "sent_by", "cancelled_date", "cancelled_by", "cancellation_reason",
            "is_amended", "amended_at", "status", "created_at", "updated_at",
        ]

    def get_is_overdue(self, obj) -> bool:
        return obj.is_overdue() and obj.outstanding_amount > 0

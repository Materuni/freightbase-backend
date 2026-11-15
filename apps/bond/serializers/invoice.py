from rest_framework import serializers

from apps.bond.models import BondInvoice, BondPaymentHistory


class BondPaymentHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = BondPaymentHistory
        fields = ["id", "invoice", "payment_date", "amount_paid", "payment_method",
                  "chassis_units", "notes", "created_by", "created_at"]
        read_only_fields = fields


class BondInvoiceSerializer(serializers.ModelSerializer):
    inbond_reference = serializers.CharField(source="inbond_file.reference_number", read_only=True)
    client_name = serializers.CharField(source="inbond_file.client.name", read_only=True, default=None)
    payments = BondPaymentHistorySerializer(many=True, read_only=True)

    class Meta:
        model = BondInvoice
        fields = ["id", "invoice_number", "inbond_file", "inbond_reference", "client_name", "invoice_date",
                  "cycle_start", "cycle_end", "amount", "number_of_units", "payment_status",
                  "notes", "payments", "status", "created_at", "updated_at"]
        read_only_fields = ["id", "invoice_number", "amount", "number_of_units", "payment_status",
                             "status", "created_at", "updated_at"]

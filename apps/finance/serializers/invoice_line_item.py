from rest_framework import serializers
from apps.finance.models import InvoiceLineItem


class InvoiceLineItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceLineItem
        fields = [
            "id", "invoice", "truck_assignment", "additional_charge", "description", "quantity", "unit_price",
            "total_amount", "line_order", "status", "created_at", "updated_at",
        ]
        read_only_fields = ["id", "additional_charge", "total_amount", "status", "created_at", "updated_at"]

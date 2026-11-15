from rest_framework import serializers
from apps.finance.models import Invoice, Payment


class InvoiceSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True, default=None)
    # What the invoice is for, as its own list shows it ("406/2026", "001/2026").
    clearance_file_ref = serializers.CharField(source="clearance_file.file_ref", read_only=True, default=None)
    trip_reference = serializers.CharField(source="trip.reference", read_only=True, default=None)
    is_overdue = serializers.SerializerMethodField()
    days_overdue = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "client", "client_name", "invoice_type",
            "clearance_file", "clearance_file_ref", "trip", "trip_reference",
            "invoice_status", "invoice_date", "due_date", "currency", "subtotal", "tax_amount",
            "total_amount", "paid_amount", "outstanding_amount", "is_overdue", "days_overdue", "notes",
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

    def get_days_overdue(self, obj) -> int:
        return obj.get_days_overdue() if obj.outstanding_amount > 0 else 0


def _person(user):
    return (user.get_full_name() or user.email) if user else None


class InvoiceDetailSerializer(InvoiceSerializer):
    """One invoice for its own page (Thosmamis InvoiceDetail): the lines it
    bills, the payments on it with who recorded them, and who sent it."""
    sent_by_name = serializers.SerializerMethodField()
    cancelled_by_name = serializers.SerializerMethodField()
    line_items = serializers.SerializerMethodField()
    payments = serializers.SerializerMethodField()

    class Meta(InvoiceSerializer.Meta):
        fields = InvoiceSerializer.Meta.fields + [
            "sent_by_name", "cancelled_by_name", "line_items", "payments",
        ]

    def get_sent_by_name(self, obj):
        return _person(obj.sent_by)

    def get_cancelled_by_name(self, obj):
        return _person(obj.cancelled_by)

    def get_line_items(self, obj):
        return [
            {"id": str(line.id), "description": line.description, "quantity": str(line.quantity),
             "unit_price": str(line.unit_price), "total_amount": str(line.total_amount)}
            for line in obj.line_items.filter(status="active").order_by("line_order", "created_at")
        ]

    def get_payments(self, obj):
        # Cancelled payments stay listed (greyed), as on Thosmamis' invoice page.
        rows = (Payment.all_objects.filter(invoice=obj, status__in=["active", "deleted"])
                .select_related("receipt__recorded_by", "recorded_by", "status_changed_by")
                .order_by("-payment_date", "-created_at"))
        return [
            {"id": str(p.id), "amount": str(p.amount), "payment_date": p.payment_date.isoformat(),
             "method": p.method, "reference": p.reference, "notes": p.notes,
             "receipt": str(p.receipt_id) if p.receipt_id else None,
             "receipt_number": p.receipt.receipt_number if p.receipt_id else None,
             # Other invoices the same receipt was split onto: cancelling it reverts those too.
             "receipt_amount": str(p.receipt.amount) if p.receipt_id else None,
             "recorded_by": _person(p.recorded_by or (p.receipt.recorded_by if p.receipt_id else None)),
             "cancelled": p.status == "deleted",
             "cancelled_by": _person(p.status_changed_by) if p.status == "deleted" else None,
             "cancel_reason": p.cancel_reason or (p.receipt.cancel_reason if p.receipt_id else "")}
            for p in rows
        ]

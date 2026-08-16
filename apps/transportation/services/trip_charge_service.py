"""Service layer for ad-hoc additional charges (Detention, Demurrage,
Border Delay, Storage, Other) on a trip's invoice. Each charge owns
exactly one mirrored InvoiceLineItem, which is what keeps the invoice's
existing subtotal/total_amount recompute (InvoiceLineItem.save()) working
unchanged. Ported from Thosmamis's
apps.transportation.services.trip_charge_service, adapted to Freightbase's
Invoice.trip explicit FK (no GenericForeignKey lookup needed here, unlike
Thosmamis's content_type/object_id resolution -- see Module 5's rules.md
for why that design was kept)."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Max


def _trip_invoices(trip):
    """Active, non-cancelled invoices linked to this trip, oldest first."""
    from apps.finance.models import Invoice

    return Invoice.internal.filter(trip=trip).exclude(invoice_status="cancelled").order_by("created_at")


def resolve_invoice_for_charge(trip, truck_assignment=None, invoice=None):
    """Decide which invoice a charge attaches to. An explicit `invoice`
    always wins. Otherwise, if the charge has a primary truck_assignment
    and the trip already has a per-truck invoice (a line item linked to
    that assignment), attach there. Falls back to the trip's oldest
    invoice. Raises ValueError if the trip has no invoice at all."""
    if invoice is not None:
        return invoice

    invoices = list(_trip_invoices(trip))
    if not invoices:
        raise ValueError("This trip has no invoice yet. Generate an invoice before adding charges.")

    if truck_assignment is not None:
        for candidate in invoices:
            if candidate.line_items.filter(truck_assignment_id=truck_assignment.id).exists():
                return candidate

    return invoices[0]


def create_trip_charge(
    trip, user, *, charge_type, description, amount, notes="",
    period_start_date=None, period_end_date=None, truck_assignment=None,
    additional_truck_assignments=None, invoice=None, currency=None,
):
    """Create a TripAdditionalCharge plus its mirrored InvoiceLineItem, and
    recompute the target invoice's totals/status. Currency is locked to
    the target invoice's currency; an explicit mismatching `currency`
    raises rather than silently coercing. Returns the created charge."""
    from apps.finance.models import InvoiceLineItem
    from apps.transportation.models import TripAdditionalCharge, TripAdditionalChargeVehicle

    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValueError("Amount must be greater than zero.")

    target_invoice = resolve_invoice_for_charge(trip, truck_assignment=truck_assignment, invoice=invoice)

    if currency and str(currency).upper() != target_invoice.currency:
        raise ValueError(
            f"Charge currency ({currency}) does not match the invoice currency ({target_invoice.currency})."
        )

    with transaction.atomic():
        charge = TripAdditionalCharge.objects.create(
            trip=trip, truck_assignment=truck_assignment, charge_type=charge_type,
            description=description, notes=notes or "", period_start_date=period_start_date,
            period_end_date=period_end_date, amount=amount, currency=target_invoice.currency,
        )

        primary_id = truck_assignment.id if truck_assignment else None
        for extra_assignment in (additional_truck_assignments or []):
            if extra_assignment.id == primary_id:
                continue
            TripAdditionalChargeVehicle.objects.get_or_create(charge=charge, truck_assignment=extra_assignment)

        next_line_order = (target_invoice.line_items.aggregate(m=Max("line_order"))["m"] or 0) + 1

        # Deliberately leave truck_assignment unset on the mirror line item
        # -- additional_charge_id is the only signal a future truck-
        # assignment-driven quotation resync would need to skip this row.
        InvoiceLineItem.objects.create(
            invoice=target_invoice, truck_assignment=None, additional_charge=charge,
            description=charge.description, quantity=Decimal("1.00"), unit_price=charge.amount,
            line_order=next_line_order,
        )  # .save() recomputes invoice.subtotal/total_amount in place

        target_invoice.refresh_from_db()
        if target_invoice.sent_date:
            target_invoice.mark_amended()
        target_invoice.update_status_from_payments()

    return charge

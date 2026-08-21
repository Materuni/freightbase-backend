"""Aggregated trip financial snapshot for detail dashboard."""
from decimal import Decimal

from django.db.models import Sum

from apps.cash.models import CashRequest
from apps.fuel.models import FuelOrder
from apps.transportation.models import Trip, TripAdditionalCharge, TripPayment, TransportationExpense


def _dec(value) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _sum_payments(trip: Trip, currency: str) -> Decimal:
    total = TripPayment.objects.filter(
        trip=trip,
        currency=currency,
        payment_status__in=("received", "confirmed"),
    ).aggregate(s=Sum("amount"))["s"]
    return _dec(total)


def _sum_charges(trip: Trip, currency: str) -> Decimal:
    total = TripAdditionalCharge.objects.filter(
        trip=trip,
        currency=currency,
        status="active",
    ).aggregate(s=Sum("amount"))["s"]
    return _dec(total)


def _sum_fuel_cost(trip: Trip, currency: str) -> Decimal:
    total = FuelOrder.objects.filter(
        trip=trip,
        currency=currency,
        order_status="issued",
    ).aggregate(s=Sum("total_cost"))["s"]
    return _dec(total)


def _expense_totals(trip: Trip, currency: str) -> dict:
    qs = TransportationExpense.objects.filter(trip=trip, currency=currency).exclude(operational_status="cancelled")
    requested = _dec(qs.aggregate(s=Sum("amount_requested"))["s"])
    approved = _dec(qs.aggregate(s=Sum("amount_approved"))["s"])
    paid = _dec(
        qs.filter(operational_status="paid").aggregate(s=Sum("amount_approved"))["s"]
        or qs.filter(operational_status="paid").aggregate(s=Sum("amount_requested"))["s"]
    )
    return {"requested": requested, "approved": approved, "paid": paid}


def _cash_flow(trip: Trip, currency: str) -> dict:
    qs = CashRequest.objects.filter(trip=trip, currency=currency).exclude(approval_status="rejected")
    requested = _dec(qs.aggregate(s=Sum("amount_requested"))["s"])
    approved = _dec(qs.aggregate(s=Sum("amount_approved"))["s"])
    paid = _dec(qs.aggregate(s=Sum("amount_paid"))["s"])
    outstanding = max(Decimal("0.00"), approved - paid)
    return {
        "requested": requested,
        "approved": approved,
        "paid": paid,
        "outstanding": _dec(outstanding),
        "count": qs.count(),
    }


def get_trip_financial_summary(trip: Trip) -> dict:
    from apps.transportation.services.expense_sync import ensure_expenses_for_trip

    ensure_expenses_for_trip(trip.id)
    currency = trip.currency or "TZS"
    quotation = _dec(trip.quotation_amount)
    charges_total = _sum_charges(trip, currency)
    total_billable = quotation + charges_total
    payments_received = _sum_payments(trip, currency)
    outstanding = max(Decimal("0.00"), total_billable - payments_received)
    fuel_cost = _sum_fuel_cost(trip, currency)
    expenses = _expense_totals(trip, currency)
    cash_flow = _cash_flow(trip, currency)
    estimated_profit = total_billable - expenses["paid"] - fuel_cost
    margin_percent = (
        float((estimated_profit / total_billable * 100).quantize(Decimal("0.01")))
        if total_billable > 0
        else 0.0
    )

    per_assignment = []
    for assignment in trip.truck_assignments.exclude(assignment_status="cancelled").select_related("vehicle", "driver"):
        assignment_expenses = _dec(
            TransportationExpense.objects.filter(
                trip=trip,
                assignment=assignment,
                currency=currency,
            ).exclude(operational_status="cancelled").aggregate(s=Sum("amount_approved"))["s"]
            or TransportationExpense.objects.filter(
                trip=trip,
                assignment=assignment,
                currency=currency,
            ).exclude(operational_status="cancelled").aggregate(s=Sum("amount_requested"))["s"]
        )
        assignment_quotation = _dec(assignment.quotation_amount)
        assignment_profit = assignment_quotation - assignment_expenses
        per_assignment.append({
            "assignment_id": str(assignment.id),
            "truck_unit": assignment.get_truck_unit_display(),
            "driver_name": assignment.driver.full_name,
            "quotation_amount": str(assignment_quotation),
            "expenses_paid": str(assignment_expenses),
            "estimated_profit": str(assignment_profit),
            "margin_percent": float(
                (assignment_profit / assignment_quotation * 100).quantize(Decimal("0.01"))
            ) if assignment_quotation > 0 else 0.0,
        })

    other_currencies = set(
        TripPayment.objects.filter(trip=trip).exclude(currency=currency).values_list("currency", flat=True)
    ) | set(
        TransportationExpense.objects.filter(trip=trip).exclude(currency=currency).values_list("currency", flat=True)
    ) | set(
        FuelOrder.objects.filter(trip=trip).exclude(currency=currency).values_list("currency", flat=True)
    )

    return {
        "currency": currency,
        "quotation_amount": str(quotation),
        "advance_payment_percentage": str(trip.advance_payment_percentage) if trip.advance_payment_percentage is not None else None,
        "additional_charges_total": str(charges_total),
        "total_billable": str(total_billable),
        "payments_received": str(payments_received),
        "outstanding": str(outstanding),
        "payment_progress_percent": float(
            (payments_received / total_billable * 100).quantize(Decimal("0.01"))
        ) if total_billable > 0 else 0.0,
        "fuel_cost": str(fuel_cost),
        "expenses_requested": str(expenses["requested"]),
        "expenses_approved": str(expenses["approved"]),
        "expenses_paid": str(expenses["paid"]),
        "cash_flow": {k: str(v) if isinstance(v, Decimal) else v for k, v in cash_flow.items()},
        "estimated_profit": str(estimated_profit),
        "margin_percent": margin_percent,
        "multi_currency_note": (
            f"Totals are in {currency}. Other currencies present: {', '.join(sorted(other_currencies))}."
            if other_currencies
            else None
        ),
        "per_assignment": per_assignment,
    }

"""Aggregated trip financial snapshot for detail dashboard."""
from decimal import Decimal, InvalidOperation

from django.db.models import Case, DecimalField, Sum, Value, When
from django.db.models.functions import Coalesce

from apps.cash.models import CashRequest
from apps.fuel.models import FuelOrder
from apps.transportation.models import Trip, TripAdditionalCharge, TripPayment, TransportationExpense


def _dec(value) -> Decimal:
    if value is None:
        return Decimal("0.00")
    return Decimal(str(value)).quantize(Decimal("0.01"))


def get_fx_rate_map(trip: Trip) -> dict[str, Decimal]:
    """Return FX multipliers keyed by currency: amount * rate = trip currency."""
    trip_currency = (trip.currency or "TZS").upper()
    rates: dict[str, Decimal] = {trip_currency: Decimal("1")}
    raw_rates = trip.fx_rates or {}

    for currency, value in raw_rates.items():
        if currency is None:
            continue
        code = str(currency).upper()
        if value in (None, "", []):
            continue
        try:
            numeric = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            continue
        if numeric <= 0:
            continue
        # Stored rates from normalize_fx_rates are already canonical multipliers.
        # Guard for legacy rows that still store "TZS per 1 USD" as a large number.
        if code == "TZS" and trip_currency != "TZS" and numeric > 1:
            rates[code] = Decimal("1") / numeric
        else:
            rates[code] = numeric

    return rates


def convert_totals_to_trip_currency(
    totals_by_currency: dict,
    trip: Trip,
    fx_map: dict[str, Decimal] | None = None,
) -> tuple[dict[str, Decimal], list[str]]:
    """Convert grouped currency totals into trip currency."""
    if fx_map is None:
        fx_map = get_fx_rate_map(trip)

    trip_currency = (trip.currency or "TZS").upper()
    converted = {
        "requested_total": Decimal("0.00"),
        "approved_total": Decimal("0.00"),
        "paid_total": Decimal("0.00"),
    }
    missing_fx: set[str] = set()

    for currency, totals in totals_by_currency.items():
        currency_code = (currency or trip_currency).upper()
        for key in ("requested_total", "approved_total", "paid_total"):
            amount = _dec(totals.get(key))
            if amount == 0:
                continue
            if currency_code == trip_currency:
                converted[key] += amount
            else:
                rate = fx_map.get(currency_code)
                if rate:
                    converted[key] += (amount * rate).quantize(Decimal("0.01"))
                else:
                    missing_fx.add(currency_code)

    return converted, sorted(missing_fx)


def aggregate_expense_totals(trip: Trip, expenses_qs):
    """Aggregate requested/approved/paid spend by currency and convert to trip currency."""
    expenses = expenses_qs.exclude(operational_status="cancelled")
    trip_currency = (trip.currency or "TZS").upper()
    totals_by_currency: dict[str, dict] = {}

    if expenses.exists():
        approved_amount_expression = Case(
            When(
                operational_status__in=("approved", "paid"),
                amount_approved__isnull=False,
                then="amount_approved",
            ),
            When(operational_status__in=("approved", "paid"), then="amount_requested"),
            default=Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )
        paid_amount_expression = Case(
            When(
                cash_request__payment_status__in=("paid", "partially_paid"),
                cash_request__amount_paid__isnull=False,
                then="cash_request__amount_paid",
            ),
            When(
                cash_request__payment_status__in=("paid", "partially_paid"),
                then="amount_requested",
            ),
            When(operational_status="paid", amount_approved__isnull=False, then="amount_approved"),
            When(operational_status="paid", then="amount_requested"),
            default=Value(Decimal("0.00")),
            output_field=DecimalField(max_digits=14, decimal_places=2),
        )

        for entry in expenses.values("currency").annotate(
            requested_total=Coalesce(Sum("amount_requested"), Value(Decimal("0.00"))),
            approved_total=Coalesce(Sum(approved_amount_expression), Value(Decimal("0.00"))),
            paid_total=Coalesce(Sum(paid_amount_expression), Value(Decimal("0.00"))),
        ):
            currency = (entry["currency"] or trip_currency).upper()
            totals_by_currency[currency] = {
                "requested_total": entry["requested_total"],
                "approved_total": entry["approved_total"],
                "paid_total": entry["paid_total"],
            }

    converted_totals, missing_fx = convert_totals_to_trip_currency(totals_by_currency, trip)
    return totals_by_currency, converted_totals, missing_fx


def aggregate_fuel_expense_totals(trip: Trip):
    """Aggregate issued fuel order costs by currency and convert to trip currency."""
    trip_currency = (trip.currency or "TZS").upper()
    totals_by_currency: dict[str, dict] = {}

    for order in FuelOrder.objects.filter(trip=trip, order_status="issued"):
        cost = order.total_cost
        if not cost or cost <= 0:
            continue
        fuel_currency = (order.currency or "TZS").upper()
        if fuel_currency not in totals_by_currency:
            totals_by_currency[fuel_currency] = {
                "requested_total": Decimal("0.00"),
                "approved_total": Decimal("0.00"),
                "paid_total": Decimal("0.00"),
            }
        totals_by_currency[fuel_currency]["paid_total"] += _dec(cost)

    converted_totals, missing_fx = convert_totals_to_trip_currency(totals_by_currency, trip)
    return totals_by_currency, converted_totals, missing_fx


def sum_expenses_in_trip_currency(trip: Trip, expenses_qs) -> tuple[Decimal, set[str]]:
    _, converted_totals, missing_fx = aggregate_expense_totals(trip, expenses_qs)
    return converted_totals["paid_total"], set(missing_fx)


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


def _serialize_expenses_by_currency(totals_by_currency: dict) -> dict:
    result = {}
    for currency, totals in totals_by_currency.items():
        result[currency] = {
            "requested": str(_dec(totals.get("requested_total"))),
            "approved": str(_dec(totals.get("approved_total"))),
            "paid": str(_dec(totals.get("paid_total"))),
        }
    return result


def get_trip_financial_summary(trip: Trip) -> dict:
    from apps.transportation.services.expense_sync import ensure_expenses_for_trip

    ensure_expenses_for_trip(trip.id)
    currency = trip.currency or "TZS"
    quotation = _dec(trip.quotation_amount)
    charges_total = _sum_charges(trip, currency)
    total_billable = quotation + charges_total
    payments_received = _sum_payments(trip, currency)
    payment_outstanding = max(Decimal("0.00"), total_billable - payments_received)

    all_expenses = TransportationExpense.objects.filter(trip=trip)
    cash_by_currency, cash_converted, cash_missing_fx = aggregate_expense_totals(trip, all_expenses)
    fuel_by_currency, fuel_converted, fuel_missing_fx = aggregate_fuel_expense_totals(trip)

    expenses_paid = cash_converted["paid_total"]
    fuel_cost = fuel_converted["paid_total"]
    actual_spend = _dec(expenses_paid + fuel_cost)
    variance = _dec(total_billable - actual_spend)
    estimated_profit = variance
    margin_percent = (
        float((variance / total_billable * 100).quantize(Decimal("0.01")))
        if total_billable > 0
        else 0.0
    )

    missing_fx_currencies = sorted(set(cash_missing_fx) | set(fuel_missing_fx))

    combined_by_currency: dict[str, dict] = {}
    for src in (cash_by_currency, fuel_by_currency):
        for curr, totals in src.items():
            if curr not in combined_by_currency:
                combined_by_currency[curr] = {
                    "requested_total": Decimal("0.00"),
                    "approved_total": Decimal("0.00"),
                    "paid_total": Decimal("0.00"),
                }
            for key in ("requested_total", "approved_total", "paid_total"):
                combined_by_currency[curr][key] += _dec(totals.get(key))

    cash_flow = _cash_flow(trip, currency)

    per_assignment = []
    for assignment in trip.truck_assignments.exclude(assignment_status="cancelled").select_related("vehicle", "driver"):
        assignment_expenses, assignment_missing = sum_expenses_in_trip_currency(
            trip,
            TransportationExpense.objects.filter(trip=trip, assignment=assignment),
        )
        missing_fx_currencies = sorted(set(missing_fx_currencies) | assignment_missing)
        assignment_quotation = _dec(assignment.quotation_amount)
        assignment_profit = _dec(assignment_quotation - assignment_expenses)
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

    return {
        "currency": currency,
        "quotation_amount": str(quotation),
        "advance_payment_percentage": str(trip.advance_payment_percentage) if trip.advance_payment_percentage is not None else None,
        "additional_charges_total": str(charges_total),
        "total_billable": str(total_billable),
        "payments_received": str(payments_received),
        "outstanding": str(payment_outstanding),
        "payment_progress_percent": float(
            (payments_received / total_billable * 100).quantize(Decimal("0.01"))
        ) if total_billable > 0 else 0.0,
        "fuel_cost": str(fuel_cost),
        "expenses_requested": str(cash_converted["requested_total"]),
        "expenses_approved": str(cash_converted["approved_total"]),
        "expenses_paid": str(expenses_paid),
        "actual_spend": str(actual_spend),
        "variance": str(variance),
        "cash_flow": {k: str(v) if isinstance(v, Decimal) else v for k, v in cash_flow.items()},
        "estimated_profit": str(estimated_profit),
        "margin_percent": margin_percent,
        "expenses_by_currency": _serialize_expenses_by_currency(combined_by_currency),
        "missing_fx_currencies": missing_fx_currencies,
        "per_assignment": per_assignment,
    }

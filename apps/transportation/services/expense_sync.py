"""Keep TransportationExpense rows aligned with transportation CashRequests.

Thosmamis does this on CashRequest post_save. Freightbase was missing that
hook, so trip detail showed an empty expenses table even after a linked
cash request was created.
"""
from apps.transportation.models import TransportationExpense, TruckAssignment


_CATEGORY_HINTS = (
    ("fuel", "fuel"),
    ("toll", "toll"),
    ("road", "toll"),
    ("allowance", "allowance"),
    ("driver", "allowance"),
    ("maint", "maintenance"),
    ("repair", "maintenance"),
    ("lodg", "lodging"),
    ("accom", "lodging"),
    ("hotel", "lodging"),
    ("clearance", "clearance"),
    ("border", "clearance"),
)


def expense_category_from_cash_request(cash_request) -> str:
    name = ""
    if getattr(cash_request, "category_id", None) and cash_request.category:
        name = cash_request.category.name or ""
    haystack = f"{name} {cash_request.description or ''}".lower()
    for hint, category in _CATEGORY_HINTS:
        if hint in haystack:
            return category
    return "misc"


def _assignment_for_cash_request(cash_request):
    if not cash_request.trip_id or not cash_request.vehicle_id:
        return None
    return TruckAssignment.objects.filter(
        trip_id=cash_request.trip_id, vehicle_id=cash_request.vehicle_id,
    ).exclude(assignment_status="cancelled").first()


def sync_transportation_expense_from_cash_request(cash_request):
    """Create or update the trip expense mirror for a transportation cash request.

    Cash requests that are not trip expenses are left alone — the expense
    API can still attach a reporting row to any cash request.
    """
    if not cash_request.is_transportation_request or not cash_request.trip_id:
        return None

    assignment = _assignment_for_cash_request(cash_request)
    defaults = {
        "trip_id": cash_request.trip_id,
        "assignment": assignment,
        "amount_requested": cash_request.amount_requested,
        "amount_approved": cash_request.amount_approved,
        "currency": cash_request.currency,
        "description": cash_request.description or "",
        "category": expense_category_from_cash_request(cash_request),
    }
    expense, _created = TransportationExpense.all_objects.update_or_create(
        cash_request=cash_request,
        defaults=defaults,
    )
    expense.sync_from_cash_request()
    return expense


def ensure_expenses_for_trip(trip_id):
    """Backfill expense rows for transportation cash requests already on this trip."""
    from apps.cash.models import CashRequest

    requests = CashRequest.internal.filter(is_transportation_request=True, trip_id=trip_id)
    linked = set(
        TransportationExpense.all_objects.filter(cash_request_id__in=requests.values_list("id", flat=True))
        .values_list("cash_request_id", flat=True)
    )
    created = []
    for cash_request in requests:
        if cash_request.pk in linked:
            continue
        expense = sync_transportation_expense_from_cash_request(cash_request)
        if expense is not None:
            created.append(expense)
    return created

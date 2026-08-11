from apps.core.permissions import _active_membership


def can_manage_fuel_orders(request):
    """Issue/cancel a FuelOrder: Owner/Admin, HOD, or Finance archetype --
    mirrors apps.transportation.permissions.can_manage_trip_financials's
    shape exactly (same reasoning: no dedicated "fuel manager" role
    exists in Module 1's role/archetype set)."""
    if getattr(request.user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    return bool(m and (m.role in ("owner", "admin") or m.archetype in ("hod", "finance")))

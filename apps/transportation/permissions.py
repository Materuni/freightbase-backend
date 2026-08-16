from apps.core.permissions import _active_membership


def can_manage_trip_financials(request):
    """Manage TripPayment/TripAdditionalCharge: Owner/Admin, HOD, or
    Finance archetype. Mirrors Thosmamis's CanManageTripCharges/
    IsMDorHODorTransportationManager (core/permissions.py) minus the
    "Transportation Manager" role -- Freightbase's role/archetype set
    (Module 1) has no equivalent dedicated job title, and every other
    trip-adjacent money-movement gate in this program already resolves to
    Owner/Admin/HOD/Finance without one (e.g. VehicleFine.pay), so none
    was invented here either."""
    if getattr(request.user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    return bool(m and (m.role in ("owner", "admin") or m.archetype in ("hod", "finance")))

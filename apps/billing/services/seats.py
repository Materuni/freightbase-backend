def seats_used(tenant) -> int:
    from apps.accounts.models import Membership, WorkspaceInvite
    members = Membership.objects.filter(tenant=tenant, status="active").count()
    pending = WorkspaceInvite.objects.pending().filter(tenant=tenant).count()
    return members + pending


def can_add_seat(tenant) -> tuple[bool, str]:
    """Enforce the plan's user cap (SRS-style capacity check). Returns
    (allowed, reason). unit_cap=None means unlimited."""
    subscription = getattr(tenant, "subscription", None)
    if subscription is None:
        return True, ""
    cap = subscription.plan.user_cap
    if cap is None:
        return True, ""
    if seats_used(tenant) < cap:
        return True, ""
    return False, "seat_limit_reached"

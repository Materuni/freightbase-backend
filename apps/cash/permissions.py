from apps.core.permissions import _active_membership


def can_process_payment(request, cash_request):
    """Who may call CashRequest.process_payment() for `cash_request`.

    Mirrors Thosmamis's User.can_process_payments() exactly, mapped onto
    Freightbase's archetypes (confirmed with the business 2026-08-09 — see
    docs/gap-closure/modules/08-cash-management/design.md §3):
    Head of Finance or Cashier / platform admin may pay any request by any
    method; Owner (the closest Freightbase analogue to Thosmamis's MD) may
    only pay requests whose preferred_payment_method is 'bank'.
    """
    user = request.user
    if getattr(user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    if not m:
        return False
    if m.archetype in ("finance", "cashier"):
        return True
    if m.role == "owner":
        return cash_request.preferred_payment_method == "bank"
    return False


def _role_matches(membership, role_value):
    if role_value == "owner":
        return membership.role == "owner"
    return membership.archetype == role_value


def can_approve_at_level(request, config, level):
    """Who may decide `level` under `config` (a CashSystemConfiguration).

    Owner always eligible at any level, matching Thosmamis's MD/superuser-
    always-eligible rule (User.can_approve_requests). Otherwise the
    decision is gated on the role configured for that specific level —
    genuinely enforced here, unlike Thosmamis's equivalent fields (see
    memory.md's 2026-08-09 finding).
    """
    user = request.user
    if getattr(user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    if not m:
        return False
    if m.role == "owner":
        return True
    return _role_matches(m, config.role_for_level(level))


def is_eligible_approver(request, config):
    """Whether the current user is eligible for *some* approval level under
    `config` — used to build the by-approver queue without checking every
    request's specific next level individually up front."""
    user = request.user
    if getattr(user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    if not m:
        return False
    if m.role == "owner":
        return True
    eligible_roles = {config.first_level_approver_role}
    if config.approval_levels == 2:
        eligible_roles.add(config.second_level_approver_role)
    return any(_role_matches(m, role) for role in eligible_roles)

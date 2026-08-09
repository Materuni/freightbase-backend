from apps.core.permissions import _active_membership


def can_process_payment(request, cash_request):
    """Who may call CashRequest.process_payment() for `cash_request`.

    Mirrors Thosmamis's User.can_process_payments() exactly, mapped onto
    Freightbase's archetypes (confirmed with the business 2026-08-09 — see
    docs/gap-closure/modules/08-cash-management/design.md §3):
    Finance archetype / platform admin may pay any request by any method;
    Owner (the closest Freightbase analogue to Thosmamis's MD) may only pay
    requests whose preferred_payment_method is 'bank'.
    """
    user = request.user
    if getattr(user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    if not m:
        return False
    if m.archetype == "finance":
        return True
    if m.role == "owner":
        return cash_request.preferred_payment_method == "bank"
    return False

from apps.core.permissions import _active_membership
from apps.departments.models.assignment import DepartmentAssignment, home_assignment_for


def _config():
    from apps.cash.models import CashSystemConfiguration
    return CashSystemConfiguration.get_or_create_default()


def can_process_payment(request, cash_request, config=None):
    """Who may pay (and cancel a payment on) `cash_request`.

    Head of Finance when `head_of_finance_can_pay` is on, or a staff member
    whose home job has `can_process_payments` (legacy cashiers without a job
    still pay via assignment.can_pay / cashier archetype). Owner may still
    pay only when the request's preferred method is bank.
    """
    user = request.user
    if getattr(user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    if not m:
        return False
    config = config or _config()
    if m.archetype == "finance" and getattr(config, "head_of_finance_can_pay", True):
        return True
    home = home_assignment_for(user)
    if home and home.seat != DepartmentAssignment.SEAT_HEAD:
        job = home.job_category
        if job is not None:
            if job.can_process_payments:
                return True
        elif home.can_pay or m.archetype == "cashier":
            return True
    elif m.archetype == "cashier":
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
    if level is None:
        return False
    return _role_matches(m, config.role_for_level(level))


def can_reject_after_approval(request, cash_request, config=None):
    """Un-approve an approved request that has not been paid.

    Only the *last required* approver role (plus owner), not every HOD.
    A two-level 'any HOD then Head of Finance' tenant therefore lets
    Finance reverse the approval; operations HODs cannot. If anything
    has been paid, cancel the payment first.
    """
    if cash_request.approval_status != "approved":
        return False
    if cash_request.payment_status in ("paid", "partially_paid"):
        return False
    config = config or _config()
    return can_approve_at_level(request, config, cash_request.required_approval_levels)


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

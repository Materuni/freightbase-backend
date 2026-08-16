from apps.core.permissions import _active_membership


def can_request_branch_transaction(request, branch):
    """Who may create a deposit/transfer *request* against `branch` — the
    low-risk half of the flow, since nothing moves until a separate
    Finance-HOD approval (IsHeadOfFinance) clears it. Matches design.md §5's
    permission matrix: Owner/Admin, Head of Finance, or any staff member
    explicitly authorized on this specific branch.
    """
    user = request.user
    if getattr(user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    if m and (m.role in ("owner", "admin") or m.archetype in ("hod", "finance")):
        return True
    return user.can_operate_in_branch(branch)


def can_view_all_branch_balances(request):
    """Owner/Admin/HOD/Finance see every branch's balance; regular staff
    only see branches they're explicitly authorized on (get_accessible_branches()).
    Matches design.md §5: "View branch balances: Owner/Admin ✅, Head of
    Finance ✅, Regular staff ✅ (if authorized on the branch)."."""
    if getattr(request.user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    return bool(m and (m.role in ("owner", "admin") or m.archetype in ("hod", "finance")))

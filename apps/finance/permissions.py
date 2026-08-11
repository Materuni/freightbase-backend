from apps.core.permissions import _active_membership


def is_guarantor(request, loan):
    """Object-level: is the requesting user this specific loan's assigned
    guarantor? Not a role check -- matches Thosmamis's LoanApprovalSerializer
    (loan.guarantor != user -> PermissionDenied), a per-instance FK
    authorization, not a role-permission class. See rules.md."""
    return bool(loan.guarantor_id and request.user.id == loan.guarantor_id)


def is_hod(request):
    if getattr(request.user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    return bool(m and m.archetype == "hod")


def is_accountant(request):
    """Thosmamis's 'Accountant/Finance' approval-chain tier -- same
    archetype IsFinance already gates elsewhere in this module."""
    if getattr(request.user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    return bool(m and m.archetype == "finance")


def is_management(request):
    """Thosmamis's 'MD/Management' tier -- Owner/Admin, matching
    IsOwnerOrHOD's own docstring precedent (Owner is MD's closest
    Freightbase analogue) but deliberately excluding HOD here, since this
    module's loan chain needs HOD and Management as two distinct stages,
    unlike Salary's single-tier approval."""
    if getattr(request.user, "is_platform_admin", False):
        return True
    m = _active_membership(request)
    return bool(m and m.role in ("owner", "admin"))

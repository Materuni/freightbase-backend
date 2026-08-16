from rest_framework.permissions import BasePermission

from apps.clearance.services.transfer_service import TransferService


def is_owner_or_admin(user, tenant):
    """Owner/Admin only -- deliberately narrower than apps.core.permissions."""
    if tenant is None:
        return False
    from apps.accounts.models import Membership
    m = Membership.objects.filter(user=user, tenant=tenant, status="active").first()
    return bool(m and m.role in ("owner", "admin"))


def is_declaration_hod(user, tenant):
    """Declaration HOD: archetype hod + declaration department assignment."""
    if not user.is_hod(tenant):
        return False
    try:
        assignment = user.department_assignment
    except Exception:
        return False
    return assignment.department.category == "declaration"


class CanActOnClearanceFile(BasePermission):
    """Gates per-file workflow actions using transfer-chain holder when present."""

    def has_object_permission(self, request, view, obj):
        user = request.user
        tenant = getattr(request, "tenant", None)
        if getattr(user, "is_platform_admin", False):
            return True
        if is_owner_or_admin(user, tenant):
            return True

        last_transfer = TransferService.get_last_transfer(obj)
        holder = TransferService.get_current_holder(obj)

        if last_transfer is None and holder is None:
            return is_declaration_hod(user, tenant)
        if holder is None:
            return is_declaration_hod(user, tenant)
        return holder.id == user.id

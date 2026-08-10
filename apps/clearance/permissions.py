from rest_framework.permissions import BasePermission


def is_owner_or_admin(user, tenant):
    """Owner/Admin only -- deliberately narrower than apps.core.permissions.
    IsOwnerOrHOD, which also passes for *any* HOD archetype regardless of
    department. That would defeat this module's whole point: a Finance or
    Operations HOD must not bypass the Declaration-HOD-specific check below
    just by holding the HOD archetype somewhere else in the org."""
    if tenant is None:
        return False
    from apps.accounts.models import Membership
    m = Membership.objects.filter(user=user, tenant=tenant, status="active").first()
    return bool(m and m.role in ("owner", "admin"))


def is_declaration_hod(user, tenant):
    """Declaration-HOD-equivalent for `tenant`: holds the HOD archetype and
    is assigned to a tenant department whose category is "declaration".
    Ported from Thosmamis's ClearanceStatusService.is_declaration_department,
    adapted to Freightbase's Membership.archetype + DepartmentAssignment
    (Module 1 Phases A/D) instead of Thosmamis's job_title/department fields
    directly on User."""
    if not user.is_hod(tenant):
        return False
    try:
        assignment = user.department_assignment
    except Exception:
        return False
    return assignment.department.category == "declaration"


class CanActOnClearanceFile(BasePermission):
    """Gates start_workflow/advance/assign on ClearanceFileViewSet.

    Ported from Thosmamis's ClearanceStatusService.update_status: before a
    file has ever been assigned, only the Declaration HOD may act on it;
    once assigned, only the current holder (ClearanceFile.assigned_to) may.
    Freightbase has no FileTransfer history model (decision documented in
    docs/gap-closure/modules/03-operations-clearance/rules.md) -- assigned_to
    is the direct equivalent of Thosmamis's "current holder".

    Platform-admin and Owner/Admin are an added break-glass bypass, not
    present in Thosmamis's literal rule -- see design.md §1.
    """

    def has_object_permission(self, request, view, obj):
        user = request.user
        if getattr(user, "is_platform_admin", False):
            return True
        tenant = getattr(request, "tenant", None)
        if is_owner_or_admin(user, tenant):
            return True
        if obj.assigned_to_id is None:
            return is_declaration_hod(user, tenant)
        return obj.assigned_to_id == user.id

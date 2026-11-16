from rest_framework.permissions import BasePermission
from django.db import connection
from django_tenants.utils import get_public_schema_name


def _active_membership(request):
    """Active Membership for request.user on request.tenant, or None.

    Shared by the role-archetype permission classes below so each one
    doesn't repeat the same tenant-scoped query (and so they can't
    accidentally diverge on what "active" means) — see IsTenantMember above
    for why tenant scoping must be re-verified per request rather than
    trusted from the token alone.
    """
    if not (request.user and request.user.is_authenticated):
        return None
    tenant = getattr(request, "tenant", None)
    if not tenant:
        return None
    from apps.accounts.models import Membership
    return Membership.objects.filter(user=request.user, tenant=tenant, status="active").first()


class IsPlatformAdmin(BasePermission):
    def has_permission(self, request, view):
        u = request.user
        return bool(u and u.is_authenticated and getattr(u, "is_platform_admin", False))


class IsTenantMember(BasePermission):
    """Authenticated user who is an active member of the tenant this subdomain
    resolves to. Because the schema is chosen by the URL, membership MUST be
    verified here — otherwise a valid token could be pointed at another tenant's
    subdomain to read its data."""

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        # A Platform console session opens only the console, never a workspace.
        token = getattr(request, "auth", None)
        if token is not None and hasattr(token, "get") and token.get("scope") == "console":
            return False
        tenant = getattr(request, "tenant", None)
        if not tenant or connection.schema_name == get_public_schema_name():
            return False
        if tenant.schema_status != "ready":
            from apps.core.exceptions import WorkspaceNotReady
            raise WorkspaceNotReady(schema_status=tenant.schema_status)
        if tenant.status != "active":
            # Suspended from the Platform console: the workspace is closed to its members.
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("This workspace is suspended. Contact Shehena support to reactivate it.")
        if getattr(request.user, "is_platform_admin", False):
            return True
        from apps.accounts.models import Membership
        return Membership.objects.filter(user=request.user, tenant=tenant, status="active").exists()


def HasEntitlement(entitlement_code: str):
    """Factory returning a DRF permission gating a view on a feature
    entitlement for the request's tenant. Moving a feature between tiers is a
    data change (PlanEntitlement / TenantEntitlementOverride), never a code
    change — this permission is the single checkpoint that reads it.

    Usage: permission_classes = [IsAuthenticated, IsTenantMember, HasEntitlement("advanced_reporting")]
    """

    class _HasEntitlement(BasePermission):
        message = f"Your plan does not include the '{entitlement_code}' feature."

        def has_permission(self, request, view) -> bool:
            from apps.billing.services import has_entitlement
            tenant = getattr(request, "tenant", None)
            return bool(tenant) and has_entitlement(tenant, entitlement_code)

    return _HasEntitlement


class IsOwnerOrHOD(BasePermission):
    """Owner, Administrator, or HOD-archetype on the request's tenant.

    Mirrors Thosmamis's IsMDorHOD (core/permissions.py): MD's closest
    Freightbase analogue is Owner, and Admin is included alongside it since
    Freightbase treats owner/admin as one management tier (team invite,
    billing). Used for general branch/org/user management, not for
    money-movement approval — see IsHeadOfFinance for that.
    """

    def has_permission(self, request, view):
        if getattr(request.user, "is_platform_admin", False):
            return True
        m = _active_membership(request)
        return bool(m and (m.role in ("owner", "admin") or m.archetype == "hod"))


class IsFinance(BasePermission):
    """Head of Finance or Cashier on the request's tenant. Mirrors Thosmamis's
    IsAccountant (job_title in ['ACCOUNTS', 'CASHIER']). Approval of branch
    transactions stays on IsHeadOfFinance — cashiers can process payments
    without being the final approver."""

    def has_permission(self, request, view):
        if getattr(request.user, "is_platform_admin", False):
            return True
        m = _active_membership(request)
        return bool(m and m.archetype in ("finance", "cashier"))


class IsHeadOfFinance(BasePermission):
    """Sole gate for branch-transaction approve/reject (and other
    Finance-HOD-only approval actions). Kept as its own class rather than an
    alias of IsFinance so cashiers (`archetype=cashier`) can hold general
    finance access without approving money movement. See
    User.is_head_of_finance()."""

    def has_permission(self, request, view):
        if getattr(request.user, "is_platform_admin", False):
            return True
        m = _active_membership(request)
        return bool(m and m.archetype == "finance")

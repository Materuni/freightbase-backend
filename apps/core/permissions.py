from rest_framework.permissions import BasePermission
from django.db import connection
from django_tenants.utils import get_public_schema_name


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
        tenant = getattr(request, "tenant", None)
        if not tenant or connection.schema_name == get_public_schema_name():
            return False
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

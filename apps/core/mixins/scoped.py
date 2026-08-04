from rest_framework.exceptions import PermissionDenied


class TenantScopedMixin:
    """Tenant views: schema is already switched by JWTTenantMiddleware, so
    querysets are naturally isolated. Guarantees a tenant is present and makes
    DELETE a soft-delete project-wide."""

    def get_tenant(self):
        tenant = getattr(self.request, "tenant", None)
        if tenant is None:
            raise PermissionDenied("No tenant context on this request.")
        return tenant

    def perform_destroy(self, instance):
        instance.soft_delete(changed_by=self.request.user)

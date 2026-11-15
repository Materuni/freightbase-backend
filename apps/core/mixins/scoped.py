from rest_framework.exceptions import PermissionDenied

from apps.core.exceptions import WorkspaceNotReady
from apps.core.utils.audit import reset_current_user, set_current_user


class TenantScopedMixin:
    """Tenant views: schema is already switched by JWTTenantMiddleware, so
    querysets are naturally isolated. Guarantees a tenant is present and makes
    DELETE a soft-delete project-wide."""

    def get_tenant(self):
        tenant = getattr(self.request, "tenant", None)
        if tenant is None:
            raise PermissionDenied("No tenant context on this request.")
        if tenant.schema_status != "ready":
            raise WorkspaceNotReady(schema_status=tenant.schema_status)
        return tenant

    def initial(self, request, *args, **kwargs):
        tenant = getattr(request, "tenant", None)
        if tenant is not None and tenant.schema_status != "ready":
            raise WorkspaceNotReady(schema_status=tenant.schema_status)
        super().initial(request, *args, **kwargs)
        # Authenticated by now: audit fields (AuditedModel) stamp this user.
        self._audit_token = set_current_user(request.user)

    def finalize_response(self, request, response, *args, **kwargs):
        reset_current_user(getattr(self, "_audit_token", None))
        self._audit_token = None
        return super().finalize_response(request, response, *args, **kwargs)

    def perform_destroy(self, instance):
        instance.soft_delete(changed_by=self.request.user)

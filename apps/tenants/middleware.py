from django.db import connection
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from apps.tenants.models import Tenant


class JWTTenantMiddleware:
    """Resolve the tenant from the JWT `tenant_id` claim and switch the Postgres
    schema for the request. Replaces django-tenants' domain-based middleware so
    no subdomain infrastructure is needed. A request with no valid tenant claim
    stays on the public schema (login, platform admin)."""

    def __init__(self, get_response):
        self.get_response = get_response
        self._jwt = JWTAuthentication()

    def __call__(self, request):
        request.tenant = None
        tenant_id = self._tenant_id(request)
        if tenant_id:
            tenant = Tenant.objects.filter(pk=tenant_id, status="active").first()
            if tenant:
                request.tenant = tenant
                connection.set_tenant(tenant)
            else:
                connection.set_schema_to_public()
        else:
            connection.set_schema_to_public()
        try:
            return self.get_response(request)
        finally:
            connection.set_schema_to_public()

    def _tenant_id(self, request):
        header = self._jwt.get_header(request)
        if header is None:
            return None
        raw = self._jwt.get_raw_token(header)
        if raw is None:
            return None
        try:
            return self._jwt.get_validated_token(raw).get("tenant_id")
        except (InvalidToken, TokenError):
            return None

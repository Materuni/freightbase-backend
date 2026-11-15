"""Local-dev-only tenant resolution for running against a remote database.

A remote DB (e.g. Neon `shehena_test`) stores its deployed domains
(`shehena.co.tz`, `acme.shehena.co.tz`, ...), but a local browser hits
`localhost` and `acme.localhost`. This middleware keeps django-tenants'
exact-match lookup and only adds a fallback when nothing matches:

    localhost        -> the public tenant
    acme.localhost   -> whichever tenant owns a domain starting with "acme."

Read-only: nothing is written to the database.

Enabled ONLY when DEBUG is on and DEV_LOCALHOST_TENANT_ALIAS=True, which
start_dev_with_remote_db.sh sets. See freightbase/settings/development.py.
Production settings never reference this module.
"""
from django_tenants.middleware.main import TenantMainMiddleware
from django_tenants.utils import get_public_schema_name, get_tenant_model

LOCAL_HOSTS = {"localhost", "127.0.0.1"}


class LocalhostAliasTenantMiddleware(TenantMainMiddleware):
    def get_tenant(self, domain_model, hostname):
        try:
            return super().get_tenant(domain_model, hostname)
        except domain_model.DoesNotExist:
            if hostname in LOCAL_HOSTS:
                return get_tenant_model().objects.get(schema_name=get_public_schema_name())
            if hostname.endswith(".localhost"):
                label = hostname.split(".", 1)[0]
                domain = (
                    domain_model.objects.select_related("tenant")
                    .filter(domain__istartswith=f"{label}.")
                    .order_by("-is_primary")
                    .first()
                )
                if domain is not None:
                    return domain.tenant
            raise

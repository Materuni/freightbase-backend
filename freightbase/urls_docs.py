"""Schema catalog only — never ROOT_URLCONF or PUBLIC_SCHEMA_URLCONF.

Unions public-schema and tenant-schema API routes so apex Swagger lists
the full contract. Overlapping auth paths (invite, check-subdomain,
workspace-host, workspace-status) are taken from the public urlconf only.

Keep SCHEMA_API_MODULES in lockstep with every include() under api/ in
urls.py and urls_public.py — apps.core.tests.test_schema guards that.
"""
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.accounts import urls as accounts_urls
from apps.accounts import urls_public as accounts_urls_public

# Every include() under api/ in urls.py / urls_public.py must appear here.
# apps.accounts.urls is mounted as a tenant-only subset (see below).
SCHEMA_API_MODULES = (
    "apps.accounts.urls_public",
    "apps.accounts.urls",
    "apps.branches.urls",
    "apps.departments.urls",
    "apps.directory.urls",
    "apps.fleet.urls",
    "apps.transportation.urls",
    "apps.clearance.urls",
    "apps.finance.urls",
    "apps.fuel.urls",
    "apps.analytics.urls",
    "apps.notifications.urls",
    "apps.bond.urls",
    "apps.cash.urls",
    "apps.documents.urls",
    "apps.letters.urls",
    "apps.sequences.urls",
    "apps.billing.urls_public",
    "apps.billing.urls",
    "apps.console.urls",
)

_public_auth_names = {
    p.name for p in accounts_urls_public.urlpatterns if getattr(p, "name", None)
}
_tenant_auth_only = [
    p for p in accounts_urls.urlpatterns
    if getattr(p, "name", None) not in _public_auth_names
]

schema_view_patterns = [
    path("api/schema/", SpectacularAPIView.as_view(urlconf="freightbase.urls_docs"), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]

urlpatterns = [
    path("api/v1/auth/", include("apps.accounts.urls_public")),
    path("api/v1/auth/", include((_tenant_auth_only, "accounts"))),
    path("api/v1/", include("apps.branches.urls")),
    path("api/v1/", include("apps.departments.urls")),
    path("api/v1/", include("apps.directory.urls")),
    path("api/v1/", include("apps.fleet.urls")),
    path("api/v1/", include("apps.transportation.urls")),
    path("api/v1/", include("apps.clearance.urls")),
    path("api/v1/", include("apps.finance.urls")),
    path("api/v1/", include("apps.fuel.urls")),
    path("api/v1/", include("apps.analytics.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.bond.urls")),
    path("api/v1/", include("apps.cash.urls")),
    path("api/v1/", include("apps.documents.urls")),
    path("api/v1/", include("apps.letters.urls")),
    path("api/v1/", include("apps.sequences.urls")),
    path("api/v1/", include("apps.billing.urls_public")),
    path("api/v1/billing/", include("apps.billing.urls")),
    path("api/v1/console/", include("apps.console.urls")),
]

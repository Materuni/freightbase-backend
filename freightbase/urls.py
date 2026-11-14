from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse

from freightbase.urls_docs import schema_view_patterns


def health(_r):
    from django.db import connection
    return JsonResponse({"status": "ok", "tenant": connection.schema_name})


urlpatterns = [
    path("health/", health),
    # Django admin operates on whatever schema TenantMainMiddleware has
    # switched to — mounted here too (not just on the apex urlconf) so a
    # platform admin can browse a specific tenant's own data (clients,
    # trips, bond files, ...) by visiting that tenant's subdomain. Gated by
    # the same is_staff/is_superuser check as the apex admin; ordinary
    # tenant members can't log in here since those flags aren't set for them.
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls")),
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
    path("api/v1/", include("apps.billing.urls_public")),  # GET /plans/ — also readable from a tenant subdomain
    path("api/v1/billing/", include("apps.billing.urls")),
    *schema_view_patterns,
]

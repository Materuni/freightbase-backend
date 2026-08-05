from django.urls import path, include
from django.http import JsonResponse


def health(_r):
    from django.db import connection
    return JsonResponse({"status": "ok", "tenant": connection.schema_name})


urlpatterns = [
    path("health/", health),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.directory.urls")),
    path("api/v1/", include("apps.fleet.urls")),
    path("api/v1/", include("apps.operations.urls")),
    path("api/v1/", include("apps.finance.urls")),
    path("api/v1/", include("apps.fuel.urls")),
    path("api/v1/", include("apps.analytics.urls")),
    path("api/v1/notifications/", include("apps.notifications.urls")),
    path("api/v1/", include("apps.bond.urls")),
    path("api/v1/", include("apps.cash.urls")),
    path("api/v1/", include("apps.documents.urls")),
    path("api/v1/", include("apps.letters.urls")),
    path("api/v1/", include("apps.billing.urls_public")),  # GET /plans/ — also readable from a tenant subdomain
    path("api/v1/billing/", include("apps.billing.urls")),
]

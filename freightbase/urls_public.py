from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from django.views.generic import TemplateView

from freightbase.urls_docs import schema_view_patterns


def health(_r):
    return JsonResponse({"status": "ok", "scope": "public"})


urlpatterns = [
    path("", TemplateView.as_view(template_name="landing.html"), name="landing"),
    path("health/", health),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls_public")),
    path("api/v1/", include("apps.billing.urls_public")),
    # Platform console API: only on the apex/public host, never on a workspace.
    path("api/v1/console/", include("apps.console.urls")),
    *schema_view_patterns,
]

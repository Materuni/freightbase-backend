from django.contrib import admin
from django.urls import path, include
from django.http import JsonResponse
from django.views.generic import TemplateView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView


def health(_r):
    return JsonResponse({"status": "ok", "scope": "public"})


urlpatterns = [
    path("", TemplateView.as_view(template_name="landing.html"), name="landing"),
    path("health/", health),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("apps.accounts.urls_public")),
    path("api/v1/", include("apps.billing.urls_public")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
]

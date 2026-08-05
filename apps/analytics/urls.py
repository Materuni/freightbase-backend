from django.urls import path
from rest_framework.routers import DefaultRouter
from apps.analytics.views import AnalyticsView, ReportTypesView, ReportJobViewSet

app_name = "analytics"
router = DefaultRouter()
router.register("reports", ReportJobViewSet, basename="report_job")
urlpatterns = [
    path("analytics/", AnalyticsView.as_view(), name="analytics"),
    path("report-types/", ReportTypesView.as_view(), name="report_types"),
] + router.urls

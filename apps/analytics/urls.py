from django.urls import path
from apps.analytics.views import AnalyticsView

app_name = "analytics"
urlpatterns = [path("analytics/", AnalyticsView.as_view(), name="analytics")]

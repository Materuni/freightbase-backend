from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView

from apps.console import views

app_name = "console"
urlpatterns = [
    path("login/", views.ConsoleLoginView.as_view(), name="login"),
    path("refresh/", TokenRefreshView.as_view(), name="refresh"),
    path("me/", views.ConsoleMeView.as_view(), name="me"),
    path("overview/", views.OverviewView.as_view(), name="overview"),
    path("workspaces/", views.WorkspaceListView.as_view(), name="workspaces"),
    path("workspaces/<uuid:pk>/", views.WorkspaceDetailView.as_view(), name="workspace"),
    path("workspaces/<uuid:pk>/<slug:action>/", views.WorkspaceActionView.as_view(), name="workspace_action"),
    path("payments/", views.PaymentListView.as_view(), name="payments"),
    path("plans/", views.PlanListView.as_view(), name="plans"),
    path("activity/", views.ActivityView.as_view(), name="activity"),
]

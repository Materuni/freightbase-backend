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
    # phase 2
    path("plans/manage/", views.PlanManageView.as_view(), name="plans_manage"),
    path("plans/manage/<slug:code>/", views.PlanEditView.as_view(), name="plan_edit"),
    path("plans/manage/<slug:code>/<slug:action>/", views.PlanEditView.as_view(), name="plan_action"),
    path("settings/payments/", views.PaymentSettingsView.as_view(), name="payment_settings"),
    path("checkouts/", views.CheckoutListView.as_view(), name="checkouts"),
    path("checkouts/<uuid:pk>/", views.CheckoutDetailView.as_view(), name="checkout"),
    path("webhooks/", views.WebhookLogView.as_view(), name="webhooks"),
    path("settings/trial/", views.TrialSettingView.as_view(), name="trial_setting"),
    path("users/", views.UserSearchView.as_view(), name="users"),
    path("users/<uuid:pk>/<slug:action>/", views.UserActionView.as_view(), name="user_action"),
    path("team/", views.TeamView.as_view(), name="team"),
    path("team/invites/", views.TeamInviteView.as_view(), name="team_invite"),
    path("team/invites/<uuid:pk>/<slug:action>/", views.TeamInviteView.as_view(), name="team_invite_action"),
    path("team/<uuid:pk>/", views.TeamMemberView.as_view(), name="team_member"),
    path("invites/lookup/", views.InviteLookupView.as_view(), name="invite_lookup"),
    path("invites/accept/", views.InviteAcceptView.as_view(), name="invite_accept"),
]

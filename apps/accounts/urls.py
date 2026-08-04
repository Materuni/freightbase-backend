from django.urls import path
from apps.accounts.views.auth import LoginView, RefreshView, MeView, HandoffLoginView, MyWorkspacesView
from apps.accounts.views.team import TeamView, TeamMemberView

app_name = "accounts"
urlpatterns = [
    path("login/", LoginView.as_view(), name="login"),
    path("handoff/", HandoffLoginView.as_view(), name="handoff_login"),
    path("refresh/", RefreshView.as_view(), name="refresh"),
    path("me/", MeView.as_view(), name="me"),
    path("workspaces/", MyWorkspacesView.as_view(), name="my_workspaces"),
    path("team/", TeamView.as_view(), name="team"),
    path("team/<uuid:pk>/", TeamMemberView.as_view(), name="team_member"),
]

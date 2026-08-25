from django.urls import path
from apps.accounts.views.auth import (
    LoginView, RefreshView, MeView, HandoffLoginView, MyWorkspacesView,
    LogoutView, PasswordResetRequestView, PasswordResetConfirmView, VerifyTokenView,
    CheckSubdomainView,
    WorkspaceHostView,
)
from apps.accounts.views.onboarding import WorkspaceStatusView, WorkspaceSetupView, SuggestSubdomainsView
from apps.accounts.views.invite import InvitePreviewView, InviteAcceptView
from apps.accounts.views.team import TeamView, TeamMemberView, TeamInviteView
from apps.accounts.views.user_management import (
    ChangePasswordView, UserRoleOptionsView, UsersByDepartmentView, UserBulkUpdateView,
)

app_name = "accounts"
urlpatterns = [
    path("login/", LoginView.as_view(), name="login"),
    path("handoff/", HandoffLoginView.as_view(), name="handoff_login"),
    path("refresh/", RefreshView.as_view(), name="refresh"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("password-reset/", PasswordResetRequestView.as_view(), name="password_reset"),
    path("password-reset/confirm/", PasswordResetConfirmView.as_view(), name="password_reset_confirm"),
    path("verify-token/", VerifyTokenView.as_view(), name="verify_token"),
    path("change-password/", ChangePasswordView.as_view(), name="change_password"),
    path("me/", MeView.as_view(), name="me"),
    path("workspace-status/", WorkspaceStatusView.as_view(), name="workspace_status"),
    path("workspace/", WorkspaceSetupView.as_view(), name="workspace_setup"),
    path("suggest-subdomains/", SuggestSubdomainsView.as_view(), name="suggest_subdomains"),
    path("check-subdomain/", CheckSubdomainView.as_view(), name="check_subdomain"),
    path("workspace-host/", WorkspaceHostView.as_view(), name="workspace_host"),
    path("workspaces/", MyWorkspacesView.as_view(), name="my_workspaces"),
    path("invite/", InvitePreviewView.as_view(), name="invite_preview"),
    path("invite/accept/", InviteAcceptView.as_view(), name="invite_accept"),
    path("team/", TeamView.as_view(), name="team"),
    path("team/invites/<uuid:pk>/", TeamInviteView.as_view(), name="team_invite"),
    path("team/<uuid:pk>/", TeamMemberView.as_view(), name="team_member"),
    path("team/bulk-update/", UserBulkUpdateView.as_view(), name="team_bulk_update"),
    path("team/role-options/", UserRoleOptionsView.as_view(), name="team_role_options"),
    path("team/by-department/<uuid:department_id>/", UsersByDepartmentView.as_view(), name="team_by_department"),
]

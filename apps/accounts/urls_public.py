from django.urls import path
from apps.accounts.views.auth import RegisterTenantView, ResolveWorkspaceView, CheckSubdomainView, WorkspaceHostView
from apps.accounts.views.onboarding import (
    OTPRequestView, OTPVerifyView, OnboardingCompleteView, WorkspaceStatusView,
)
from apps.accounts.views.invite import InvitePreviewView, InviteAcceptView

app_name = "accounts_public"
urlpatterns = [
    path("register/", RegisterTenantView.as_view(), name="register_tenant"),
    path("resolve/", ResolveWorkspaceView.as_view(), name="resolve_workspace"),
    path("check-subdomain/", CheckSubdomainView.as_view(), name="check_subdomain"),
    path("workspace-host/", WorkspaceHostView.as_view(), name="workspace_host"),
    path("otp/request/", OTPRequestView.as_view(), name="otp_request"),
    path("otp/verify/", OTPVerifyView.as_view(), name="otp_verify"),
    path("onboarding/complete/", OnboardingCompleteView.as_view(), name="onboarding_complete"),
    path("workspace-status/", WorkspaceStatusView.as_view(), name="workspace_status"),
    path("invite/", InvitePreviewView.as_view(), name="invite_preview"),
    path("invite/accept/", InviteAcceptView.as_view(), name="invite_accept"),
]

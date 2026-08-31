"""OpenAPI helpers for accounts views — request/response shapes AutoSchema
cannot infer from hand-built APIView bodies."""
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers

TAG_AUTH_PUBLIC = "Auth (public)"
TAG_AUTH_TENANT = "Auth (tenant)"


class DetailResponse(serializers.Serializer):
    detail = serializers.CharField()


class TenantRef(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    schema = serializers.CharField()


class RegisterResponse(serializers.Serializer):
    onboarding_token = serializers.CharField(
        help_text="JWT for the onboarding session. Send as Bearer on OTP and onboarding/complete. Not a workspace access token.",
    )
    onboarding_step = serializers.CharField()
    workspace_status = serializers.CharField()
    subdomain = serializers.CharField()
    tenant = TenantRef()


class WorkspaceHandoff(serializers.Serializer):
    tenant_id = serializers.UUIDField()
    tenant_name = serializers.CharField()
    domain = serializers.CharField()
    role = serializers.CharField()
    code = serializers.CharField()


class ResolveResponse(serializers.Serializer):
    workspaces = WorkspaceHandoff(many=True)


class SubdomainCheckResponse(serializers.Serializer):
    subdomain = serializers.CharField()
    available = serializers.BooleanField()
    reason = serializers.CharField()
    preview_domain = serializers.CharField(required=False)


SUBDOMAIN_VALUE_PARAM = OpenApiParameter(
    name="value",
    type=str,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Workspace subdomain label to check for availability.",
)


class WorkspaceHostResponse(serializers.Serializer):
    found = serializers.BooleanField()
    subdomain = serializers.CharField(required=False)
    workspace_domain = serializers.CharField(required=False)
    tenant_name = serializers.CharField(required=False)


WORKSPACE_HOST_SUBDOMAIN_PARAM = OpenApiParameter(
    name="subdomain",
    type=str,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Workspace subdomain to resolve. Optional when called on a tenant host.",
)

OTP_THROTTLE_NOTE = (
    "Requires the onboarding JWT from register (Authorization: Bearer). "
    "Throttled: 3 requests/min for request, 10/min for verify."
)


class OTPVerifiedResponse(serializers.Serializer):
    detail = serializers.CharField()
    phone = serializers.CharField()


class OnboardingCompleteResponse(serializers.Serializer):
    handoff_code = serializers.CharField()
    subdomain = serializers.CharField()
    workspace_domain = serializers.CharField()
    workspace_status = serializers.CharField()


class WorkspaceStatusResponse(serializers.Serializer):
    schema_status = serializers.CharField()
    subdomain = serializers.CharField()
    workspace_domain = serializers.CharField()
    company_name = serializers.CharField()
    company_size = serializers.CharField()
    needs_company_setup = serializers.BooleanField()


class HandoffRequest(serializers.Serializer):
    code = serializers.CharField(help_text="One-time code from resolve, onboarding/complete, or invite/accept.")


class TenantSessionResponse(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    email = serializers.EmailField()
    tenant = TenantRef()
    role = serializers.CharField()
    archetype = serializers.CharField()


class RefreshRequest(serializers.Serializer):
    refresh = serializers.CharField()


class RefreshResponse(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()


class MeResponse(serializers.Serializer):
    email = serializers.EmailField()
    first_name = serializers.CharField()
    last_name = serializers.CharField()
    phone = serializers.CharField(allow_null=True)
    display_name = serializers.CharField()
    is_platform_admin = serializers.BooleanField()
    tenant = TenantRef(allow_null=True)
    role = serializers.CharField(allow_null=True)
    archetype = serializers.CharField(allow_null=True)
    job_category_id = serializers.UUIDField(allow_null=True)
    job_category_name = serializers.CharField(allow_null=True)
    membership_status = serializers.CharField(allow_null=True)
    schema_status = serializers.CharField(allow_null=True)


class InvitePreviewResponse(serializers.Serializer):
    email = serializers.EmailField()
    tenant_name = serializers.CharField()
    role = serializers.CharField()
    expires_at = serializers.DateTimeField()
    needs_account = serializers.BooleanField()


INVITE_CODE_PARAM = OpenApiParameter(
    name="code",
    type=str,
    location=OpenApiParameter.QUERY,
    required=True,
    description="Invite code from the invitation link.",
)


class InviteAcceptTenant(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()


class InviteAcceptResponse(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.CharField()
    subdomain = serializers.CharField()
    workspace_domain = serializers.CharField()
    handoff_code = serializers.CharField()
    tenant = InviteAcceptTenant()


class LogoutRequest(serializers.Serializer):
    refresh = serializers.CharField()


class PasswordResetRequest(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmRequest(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField()


class ChangePasswordRequest(serializers.Serializer):
    current_password = serializers.CharField()
    new_password = serializers.CharField()
    new_password_confirm = serializers.CharField(required=False)


class VerifyTokenResponse(serializers.Serializer):
    valid = serializers.BooleanField()
    email = serializers.EmailField()


class MyWorkspaceHandoff(WorkspaceHandoff):
    is_current = serializers.BooleanField()


class MyWorkspacesResponse(serializers.Serializer):
    workspaces = MyWorkspaceHandoff(many=True)


class SubdomainSuggestionsResponse(serializers.Serializer):
    suggestions = serializers.ListField(child=serializers.CharField())


COMPANY_NAME_PARAM = OpenApiParameter(
    name="company_name",
    type=str,
    location=OpenApiParameter.QUERY,
    required=False,
    description="Company name to derive subdomain suggestions from.",
)


class ChangePlanRequest(serializers.Serializer):
    plan_code = serializers.CharField()

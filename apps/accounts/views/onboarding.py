from django.conf import settings
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts.models import LoginHandoff
from apps.accounts.permissions import IsOnboardingSession
from apps.accounts.serializers import OTPRequestSerializer, OTPVerifySerializer, OnboardingWorkspaceSerializer
from apps.accounts.services.phone import VERIFIED_PHONE_TAKEN, phone_already_verified
from apps.accounts.services.otp import send_registration_otp, verify_registration_otp
from apps.accounts.services.workspace import apply_workspace_update, workspace_status_payload
from apps.accounts.tokens import get_onboarding_tenant
from apps.core.permissions import IsOwnerOrHOD


class OTPRequestView(APIView):
    permission_classes = [IsAuthenticated, IsOnboardingSession]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_request"

    def post(self, request):
        serializer = OTPRequestSerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)
        try:
            send_registration_otp(serializer.validated_data["phone"], exclude_user=request.user)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({"detail": "Verification code sent."})


class OTPVerifyView(APIView):
    permission_classes = [IsAuthenticated, IsOnboardingSession]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "otp_verify"

    def post(self, request):
        serializer = OTPVerifySerializer(data=request.data, context={"user": request.user})
        serializer.is_valid(raise_exception=True)
        phone = serializer.validated_data["phone"]
        try:
            verify_registration_otp(phone, serializer.validated_data["code"], exclude_user=request.user)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        if phone_already_verified(phone, exclude_user=request.user):
            return Response({"detail": VERIFIED_PHONE_TAKEN}, status=status.HTTP_400_BAD_REQUEST)

        request.user.phone = phone
        request.user.phone_verified_at = timezone.now()
        request.user.save(update_fields=["phone", "phone_verified_at"])

        tenant = get_onboarding_tenant(request)
        if tenant is not None:
            tenant.contact_phone = phone
            tenant.save(update_fields=["contact_phone"])

        return Response({"detail": "Phone verified.", "phone": phone})


class OnboardingCompleteView(APIView):
    permission_classes = [IsAuthenticated, IsOnboardingSession]

    def post(self, request):
        if request.user.phone_verified_at is None:
            return Response({"detail": "Phone verification is required before entering your workspace."},
                            status=status.HTTP_400_BAD_REQUEST)

        tenant = get_onboarding_tenant(request)
        if tenant is None:
            return Response({"detail": "Invalid onboarding session."}, status=status.HTTP_400_BAD_REQUEST)

        domain_row = tenant.domains.filter(is_primary=True).first()
        if domain_row is None:
            return Response({"detail": "Workspace domain is not configured."}, status=status.HTTP_400_BAD_REQUEST)

        handoff = LoginHandoff.issue(request.user, tenant)
        subdomain = domain_row.domain.split(".")[0]
        return Response({
            "handoff_code": handoff.code,
            "subdomain": subdomain,
            "workspace_domain": domain_row.domain,
            "workspace_status": tenant.schema_status,
        })


class WorkspaceStatusView(APIView):
    """Poll tenant schema provisioning and company setup state."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            tenant = get_onboarding_tenant(request)
        if tenant is None:
            return Response({"detail": "No workspace context."}, status=status.HTTP_400_BAD_REQUEST)
        return Response(workspace_status_payload(tenant))


class WorkspaceSetupView(APIView):
    """Post-login company name and subdomain customization (dashboard prompt)."""

    permission_classes = [IsAuthenticated, IsOwnerOrHOD]

    def patch(self, request):
        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return Response({"detail": "No workspace context."}, status=status.HTTP_400_BAD_REQUEST)

        serializer = OnboardingWorkspaceSerializer(data=request.data, partial=True, context={"tenant": tenant})
        serializer.is_valid(raise_exception=True)
        return Response(apply_workspace_update(tenant, serializer.validated_data, user=request.user))


class SuggestSubdomainsView(APIView):
    """Suggest available workspace addresses derived from a company name."""

    permission_classes = [IsAuthenticated, IsOwnerOrHOD]

    def get(self, request):
        from apps.tenants import subdomains

        tenant = getattr(request, "tenant", None)
        if tenant is None:
            return Response({"detail": "No workspace context."}, status=status.HTTP_400_BAD_REQUEST)

        company_name = request.query_params.get("company_name", "").strip()
        if len(company_name) < 2:
            return Response({"suggestions": []})

        domain_row = tenant.domains.filter(is_primary=True).first()
        exclude = request.query_params.get("exclude") or (
            domain_row.domain.split(".")[0] if domain_row else None
        )
        suggestions = subdomains.suggest_from_company_name(
            company_name,
            exclude_subdomain=exclude or None,
        )
        return Response({"suggestions": suggestions})

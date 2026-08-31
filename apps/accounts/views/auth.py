from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from drf_spectacular.utils import extend_schema

from apps.accounts.schema import (
    TAG_AUTH_PUBLIC, TAG_AUTH_TENANT,
    DetailResponse, RegisterResponse, ResolveResponse,
    SubdomainCheckResponse, SUBDOMAIN_VALUE_PARAM,
    WorkspaceHostResponse, WORKSPACE_HOST_SUBDOMAIN_PARAM,
    HandoffRequest, TenantSessionResponse,
    RefreshRequest, RefreshResponse, MeResponse,
    LogoutRequest, PasswordResetRequest, PasswordResetConfirmRequest,
    VerifyTokenResponse, MyWorkspacesResponse,
)
from apps.accounts.serializers import LoginSerializer, TenantRegistrationSerializer, ResolveWorkspaceSerializer, UpdateProfileSerializer, build_me_payload
from apps.accounts.models import Membership, LoginHandoff, User


class RegisterTenantView(APIView):
    """Public self-service tenant sign-up (served on the apex)."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Register a new workspace",
        description=(
            "Public apex. Creates the tenant and owner, returns an onboarding JWT "
            "(not a workspace access token). Next: OTP request/verify, then onboarding/complete."
        ),
        request=TenantRegistrationSerializer,
        responses={201: RegisterResponse},
    )
    def post(self, request):
        s = TenantRegistrationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(s.save(), status=status.HTTP_201_CREATED)


class CheckSubdomainView(APIView):
    """Live availability check for the register page's subdomain field —
    lets a user see exactly what their workspace URL will be before signing up."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Check subdomain availability",
        parameters=[SUBDOMAIN_VALUE_PARAM],
        responses={200: SubdomainCheckResponse},
    )
    def get(self, request):
        from django.conf import settings
        from apps.tenants import subdomains

        raw = request.query_params.get("value", "")
        sub = subdomains.normalize(raw)
        if not sub:
            return Response({"subdomain": "", "available": False, "reason": "Type a workspace name."})
        available, reason = subdomains.check(sub)
        return Response({
            "subdomain": sub,
            "available": available,
            "reason": reason,
            "preview_domain": f"{sub}.{settings.BASE_DOMAIN}",
        })


class WorkspaceHostView(APIView):
    """Tell the frontend whether a workspace subdomain is active.

    Used on tenant /login and /register pages so a stale registration URL
    (e.g. muniko7f2e176e.localhost after rename) can show "sign in from the
    main site" instead of "create a workspace". Runs on the public schema."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Resolve whether a workspace host is active",
        parameters=[WORKSPACE_HOST_SUBDOMAIN_PARAM],
        responses={200: WorkspaceHostResponse},
    )
    def get(self, request):
        from django.conf import settings
        from django_tenants.utils import get_public_schema_name
        from apps.tenants import subdomains
        from apps.tenants.models import Domain

        tenant = getattr(request, "tenant", None)
        if tenant is not None and tenant.schema_name != get_public_schema_name():
            domain_row = tenant.domains.filter(is_primary=True).first()
            subdomain = domain_row.domain.split(".")[0] if domain_row else ""
            return Response({
                "found": True,
                "subdomain": subdomain,
                "workspace_domain": domain_row.domain if domain_row else "",
                "tenant_name": tenant.name,
            })

        raw = (request.query_params.get("subdomain") or "").strip()
        sub = subdomains.normalize(raw)
        if not sub:
            return Response({"found": False})

        domain_name = f"{sub}.{settings.BASE_DOMAIN}"
        domain_row = (
            Domain.objects.filter(domain=domain_name, tenant__status="active")
            .select_related("tenant")
            .first()
        )
        if domain_row is None:
            return Response({"found": False, "subdomain": sub})

        return Response({
            "found": True,
            "subdomain": sub,
            "workspace_domain": domain_row.domain,
            "tenant_name": domain_row.tenant.name,
        })


class ResolveWorkspaceView(APIView):
    """Apex sign-in, step one (public schema): verify email/password and
    return the list of workspaces this user can enter, each with a one-time
    handoff code. The frontend redirects to the right subdomain (auto if
    there's exactly one) to complete sign-in via HandoffLoginView."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Resolve workspaces for an existing account",
        description=(
            "Public apex. Verifies email/password and returns one-time handoff codes. "
            "Complete sign-in on the tenant host via POST /api/v1/auth/handoff/."
        ),
        request=ResolveWorkspaceSerializer,
        responses={200: ResolveResponse, 403: DetailResponse},
    )
    def post(self, request):
        s = ResolveWorkspaceSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        workspaces = s.save()
        if not workspaces:
            return Response({"detail": "This account has no workspace access."}, status=status.HTTP_403_FORBIDDEN)
        return Response({"workspaces": workspaces})


class HandoffLoginView(APIView):
    """Apex sign-in, step two (tenant subdomain): exchange a one-time handoff
    code for a normal tenant-scoped session, completing sign-in on this
    subdomain. Response shape matches LoginView so the frontend handles both
    identically."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Exchange a handoff code for a tenant session",
        description="Tenant subdomain. Response shape matches login so the client can treat both the same.",
        request=HandoffRequest,
        responses={200: TenantSessionResponse, 400: DetailResponse, 403: DetailResponse},
    )
    def post(self, request):
        code = request.data.get("code")
        tenant = getattr(request, "tenant", None)
        if not code or tenant is None:
            return Response({"detail": "Invalid sign-in link."}, status=status.HTTP_400_BAD_REQUEST)

        handoff = LoginHandoff.objects.filter(code=code, tenant=tenant).select_related("user").first()
        if handoff is None or not handoff.is_valid:
            if handoff is not None:
                handoff.delete()
            return Response({"detail": "This sign-in link has expired. Please sign in again."}, status=status.HTTP_400_BAD_REQUEST)

        user = handoff.user
        handoff.delete()  # single-use

        membership = Membership.objects.filter(user=user, tenant=tenant, status="active").first()
        if membership is None:
            return Response({"detail": "You do not have access to this workspace."}, status=status.HTTP_403_FORBIDDEN)

        refresh = RefreshToken.for_user(user)
        refresh["is_platform_admin"] = user.is_platform_admin
        return Response({
            "access": str(refresh.access_token),
            "refresh": str(refresh),
            "email": user.email,
            "tenant": {"id": str(tenant.id), "name": tenant.name, "schema": tenant.schema_name},
            "role": membership.role,
            "archetype": membership.archetype,
        })


@extend_schema(
    tags=[TAG_AUTH_TENANT],
    summary="Sign in on a tenant workspace",
    description="Tenant subdomain. Email + password. Returns JWT access/refresh plus role and archetype.",
    request=LoginSerializer,
    responses={200: TenantSessionResponse},
)
class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    permission_classes = [AllowAny]


@extend_schema(
    tags=[TAG_AUTH_TENANT],
    summary="Refresh a tenant session",
    request=RefreshRequest,
    responses={200: RefreshResponse},
)
class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Current user",
        responses={200: MeResponse},
    )
    def get(self, request):
        tenant = getattr(request, "tenant", None)
        return Response(build_me_payload(request.user, tenant))

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Update current user profile",
        request=UpdateProfileSerializer,
        responses={200: MeResponse},
    )
    def patch(self, request):
        tenant = getattr(request, "tenant", None)
        s = UpdateProfileSerializer(request.user, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        s.save()
        return Response(build_me_payload(request.user, tenant))


class MyWorkspacesView(APIView):
    """List every active workspace the signed-in user belongs to, each with a
    fresh one-time handoff code — powers the in-app workspace switcher. Unlike
    ResolveWorkspaceView this needs no password: the caller is already
    authenticated (a valid token proves identity), just not necessarily on the
    tenant they want to jump to."""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="List workspaces for the signed-in user",
        responses={200: MyWorkspacesResponse},
    )
    def get(self, request):
        current_tenant = getattr(request, "tenant", None)
        memberships = Membership.objects.select_related("tenant").filter(user=request.user, status="active")
        workspaces = []
        for m in memberships:
            if m.tenant.status != "active":
                continue
            domain = m.tenant.domains.filter(is_primary=True).first()
            if domain is None:
                continue
            handoff = LoginHandoff.issue(request.user, m.tenant)
            workspaces.append({
                "tenant_id": str(m.tenant.id),
                "tenant_name": m.tenant.name,
                "domain": domain.domain,
                "role": m.role,
                "code": handoff.code,
                "is_current": bool(current_tenant and m.tenant_id == current_tenant.id),
            })
        return Response({"workspaces": workspaces})


class LogoutView(APIView):
    """Blacklist the refresh token, ending the session server-side (not just
    discarded client-side — phases.md's Phase D explicitly calls for the
    real thing). Best-effort on the blacklist call itself: an already-
    invalid/expired/reused token still gets treated as a successful logout,
    since the client's actual goal (end up logged out) is achieved either
    way — matching Thosmamis's same reasoning for this specific endpoint."""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Log out and blacklist the refresh token",
        request=LogoutRequest,
        responses={200: DetailResponse, 400: DetailResponse},
    )
    def post(self, request):
        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response({"detail": "refresh is required."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            RefreshToken(refresh_token).blacklist()
        except TokenError:
            pass
        return Response({"detail": "Logged out."}, status=status.HTTP_200_OK)


class PasswordResetRequestView(APIView):
    """Real implementation, unlike Thosmamis's (see
    docs/gap-closure/modules/01-accounts-branches/memory.md's 2026-08-09
    finding: Thosmamis's version is a TODO-stub that never generates a
    token or sends anything). Uses Django's stateless
    PasswordResetTokenGenerator — no new model needed, the token is a
    salted hash over the user's pk/password-hash/last_login, so it self-
    invalidates once used or once the password changes.

    Delivery: **not** the in-app notification system (`apps.notifications`)
    — that model is tenant-scoped, and this endpoint runs on the public
    apex, before any tenant schema is selected (same territory as
    `ResolveWorkspaceView`/registration); there is no single tenant schema
    to write a Notification into, and a user with several tenant
    memberships has no single "right" one to pick either. With no
    `EMAIL_BACKEND` configured anywhere in this project (a real, separate
    infrastructure gap — not something to paper over here), the token is
    logged server-side instead — *not* returned in the response, which
    would let an attacker distinguish a registered email from an
    unregistered one by whether the response carries a token (defeating
    the whole point of the uniform response below). This is a deliberate,
    temporary stand-in for "email the user a link"; swap the log line for
    an actual email send the moment `EMAIL_BACKEND` exists."""
    permission_classes = [AllowAny]

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Request a password reset",
        request=PasswordResetRequest,
        responses={200: DetailResponse},
    )
    def post(self, request):
        import logging
        logger = logging.getLogger(__name__)

        email = str(request.data.get("email", "")).strip()
        user = User.objects.filter(email__iexact=email).first() if email else None
        if user is not None:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = PasswordResetTokenGenerator().make_token(user)
            logger.info("Password reset requested for user %s: uid=%s token=%s", user.pk, uid, token)
        # Always the same response, whether or not the email matched --
        # don't let response shape leak which emails have accounts here.
        return Response({"detail": "If an account exists with this email, reset instructions have been sent."})


class PasswordResetConfirmView(APIView):
    """Actually changes the password, unlike Thosmamis's stub — see
    PasswordResetRequestView's docstring."""
    permission_classes = [AllowAny]

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Confirm a password reset",
        request=PasswordResetConfirmRequest,
        responses={200: DetailResponse, 400: DetailResponse},
    )
    def post(self, request):
        uidb64 = request.data.get("uid")
        token = request.data.get("token")
        new_password = request.data.get("new_password")
        if not (uidb64 and token and new_password):
            return Response({"detail": "uid, token, and new_password are required."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            uid = force_str(urlsafe_base64_decode(uidb64))
            user = User.objects.get(pk=uid)
        except (User.DoesNotExist, ValueError, TypeError, OverflowError, DjangoValidationError):
            return Response({"detail": "Invalid reset link."}, status=status.HTTP_400_BAD_REQUEST)

        if not PasswordResetTokenGenerator().check_token(user, token):
            return Response({"detail": "Invalid or expired reset link."}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password(new_password, user=user)
        except DjangoValidationError as e:
            return Response({"detail": e.messages}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save(update_fields=["password"])
        return Response({"detail": "Password reset successful."})


class VerifyTokenView(APIView):
    """A valid access token gets past IsAuthenticated at all — reaching this
    view's 200 response *is* the verification; there's nothing further to
    check."""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Verify the current access token",
        responses={200: VerifyTokenResponse},
    )
    def get(self, request):
        return Response({"valid": True, "email": request.user.email})

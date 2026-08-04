from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.accounts.serializers import LoginSerializer, TenantRegistrationSerializer, ResolveWorkspaceSerializer
from apps.accounts.models import Membership, LoginHandoff


class RegisterTenantView(APIView):
    """Public self-service tenant sign-up (served on the apex)."""
    permission_classes = [AllowAny]

    def post(self, request):
        s = TenantRegistrationSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(s.save(), status=status.HTTP_201_CREATED)


class CheckSubdomainView(APIView):
    """Live availability check for the register page's subdomain field —
    lets a user see exactly what their workspace URL will be before signing up."""
    permission_classes = [AllowAny]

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


class ResolveWorkspaceView(APIView):
    """Apex sign-in, step one (public schema): verify username/password and
    return the list of workspaces this user can enter, each with a one-time
    handoff code. The frontend redirects to the right subdomain (auto if
    there's exactly one) to complete sign-in via HandoffLoginView."""
    permission_classes = [AllowAny]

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
            "username": user.get_username(),
            "tenant": {"id": str(tenant.id), "name": tenant.name, "schema": tenant.schema_name},
            "role": membership.role,
        })


class LoginView(TokenObtainPairView):
    serializer_class = LoginSerializer
    permission_classes = [AllowAny]


class RefreshView(TokenRefreshView):
    permission_classes = [AllowAny]


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        tenant = getattr(request, "tenant", None)
        m = Membership.objects.filter(user=request.user, tenant=tenant, status="active").first() if tenant else None
        return Response({
            "username": request.user.get_username(),
            "email": request.user.email,
            "is_platform_admin": request.user.is_platform_admin,
            "tenant": {"id": str(tenant.id), "name": tenant.name, "schema": tenant.schema_name} if tenant else None,
            "role": m.role if m else None,
        })


class MyWorkspacesView(APIView):
    """List every active workspace the signed-in user belongs to, each with a
    fresh one-time handoff code — powers the in-app workspace switcher. Unlike
    ResolveWorkspaceView this needs no password: the caller is already
    authenticated (a valid token proves identity), just not necessarily on the
    tenant they want to jump to."""
    permission_classes = [IsAuthenticated]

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

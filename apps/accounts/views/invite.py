from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.accounts.models import User, WorkspaceInvite
from apps.accounts.schema import (
    TAG_AUTH_PUBLIC, DetailResponse, InvitePreviewResponse, INVITE_CODE_PARAM,
    InviteAcceptResponse,
)
from apps.accounts.serializers.invite import AcceptInviteSerializer


class InvitePreviewView(APIView):
    """Public: look up a pending invite by code so the accept page can
    show the workspace name and email without creating anything yet."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Preview a workspace invite",
        parameters=[INVITE_CODE_PARAM],
        responses={200: InvitePreviewResponse, 400: DetailResponse},
    )
    def get(self, request):
        code = str(request.query_params.get("code") or request.data.get("code") or "").strip()
        invite = WorkspaceInvite.objects.select_related("tenant").filter(code=code).first() if code else None
        if invite is None or not invite.is_valid:
            return Response({"detail": "This invite link is invalid or has expired."}, status=status.HTTP_400_BAD_REQUEST)
        existing = User.objects.filter(email__iexact=invite.email).exists()
        return Response({
            "email": invite.email,
            "tenant_name": invite.tenant.name,
            "role": invite.role,
            "expires_at": invite.expires_at,
            "needs_account": not existing,
        })


class InviteAcceptView(APIView):
    """Public: the invitee sets their name and password, creating the
    account and joining the workspace. Returns a handoff code so the
    frontend can sign them in on the tenant subdomain."""
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(
        tags=[TAG_AUTH_PUBLIC],
        summary="Accept a workspace invite",
        description="Creates the account if needed and returns a handoff code for the tenant host.",
        request=AcceptInviteSerializer,
        responses={201: InviteAcceptResponse, 400: DetailResponse},
    )
    def post(self, request):
        s = AcceptInviteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        return Response(s.save(), status=status.HTTP_201_CREATED)

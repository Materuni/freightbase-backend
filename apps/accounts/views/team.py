from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsTenantMember
from apps.accounts.models import Membership
from apps.accounts.serializers import MemberSerializer, InviteMemberSerializer


def _is_admin(request):
    tenant = getattr(request, "tenant", None)
    return Membership.objects.filter(
        user=request.user, tenant=tenant, role__in=["owner", "admin"], status="active"
    ).exists()


class TeamView(APIView):
    """List workspace members; invite new ones (owner/admin only)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        members = Membership.objects.select_related("user").filter(tenant=request.tenant).order_by("created_at")
        return Response(MemberSerializer(members, many=True).data)

    def post(self, request):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can invite members."}, status=status.HTTP_403_FORBIDDEN)

        from apps.billing.services import can_add_seat
        allowed, reason = can_add_seat(request.tenant)
        if not allowed:
            return Response(
                {"detail": "This plan's team-member limit has been reached. Upgrade to add more.", "reason": reason},
                status=status.HTTP_402_PAYMENT_REQUIRED,
            )

        s = InviteMemberSerializer(data=request.data, context={"tenant": request.tenant})
        s.is_valid(raise_exception=True)
        member = s.save()
        return Response(MemberSerializer(member).data, status=status.HTTP_201_CREATED)


class TeamMemberView(APIView):
    """Update a member's role/status (owner/admin only)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def patch(self, request, pk):
        if not _is_admin(request):
            return Response({"detail": "Only owners/admins can manage members."}, status=status.HTTP_403_FORBIDDEN)
        m = Membership.objects.filter(pk=pk, tenant=request.tenant).select_related("user").first()
        if not m:
            return Response(status=status.HTTP_404_NOT_FOUND)

        new_status = request.data.get("status")
        if new_status == "suspended":
            if m.user_id == request.user.id:
                return Response(
                    {"detail": "You can't suspend your own account."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            other_active_owners = Membership.objects.filter(
                tenant=request.tenant, role="owner", status="active"
            ).exclude(pk=m.pk)
            if m.role == "owner" and not other_active_owners.exists():
                return Response(
                    {"detail": "This workspace needs at least one active owner — promote someone else first."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        new_role = request.data.get("role")
        if new_role and new_role != "owner" and m.role == "owner" and m.status == "active":
            other_active_owners = Membership.objects.filter(
                tenant=request.tenant, role="owner", status="active"
            ).exclude(pk=m.pk)
            if not other_active_owners.exists():
                return Response(
                    {"detail": "This workspace needs at least one active owner — promote someone else first."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        new_archetype = request.data.get("archetype")
        if new_archetype and new_archetype not in dict(Membership.ARCHETYPE_CHOICES):
            return Response(
                {"detail": "Invalid archetype."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Last-approver protection (design.md §6, Module 1 Phase D): unlike
        # Module 8's cash-request approval, Module 1's branch-transaction
        # approval (IsHeadOfFinance) has no owner-bypass — the finance
        # archetype is the *only* way to approve/reject a branch transaction
        # at all. Losing the last active holder, via suspension or via
        # reassignment away from 'finance', would leave that approval step
        # with zero eligible people, not just fewer — so it's blocked the
        # same way losing the last owner already is above.
        loses_finance_archetype = (
            m.archetype == "finance" and m.status == "active"
            and ((new_status == "suspended") or (new_archetype and new_archetype != "finance"))
        )
        if loses_finance_archetype:
            other_active_finance = Membership.objects.filter(
                tenant=request.tenant, archetype="finance", status="active"
            ).exclude(pk=m.pk)
            if not other_active_finance.exists():
                return Response(
                    {"detail": "This workspace needs at least one active Finance-archetype member — branch-transaction approval would have no eligible approver left. Assign someone else first."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if new_role:
            m.role = new_role
        if new_status in ["active", "suspended"]:
            m.status = new_status
        if new_archetype:
            m.archetype = new_archetype
        m.save()
        return Response(MemberSerializer(m).data)

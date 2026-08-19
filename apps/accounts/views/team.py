from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.accounts.models import Membership
from apps.accounts.serializers.team import (
    InviteMemberSerializer, apply_branch_assignment, apply_department_assignment,
    resolve_branch, resolve_department_assignment, serialize_member, serialize_members,
)


def _serialize_members(memberships):
    return serialize_members(memberships)


def _serialize_member(membership):
    return serialize_member(membership)


class TeamView(APIView):
    """List workspace members; invite new ones (owner/admin/HOD)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def get(self, request):
        members = Membership.objects.select_related("user").filter(tenant=request.tenant).order_by("created_at")
        return Response(_serialize_members(members))

    def post(self, request):
        if not IsOwnerOrHOD().has_permission(request, self):
            return Response({"detail": "Only owners, admins, or heads of department can invite members."}, status=status.HTTP_403_FORBIDDEN)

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
        return Response(_serialize_member(member), status=status.HTTP_201_CREATED)


class TeamMemberView(APIView):
    """Update a member's role, archetype, department, branch, or status (owner/admin/HOD)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    def patch(self, request, pk):
        if not IsOwnerOrHOD().has_permission(request, self):
            return Response({"detail": "Only owners, admins, or heads of department can manage members."}, status=status.HTTP_403_FORBIDDEN)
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

        # Last-approver protection: Head of Finance (`finance`) is the only
        # way to approve a branch transaction. Cashiers are not protected
        # this way — losing the last cashier does not block approvals.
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
                    {"detail": "This workspace needs at least one active Head of Finance — branch-transaction approval would have no eligible approver left. Assign someone else first."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        if new_role:
            m.role = new_role
        if new_status in ["active", "suspended"]:
            m.status = new_status
        if new_archetype:
            m.archetype = new_archetype
        m.save()

        if "department_id" in request.data or "job_category_id" in request.data:
            department_id = request.data.get("department_id") or None
            job_category_id = request.data.get("job_category_id") or None
            if not department_id and not job_category_id:
                apply_department_assignment(m.user, clear=True)
            else:
                department, job_category = resolve_department_assignment(department_id, job_category_id)
                apply_department_assignment(m.user, department, job_category)

        if "branch_id" in request.data:
            branch_id = request.data.get("branch_id") or None
            if not branch_id:
                apply_branch_assignment(m.user, clear=True)
            else:
                apply_branch_assignment(m.user, resolve_branch(branch_id))

        return Response(_serialize_member(m))

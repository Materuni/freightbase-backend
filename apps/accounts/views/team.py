from django.db.models import Q
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.core.permissions import IsOwnerOrHOD, IsTenantMember
from apps.accounts.models import Membership, WorkspaceInvite
from apps.accounts.schema import TAG_AUTH_TENANT, DetailResponse
from apps.accounts.serializers.team import (
    InviteMemberSerializer, MemberSerializer, apply_branch_assignment, apply_department_assignment,
    resolve_branch, resolve_department, resolve_department_assignment,
    serialize_invite, serialize_member, serialize_members,
)


def _serialize_members(memberships):
    return serialize_members(memberships)


def _serialize_member(membership):
    return serialize_member(membership)


class TeamView(APIView):
    """List workspace members; invite new ones (owner/admin/HOD)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="List workspace members and pending invites",
        responses={200: MemberSerializer(many=True)},
    )
    def get(self, request):
        members = Membership.objects.select_related("user").filter(tenant=request.tenant)
        status_filter = (request.query_params.get("status") or "").strip()
        if status_filter:
            members = members.filter(status=status_filter)
        search = (request.query_params.get("search") or "").strip()
        if search:
            members = members.filter(
                Q(user__first_name__icontains=search)
                | Q(user__last_name__icontains=search)
                | Q(user__email__icontains=search)
            )
        members = members.order_by("created_at")
        rows = list(_serialize_members(members))
        # Type-to-search pickers only need members; pending invites have no user_id.
        if search:
            return Response(rows)
        include_code = IsOwnerOrHOD().has_permission(request, self)
        for invite in WorkspaceInvite.objects.pending().filter(tenant=request.tenant).order_by("created_at"):
            rows.append(serialize_invite(invite, include_code=include_code))
        return Response(rows)

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Invite a workspace member",
        request=InviteMemberSerializer,
        responses={201: MemberSerializer, 402: DetailResponse, 403: DetailResponse},
    )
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

        s = InviteMemberSerializer(
            data=request.data,
            context={"tenant": request.tenant, "invited_by": request.user},
        )
        s.is_valid(raise_exception=True)
        created = s.save()
        if isinstance(created, WorkspaceInvite):
            return Response(serialize_invite(created, include_code=True), status=status.HTTP_201_CREATED)
        return Response(_serialize_member(created), status=status.HTTP_201_CREATED)


class TeamMemberView(APIView):
    """Update a member's role, archetype, department, branch, or status (owner/admin/HOD)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Update a workspace member",
        request=InviteMemberSerializer,
        responses={200: MemberSerializer, 400: DetailResponse, 403: DetailResponse, 404: DetailResponse},
    )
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

        seat_keys = ("home_department_id", "home_seat", "extra_assignments", "can_pay", "job_category_id")
        has_seat_payload = any(k in request.data for k in seat_keys)
        extras_payload = []
        if has_seat_payload:
            for extra in request.data.get("extra_assignments") or []:
                extra_dept = resolve_department(extra.get("department_id"), field="extra_assignments")
                if extra_dept is None:
                    continue
                row = {"department": extra_dept, "seat": "staff"}
                if "can_pay" in extra:
                    row["can_pay"] = bool(extra.get("can_pay"))
                extras_payload.append(row)

        # Last-approver protection: Head of Finance (`finance`) is the only
        # way to approve a branch transaction. Cashiers are not protected
        # this way — losing the last cashier does not block approvals.
        loses_finance_archetype = (
            m.archetype == "finance" and m.status == "active"
            and ((new_status == "suspended") or (new_archetype and new_archetype != "finance"))
        )
        if has_seat_payload and m.archetype == "finance" and m.status == "active" and new_status != "suspended":
            from apps.departments.models.assignment import (
                DepartmentAssignment, archetype_from_assignments,
            )
            home_id = request.data.get("home_department_id") or request.data.get("department_id")
            if not home_id:
                loses_finance_archetype = True
            else:
                home_dept = resolve_department(home_id, field="home_department_id")

                class _Row:
                    def __init__(self, department, seat, can_pay=False):
                        self.department = department
                        self.seat = seat
                        self.can_pay = can_pay

                home_seat = request.data.get("home_seat") or DepartmentAssignment.SEAT_STAFF
                rows = [_Row(home_dept, home_seat, bool(request.data.get("can_pay")))]
                rows.extend(
                    _Row(item["department"], item["seat"], item.get("can_pay", False))
                    for item in extras_payload
                )
                if archetype_from_assignments(rows) != "finance":
                    loses_finance_archetype = True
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

        if has_seat_payload:
            home_id = request.data.get("home_department_id") or request.data.get("department_id")
            if not home_id:
                apply_department_assignment(m.user, clear=True, tenant=request.tenant)
            else:
                home_dept = resolve_department(home_id, field="home_department_id")
                from apps.departments.models import DepartmentAssignment
                existing_home = DepartmentAssignment.objects.filter(user=m.user, is_home=True).select_related("job_category").first()
                if "job_category_id" in request.data:
                    job_id = request.data.get("job_category_id") or None
                    if job_id:
                        _, job_category = resolve_department_assignment(home_dept.id, job_id)
                    else:
                        job_category = None
                else:
                    job_category = existing_home.job_category if existing_home else None
                    if job_category and job_category.department_id != home_dept.id:
                        job_category = None
                if "can_pay" in request.data:
                    can_pay = bool(request.data.get("can_pay"))
                else:
                    can_pay = bool(existing_home and existing_home.can_pay)
                apply_department_assignment(
                    m.user,
                    home_dept,
                    job_category,
                    seat=request.data.get("home_seat"),
                    can_pay=can_pay,
                    extras=extras_payload,
                    tenant=request.tenant,
                    archetype=new_archetype,
                )
        elif "department_id" in request.data or "job_category_id" in request.data:
            department_id = request.data.get("department_id") or None
            job_category_id = request.data.get("job_category_id") or None
            if not department_id and not job_category_id:
                apply_department_assignment(m.user, clear=True, tenant=request.tenant)
            else:
                department, job_category = resolve_department_assignment(department_id, job_category_id)
                apply_department_assignment(
                    m.user, department, job_category,
                    tenant=request.tenant,
                    archetype=new_archetype or m.archetype,
                )

        if "branch_id" in request.data:
            branch_id = request.data.get("branch_id") or None
            if not branch_id:
                apply_branch_assignment(m.user, clear=True)
            else:
                apply_branch_assignment(m.user, resolve_branch(branch_id))

        m.refresh_from_db()
        return Response(_serialize_member(m))


class TeamInviteView(APIView):
    """Revoke a pending invite (owner/admin/HOD)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Revoke a pending invite",
        responses={204: None, 403: DetailResponse, 404: DetailResponse},
    )
    def delete(self, request, pk):
        if not IsOwnerOrHOD().has_permission(request, self):
            return Response({"detail": "Only owners, admins, or heads of department can manage invites."}, status=status.HTTP_403_FORBIDDEN)
        invite = WorkspaceInvite.objects.filter(pk=pk, tenant=request.tenant, accepted_at__isnull=True).first()
        if not invite:
            return Response(status=status.HTTP_404_NOT_FOUND)
        invite.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

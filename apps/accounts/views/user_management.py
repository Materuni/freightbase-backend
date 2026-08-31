from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from drf_spectacular.utils import extend_schema

from apps.core.permissions import IsTenantMember, IsOwnerOrHOD
from apps.accounts.models import Membership
from apps.accounts.schema import TAG_AUTH_TENANT, DetailResponse, ChangePasswordRequest
from apps.accounts.serializers.team import apply_department_assignment, serialize_members


class ChangePasswordView(APIView):
    """Self-service password change for the authenticated user — distinct
    from PasswordResetConfirmView (which is for a user who's locked out and
    can't authenticate at all)."""
    permission_classes = [IsAuthenticated]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Change password while signed in",
        request=ChangePasswordRequest,
        responses={200: DetailResponse, 400: DetailResponse},
    )
    def post(self, request):
        current_password = request.data.get("current_password")
        new_password = request.data.get("new_password")
        new_password_confirm = request.data.get("new_password_confirm")
        if not (current_password and new_password):
            return Response({"detail": "current_password and new_password are required."}, status=status.HTTP_400_BAD_REQUEST)
        if new_password_confirm is not None and new_password != new_password_confirm:
            return Response({"detail": "New passwords do not match."}, status=status.HTTP_400_BAD_REQUEST)
        if not request.user.check_password(current_password):
            return Response({"detail": "Current password is incorrect."}, status=status.HTTP_400_BAD_REQUEST)
        if current_password == new_password:
            return Response({"detail": "New password must be different from your current password."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            validate_password(new_password, user=request.user)
        except DjangoValidationError as e:
            return Response({"detail": e.messages}, status=status.HTTP_400_BAD_REQUEST)
        request.user.set_password(new_password)
        request.user.save(update_fields=["password"])
        return Response({"detail": "Password changed successfully."})


class UserRoleOptionsView(APIView):
    """The fixed role/archetype vocabulary for user-management UIs — not
    Django's generic Group/Permission system Thosmamis's equivalent used
    (Freightbase doesn't gate anything through auth Groups; role/archetype
    on Membership is the one real source of truth, see Module 1's design.md
    §4)."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Role and archetype vocabulary",
        responses={200: None},
    )
    def get(self, request):
        return Response({
            "roles": [{"value": v, "label": l} for v, l in Membership.ROLE_CHOICES],
            "archetypes": [{"value": v, "label": l} for v, l in Membership.ARCHETYPE_CHOICES],
            "seats": [{"value": "staff", "label": "Staff"}, {"value": "head", "label": "Head of department"}],
        })


class UsersByDepartmentView(APIView):
    """Active members of `department_id`, in the current tenant."""
    permission_classes = [IsAuthenticated, IsTenantMember]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="List members in a department",
        responses={200: None},
    )
    def get(self, request, department_id):
        from apps.departments.models import DepartmentAssignment
        user_ids = DepartmentAssignment.objects.filter(department_id=department_id).values_list("user_id", flat=True)
        members = Membership.objects.select_related("user").filter(
            tenant=request.tenant, user_id__in=list(user_ids), status="active",
        )
        return Response(serialize_members(members))


class UserBulkUpdateView(APIView):
    """Bulk-update role/archetype/department for a set of memberships in
    this tenant, atomically. One value applies uniformly across the whole
    batch (matching Thosmamis's own bulk-update shape) — this isn't a
    per-member field editor, it's for "promote this group to X" style
    changes."""
    permission_classes = [IsAuthenticated, IsTenantMember, IsOwnerOrHOD]

    @extend_schema(
        tags=[TAG_AUTH_TENANT],
        summary="Bulk-update members",
        request=None,
        responses={200: None, 400: DetailResponse},
    )
    def post(self, request):
        membership_ids = request.data.get("membership_ids") or []
        if not isinstance(membership_ids, list) or not membership_ids:
            return Response({"detail": "membership_ids must be a non-empty list."}, status=status.HTTP_400_BAD_REQUEST)

        memberships = list(
            Membership.objects.filter(pk__in=membership_ids, tenant=request.tenant).select_related("user")
        )
        found_ids = {str(m.pk) for m in memberships}
        missing = [mid for mid in membership_ids if str(mid) not in found_ids]
        if missing:
            return Response({"detail": f"Memberships not found: {missing}"}, status=status.HTTP_400_BAD_REQUEST)

        new_role = request.data.get("role")
        if new_role and new_role not in dict(Membership.ROLE_CHOICES):
            return Response({"detail": "Invalid role."}, status=status.HTTP_400_BAD_REQUEST)

        new_archetype = request.data.get("archetype")
        if new_archetype and new_archetype not in dict(Membership.ARCHETYPE_CHOICES):
            return Response({"detail": "Invalid archetype."}, status=status.HTTP_400_BAD_REQUEST)

        department = None
        department_id = request.data.get("department_id")
        if department_id:
            from apps.departments.models import Department
            department = Department.objects.filter(pk=department_id).first()
            if not department:
                return Response({"detail": "Invalid department_id."}, status=status.HTTP_400_BAD_REQUEST)

        # Same last-owner / last-finance-approver guarantees as the single-
        # membership path (TeamMemberView.patch), evaluated against the
        # whole batch at once — checking member-by-member against a
        # queryset that's already been mutated by earlier members in the
        # same loop would let e.g. "step 1 demotes the only owner, step 2
        # promotes someone else" slip through.
        if new_role and new_role != "owner":
            demoted_ids = {m.pk for m in memberships if m.role == "owner" and m.status == "active"}
            if demoted_ids:
                remaining = Membership.objects.filter(
                    tenant=request.tenant, role="owner", status="active"
                ).exclude(pk__in=demoted_ids).exists()
                if not remaining:
                    return Response(
                        {"detail": "This workspace needs at least one active owner — this update would leave none."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        if new_archetype and new_archetype != "finance":
            demoted_ids = {m.pk for m in memberships if m.archetype == "finance" and m.status == "active"}
            if demoted_ids:
                remaining = Membership.objects.filter(
                    tenant=request.tenant, archetype="finance", status="active"
                ).exclude(pk__in=demoted_ids).exists()
                if not remaining:
                    return Response(
                        {"detail": "This workspace needs at least one active Head of Finance — this update would leave none."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

        with transaction.atomic():
            for m in memberships:
                if new_role:
                    m.role = new_role
                if new_archetype:
                    m.archetype = new_archetype
                m.save()
                if department:
                    apply_department_assignment(m.user, department)

        return Response(serialize_members(memberships))

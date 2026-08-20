from collections import defaultdict
import logging

from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from apps.accounts.models import User, Membership, WorkspaceInvite

logger = logging.getLogger(__name__)


def _rows_for(serializer, membership):
    cache = serializer.context.get("assignments")
    if cache is not None:
        return cache.get(membership.user_id) or []
    from apps.departments.models import DepartmentAssignment
    return list(
        DepartmentAssignment.objects.select_related("department", "job_category")
        .filter(user_id=membership.user_id)
        .order_by("-is_home", "department__name")
    )


def _home_row(rows):
    return next((a for a in rows if a.is_home), rows[0] if rows else None)


def resolve_department_assignment(department_id=None, job_category_id=None):
    """Look up tenant-schema Department / JobCategory rows. Raises
    ValidationError on a bad id or a job category that doesn't belong to
    the named department."""
    from apps.departments.models import Department, JobCategory

    department = None
    job_category = None
    if department_id:
        department = Department.objects.filter(pk=department_id).first()
        if not department:
            raise serializers.ValidationError({"department_id": "Invalid department."})
    if job_category_id:
        job_category = JobCategory.objects.filter(pk=job_category_id).first()
        if not job_category:
            raise serializers.ValidationError({"job_category_id": "Invalid job category."})
        if department and job_category.department_id != department.id:
            raise serializers.ValidationError(
                {"job_category_id": "Job category does not belong to that department."}
            )
        if department is None:
            department = job_category.department
    return department, job_category


def resolve_department(department_id, field="department_id"):
    from apps.departments.models import Department
    if not department_id:
        return None
    department = Department.objects.filter(pk=department_id).first()
    if not department:
        raise serializers.ValidationError({field: "Invalid department."})
    return department


def apply_department_seats(
    user,
    *,
    home_department=None,
    home_seat="staff",
    extras=None,
    can_pay=False,
    job_category=None,
    tenant=None,
    clear=False,
):
    from apps.departments.models import DepartmentAssignment
    from apps.departments.models.assignment import (
        can_pay_from_job,
        sync_membership_archetype_from_seats,
    )

    extras = extras or []
    existing_pay = {
        a.department_id: a.can_pay
        for a in DepartmentAssignment.objects.filter(user=user)
    }
    if clear or home_department is None:
        DepartmentAssignment.objects.filter(user=user).delete()
        if tenant:
            sync_membership_archetype_from_seats(user, tenant)
        return

    DepartmentAssignment.objects.filter(user=user).delete()
    if job_category is not None:
        home_can_pay = bool(can_pay_from_job(job_category) and home_seat != DepartmentAssignment.SEAT_HEAD)
    else:
        home_can_pay = bool(can_pay and home_seat != DepartmentAssignment.SEAT_HEAD)
    DepartmentAssignment.objects.create(
        user=user,
        department=home_department,
        job_category=job_category,
        is_home=True,
        seat=home_seat or DepartmentAssignment.SEAT_STAFF,
        can_pay=home_can_pay,
    )
    seen = {home_department.id}
    for extra in extras:
        department = extra.get("department")
        if not department or department.id in seen:
            continue
        seen.add(department.id)
        # Head of department exists only on the home department. Extra
        # coverage is always a member seat — cashiers and similar flags
        # are custom perms, not a second Head.
        extra_seat = DepartmentAssignment.SEAT_STAFF
        if "can_pay" in extra:
            extra_flag = bool(extra.get("can_pay"))
        else:
            extra_flag = bool(existing_pay.get(department.id))
        extra_can_pay = bool(extra_flag)
        DepartmentAssignment.objects.create(
            user=user,
            department=department,
            is_home=False,
            seat=extra_seat,
            can_pay=extra_can_pay,
        )
    if tenant:
        sync_membership_archetype_from_seats(user, tenant)


def apply_department_assignment(
    user,
    department=None,
    job_category=None,
    *,
    clear=False,
    seat=None,
    can_pay=False,
    extras=None,
    tenant=None,
    archetype=None,
):
    from apps.departments.models import DepartmentAssignment
    from apps.departments.models.assignment import seat_from_archetype, can_pay_from_archetype

    extras = extras or []
    if clear:
        apply_department_seats(user, home_department=None, tenant=tenant, clear=True)
        return
    if department is None and not extras:
        return

    existing_home = DepartmentAssignment.objects.filter(user=user, is_home=True).first()
    home_seat = seat or seat_from_archetype(archetype)
    if not home_seat:
        home_seat = existing_home.seat if existing_home else DepartmentAssignment.SEAT_STAFF
    apply_department_seats(
        user,
        home_department=department,
        home_seat=home_seat,
        extras=extras,
        can_pay=can_pay or can_pay_from_archetype(archetype),
        job_category=job_category,
        tenant=tenant,
    )


def resolve_branch(branch_id=None):
    """Look up a tenant-schema Branch. Raises ValidationError on a bad id."""
    from apps.branches.models import Branch

    if not branch_id:
        return None
    branch = Branch.objects.filter(pk=branch_id).first()
    if not branch:
        raise serializers.ValidationError({"branch_id": "Invalid branch."})
    return branch


def apply_branch_assignment(user, branch=None, *, clear=False):
    """One payment branch per user in this tenant — replaces any previous
    BranchAuthorization rows for that user."""
    from apps.branches.models import BranchAuthorization

    if clear:
        BranchAuthorization.objects.filter(user=user).delete()
        return
    if branch is None:
        return
    BranchAuthorization.objects.filter(user=user).exclude(branch=branch).delete()
    BranchAuthorization.objects.get_or_create(user=user, branch=branch)


def _branch_for(serializer, membership):
    cache = serializer.context.get("branches")
    if cache is not None:
        return cache.get(membership.user_id)
    from apps.branches.models import BranchAuthorization
    auth = (
        BranchAuthorization.objects.select_related("branch")
        .filter(user_id=membership.user_id)
        .order_by("branch__name")
        .first()
    )
    return auth.branch if auth else None


class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.UUIDField(source="user.id", read_only=True)
    email = serializers.CharField(source="user.email", read_only=True)
    display_name = serializers.CharField(source="user.display_name", read_only=True)
    department_id = serializers.SerializerMethodField()
    department_name = serializers.SerializerMethodField()
    department_category = serializers.SerializerMethodField()
    job_category_id = serializers.SerializerMethodField()
    job_category_name = serializers.SerializerMethodField()
    home_department_id = serializers.SerializerMethodField()
    home_seat = serializers.SerializerMethodField()
    can_pay = serializers.SerializerMethodField()
    assignments = serializers.SerializerMethodField()
    branch_id = serializers.SerializerMethodField()
    branch_name = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = [
            "id", "user_id", "email", "display_name", "role", "archetype", "status",
            "department_id", "department_name", "department_category",
            "job_category_id", "job_category_name",
            "home_department_id", "home_seat", "can_pay", "assignments",
            "branch_id", "branch_name", "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_department_id(self, obj):
        a = _home_row(_rows_for(self, obj))
        return str(a.department_id) if a else None

    def get_department_name(self, obj):
        a = _home_row(_rows_for(self, obj))
        return a.department.name if a else None

    def get_department_category(self, obj):
        a = _home_row(_rows_for(self, obj))
        return a.department.category if a else None

    def get_job_category_id(self, obj):
        a = _home_row(_rows_for(self, obj))
        return str(a.job_category_id) if a and a.job_category_id else None

    def get_job_category_name(self, obj):
        a = _home_row(_rows_for(self, obj))
        return a.job_category.name if a and a.job_category_id else None

    def get_home_department_id(self, obj):
        return self.get_department_id(obj)

    def get_home_seat(self, obj):
        a = _home_row(_rows_for(self, obj))
        return a.seat if a else None

    def get_can_pay(self, obj):
        return any(a.can_pay for a in _rows_for(self, obj))

    def get_assignments(self, obj):
        rows = _rows_for(self, obj)
        return [
            {
                "department_id": str(a.department_id),
                "department_name": a.department.name,
                "department_category": a.department.category,
                "seat": a.seat,
                "is_home": a.is_home,
                "can_pay": a.can_pay,
            }
            for a in rows
        ]

    def get_branch_id(self, obj):
        branch = _branch_for(self, obj)
        return str(branch.id) if branch else None

    def get_branch_name(self, obj):
        branch = _branch_for(self, obj)
        return branch.name if branch else None


def serialize_members(memberships):
    members = list(memberships)
    from apps.departments.models import DepartmentAssignment
    from apps.branches.models import BranchAuthorization
    user_ids = [m.user_id for m in members]
    assignments = defaultdict(list)
    for a in (
        DepartmentAssignment.objects.select_related("department", "job_category")
        .filter(user_id__in=user_ids)
        .order_by("-is_home", "department__name")
    ):
        assignments[a.user_id].append(a)
    branches = {}
    for auth in (
        BranchAuthorization.objects.select_related("branch")
        .filter(user_id__in=user_ids)
        .order_by("branch__name")
    ):
        branches.setdefault(auth.user_id, auth.branch)
    return MemberSerializer(members, many=True, context={"assignments": assignments, "branches": branches}).data


def serialize_member(membership):
    return serialize_members([membership])[0]


def _invite_payload(data):
    extras = []
    for extra in data.get("extras") or []:
        department = extra.get("department")
        if not department:
            continue
        extras.append({
            "department_id": str(department.id),
            "seat": "staff",
            "can_pay": bool(extra.get("can_pay")),
        })
    department = data.get("department")
    job_category = data.get("job_category")
    branch = data.get("branch")
    return {
        "home_department_id": str(department.id) if department else None,
        "home_seat": data.get("home_seat") or "staff",
        "job_category_id": str(job_category.id) if job_category else None,
        "extra_assignments": extras,
        "can_pay": bool(data.get("can_pay")),
        "branch_id": str(branch.id) if branch else None,
    }


def apply_invite_payload(user, tenant, payload):
    """Apply stored department/branch seats after an invite is accepted.
    Runs inside the tenant schema."""
    payload = payload or {}
    department = None
    job_category = None
    home_id = payload.get("home_department_id")
    if home_id or payload.get("job_category_id"):
        try:
            department, job_category = resolve_department_assignment(
                home_id, payload.get("job_category_id"),
            )
        except serializers.ValidationError:
            department, job_category = None, None
    extras = []
    for extra in payload.get("extra_assignments") or []:
        try:
            extra_dept = resolve_department(extra.get("department_id"), field="extra_assignments")
        except serializers.ValidationError:
            extra_dept = None
        if extra_dept is None:
            continue
        extras.append({
            "department": extra_dept,
            "seat": "staff",
            "can_pay": bool(extra.get("can_pay")),
        })
    apply_department_assignment(
        user,
        department,
        job_category,
        seat=payload.get("home_seat"),
        can_pay=payload.get("can_pay") or False,
        extras=extras,
        tenant=tenant,
        archetype=None,
    )
    try:
        apply_branch_assignment(user, resolve_branch(payload.get("branch_id")))
    except serializers.ValidationError:
        pass


def serialize_invite(invite, *, include_code=False):
    payload = invite.payload or {}
    home_id = payload.get("home_department_id")
    job_id = payload.get("job_category_id")
    branch_id = payload.get("branch_id")
    home_seat = payload.get("home_seat") or "staff"

    department = None
    job_category = None
    branch = None
    try:
        from apps.departments.models import Department, JobCategory
        from apps.branches.models import Branch
        if home_id:
            department = Department.objects.filter(pk=home_id).first()
        if job_id:
            job_category = JobCategory.objects.filter(pk=job_id).first()
        if branch_id:
            branch = Branch.objects.filter(pk=branch_id).first()
    except Exception:
        department = job_category = branch = None

    assignments = []
    if department:
        assignments.append({
            "department_id": str(department.id),
            "department_name": department.name,
            "department_category": department.category,
            "seat": home_seat,
            "is_home": True,
            "can_pay": bool(payload.get("can_pay") and home_seat != "head"),
        })
    try:
        from apps.departments.models import Department
        for extra in payload.get("extra_assignments") or []:
            extra_dept = Department.objects.filter(pk=extra.get("department_id")).first()
            if not extra_dept:
                continue
            extra_seat = "staff"
            assignments.append({
                "department_id": str(extra_dept.id),
                "department_name": extra_dept.name,
                "department_category": extra_dept.category,
                "seat": extra_seat,
                "is_home": False,
                "can_pay": bool(extra.get("can_pay")),
            })
    except Exception:
        pass

    row = {
        "id": str(invite.id),
        "user_id": None,
        "email": invite.email,
        "display_name": invite.email,
        "role": invite.role,
        "archetype": invite.archetype,
        "status": "invited",
        "department_id": str(department.id) if department else None,
        "department_name": department.name if department else None,
        "department_category": department.category if department else None,
        "job_category_id": str(job_category.id) if job_category else None,
        "job_category_name": job_category.name if job_category else None,
        "home_department_id": str(department.id) if department else None,
        "home_seat": home_seat if department else None,
        "can_pay": bool(payload.get("can_pay")),
        "assignments": assignments,
        "branch_id": str(branch.id) if branch else None,
        "branch_name": branch.name if branch else None,
        "created_at": invite.created_at,
        "expires_at": invite.expires_at,
        "invite_code": invite.code if include_code else None,
    }
    return row


class InviteMemberSerializer(serializers.Serializer):
    """Add someone to this workspace by email.

    A user account is global — the same person can already belong to other
    tenants. Inviting by email:
      - if an account already exists, this creates a Membership for THIS
        tenant. They sign in with the credentials they already have.
      - if it doesn't, a pending WorkspaceInvite is stored. The invitee
        sets first name, last name, and password when they accept.
    """

    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Membership.ROLE_CHOICES, default="staff")
    archetype = serializers.ChoiceField(choices=Membership.ARCHETYPE_CHOICES, default="none", required=False)
    department_id = serializers.UUIDField(required=False, allow_null=True)
    job_category_id = serializers.UUIDField(required=False, allow_null=True)
    home_department_id = serializers.UUIDField(required=False, allow_null=True)
    home_seat = serializers.ChoiceField(
        choices=[("staff", "Staff"), ("head", "Head")], required=False,
    )
    extra_assignments = serializers.ListField(child=serializers.DictField(), required=False, default=list)
    can_pay = serializers.BooleanField(required=False, default=False)
    branch_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        tenant = self.context["tenant"]
        existing = User.objects.filter(email__iexact=attrs["email"]).first()

        if existing:
            if Membership.objects.filter(user=existing, tenant=tenant).exists():
                raise serializers.ValidationError("This person is already a member of this workspace.")
            attrs["existing_user"] = existing
        elif WorkspaceInvite.objects.pending().filter(
            tenant=tenant, email__iexact=attrs["email"],
        ).exists():
            attrs["refresh_pending"] = True

        home_id = attrs.get("home_department_id") or attrs.get("department_id")
        department, job_category = resolve_department_assignment(
            home_id, attrs.get("job_category_id"),
        )
        extras = []
        for extra in attrs.get("extra_assignments") or []:
            extra_dept = resolve_department(extra.get("department_id"), field="extra_assignments")
            if extra_dept is None:
                continue
            extras.append({
                "department": extra_dept,
                "seat": "staff",
                "can_pay": bool(extra.get("can_pay")),
            })
        attrs["department"] = department
        attrs["job_category"] = job_category
        attrs["home_seat"] = attrs.get("home_seat")
        attrs["extras"] = extras
        attrs["branch"] = resolve_branch(attrs.get("branch_id"))
        return attrs

    def create(self, data):
        tenant = self.context["tenant"]
        invited_by = self.context.get("invited_by")
        with transaction.atomic():
            if "existing_user" in data:
                user = data["existing_user"]
                m = Membership.objects.create(
                    user=user, tenant=tenant, role=data["role"],
                    archetype=data.get("archetype") or "none", status="active",
                )
                apply_department_assignment(
                    user,
                    data.get("department"),
                    data.get("job_category"),
                    seat=data.get("home_seat"),
                    can_pay=data.get("can_pay") or False,
                    extras=data.get("extras") or [],
                    tenant=tenant,
                    archetype=data.get("archetype"),
                )
                apply_branch_assignment(user, data.get("branch"))
                WorkspaceInvite.objects.filter(
                    tenant=tenant, email__iexact=user.email, accepted_at__isnull=True,
                ).update(accepted_at=timezone.now())
                m.refresh_from_db()
            else:
                payload = _invite_payload(data)
                pending = WorkspaceInvite.objects.filter(
                    tenant=tenant, email__iexact=data["email"], accepted_at__isnull=True,
                ).first()
                if pending:
                    pending.refresh_token(
                        invited_by=invited_by,
                        role=data["role"],
                        archetype=data.get("archetype") or "none",
                        payload=payload,
                    )
                    invite = pending
                else:
                    invite = WorkspaceInvite.issue(
                        email=data["email"],
                        tenant=tenant,
                        invited_by=invited_by,
                        role=data["role"],
                        archetype=data.get("archetype") or "none",
                        payload=payload,
                    )
                logger.info(
                    "Workspace invite for %s on tenant %s: code=%s",
                    invite.email, tenant.schema_name, invite.code,
                )
                return invite

        from apps.notifications.services import notify
        notify(
            user, f"You've been added to {tenant.name}",
            f"You're now a {data['role']} on this workspace.", level="success", link="/team",
        )
        return m

from django.db import transaction
from rest_framework import serializers
from apps.accounts.models import User, Membership
from apps.accounts.utils import username_from_email


def _assignment_for(serializer, membership):
    cache = serializer.context.get("assignments")
    if cache is not None:
        return cache.get(membership.user_id)
    from apps.departments.models import DepartmentAssignment
    return (
        DepartmentAssignment.objects.select_related("department", "job_category")
        .filter(user_id=membership.user_id)
        .first()
    )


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


def apply_department_assignment(user, department=None, job_category=None, *, clear=False):
    from apps.departments.models import DepartmentAssignment
    if clear:
        DepartmentAssignment.objects.filter(user=user).delete()
        return
    if department is None:
        return
    DepartmentAssignment.objects.update_or_create(
        user=user,
        defaults={"department": department, "job_category": job_category},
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
    branch_id = serializers.SerializerMethodField()
    branch_name = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = [
            "id", "user_id", "email", "display_name", "role", "archetype", "status",
            "department_id", "department_name", "department_category",
            "job_category_id", "job_category_name",
            "branch_id", "branch_name", "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def get_department_id(self, obj):
        a = _assignment_for(self, obj)
        return str(a.department_id) if a else None

    def get_department_name(self, obj):
        a = _assignment_for(self, obj)
        return a.department.name if a else None

    def get_department_category(self, obj):
        a = _assignment_for(self, obj)
        return a.department.category if a else None

    def get_job_category_id(self, obj):
        a = _assignment_for(self, obj)
        return str(a.job_category_id) if a and a.job_category_id else None

    def get_job_category_name(self, obj):
        a = _assignment_for(self, obj)
        return a.job_category.name if a and a.job_category_id else None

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
    assignments = {
        a.user_id: a
        for a in DepartmentAssignment.objects.select_related("department", "job_category").filter(user_id__in=user_ids)
    }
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


class InviteMemberSerializer(serializers.Serializer):
    """Add someone to this workspace by email.

    A user account is global — the same person can already belong to other
    tenants (that's the whole point of the workspace switcher). So inviting
    by email first checks whether an account with that email already exists:
      - if it does, this just creates a Membership for THIS tenant — no new
        account, no password needed, they sign in with what they already have.
      - if it doesn't, the caller must also supply a temporary password to
        create one (the frontend reveals this field after a first attempt
        comes back with needs_new_account=True).
    """

    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=Membership.ROLE_CHOICES, default="staff")
    archetype = serializers.ChoiceField(choices=Membership.ARCHETYPE_CHOICES, default="none", required=False)
    first_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    password = serializers.CharField(min_length=8, required=False, allow_blank=True, write_only=True)
    department_id = serializers.UUIDField(required=False, allow_null=True)
    job_category_id = serializers.UUIDField(required=False, allow_null=True)
    branch_id = serializers.UUIDField(required=False, allow_null=True)

    def validate(self, attrs):
        tenant = self.context["tenant"]
        existing = User.objects.filter(email__iexact=attrs["email"]).first()

        if existing:
            if Membership.objects.filter(user=existing, tenant=tenant).exists():
                raise serializers.ValidationError("This person is already a member of this workspace.")
            attrs["existing_user"] = existing
        elif not attrs.get("password"):
            raise serializers.ValidationError({
                "needs_new_account": True,
                "detail": "No Freightbase account uses this email yet. "
                          "Provide a temporary password to create one.",
            })

        department, job_category = resolve_department_assignment(
            attrs.get("department_id"), attrs.get("job_category_id"),
        )
        attrs["department"] = department
        attrs["job_category"] = job_category
        attrs["branch"] = resolve_branch(attrs.get("branch_id"))
        return attrs

    def create(self, data):
        tenant = self.context["tenant"]
        with transaction.atomic():
            if "existing_user" in data:
                user = data["existing_user"]
            else:
                user = User(
                    username=username_from_email(data["email"]),
                    email=data["email"],
                    first_name=data.get("first_name", ""),
                    last_name=data.get("last_name", ""),
                )
                user.set_password(data["password"])
                user.save()
            m = Membership.objects.create(
                user=user, tenant=tenant, role=data["role"],
                archetype=data.get("archetype") or "none", status="active",
            )
            apply_department_assignment(user, data.get("department"), data.get("job_category"))
            apply_branch_assignment(user, data.get("branch"))

        from apps.notifications.services import notify
        notify(
            user, f"You've been added to {tenant.name}",
            f"You're now a {data['role']} on this workspace.", level="success", link="/team",
        )
        return m

from django.db import models


class DepartmentAssignment(models.Model):
    """A seat this user holds in one department of this tenant.

    Tenant-scoped (`apps.departments`), not a FK on `Membership` — same
    reasoning as Module 1's `BranchAuthorization`: `Membership` is
    shared-schema (needed for login-before-schema-switch), while
    `Department` is each tenant's own org structure.

    A person has one **home** department and may also cover others. Seat is
    Staff or Head in that department (Head of Finance is Finance + Head, not
    a separate global job). `Membership.role` stays workspace Access;
    `Membership.archetype` is kept in sync for cash/branch compatibility.
    """

    SEAT_STAFF = "staff"
    SEAT_HEAD = "head"
    SEAT_CHOICES = [
        (SEAT_STAFF, "Staff"),
        (SEAT_HEAD, "Head"),
    ]

    user = models.ForeignKey(
        "accounts.User", on_delete=models.CASCADE, related_name="department_assignments",
    )
    department = models.ForeignKey("departments.Department", on_delete=models.PROTECT, related_name="assignments")
    job_category = models.ForeignKey(
        "departments.JobCategory", null=True, blank=True, on_delete=models.SET_NULL, related_name="assignments",
    )
    is_home = models.BooleanField(default=True)
    seat = models.CharField(max_length=16, choices=SEAT_CHOICES, default=SEAT_STAFF)
    can_pay = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "department"], name="uniq_user_department_assignment"),
            models.UniqueConstraint(
                fields=["user"],
                condition=models.Q(is_home=True),
                name="uniq_user_home_department_assignment",
            ),
        ]

    def __str__(self):
        home = "home " if self.is_home else ""
        return f"{self.user} — {home}{self.seat} of {self.department}"


def dept_category(dept) -> str:
    return (getattr(dept, "category", "") or "").strip().lower() if dept else ""


def dept_name_lower(dept) -> str:
    return (getattr(dept, "name", "") or "").strip().lower() if dept else ""


def is_declaration_department(dept) -> bool:
    return bool(dept and (dept_category(dept) == "declaration" or "declaration" in dept_name_lower(dept)))


def is_operations_department(dept) -> bool:
    return bool(dept and (dept_category(dept) == "operations" or "operation" in dept_name_lower(dept)))


def is_finance_department(dept) -> bool:
    return bool(dept and (dept_category(dept) == "finance" or "finance" in dept_name_lower(dept)))


def home_assignment_for(user):
    if user is None:
        return None
    qs = DepartmentAssignment.objects.filter(user=user).select_related("department", "job_category")
    return qs.filter(is_home=True).first() or qs.first()


def home_department_for(user):
    assignment = home_assignment_for(user)
    return assignment.department if assignment else None


def assignments_for(user):
    if user is None:
        return DepartmentAssignment.objects.none()
    return DepartmentAssignment.objects.filter(user=user).select_related("department", "job_category")


def seat_from_archetype(archetype: str | None) -> str:
    if archetype in ("hod", "finance"):
        return DepartmentAssignment.SEAT_HEAD
    return DepartmentAssignment.SEAT_STAFF


def can_pay_from_archetype(archetype: str | None) -> bool:
    return archetype == "cashier"


def can_pay_from_job(job_category) -> bool:
    return bool(job_category and getattr(job_category, "can_process_payments", False))


def archetype_from_assignments(assignments, *, current: str | None = None) -> str:
    """Compatibility mapping onto Membership.archetype.

    Finance Head wins (cash approval), then any other Head, then a paying
    job (`can_process_payments` / assignment.can_pay) as `cashier`. Job
    titles themselves are not archetypes.
    """
    rows = list(assignments)
    finance_head = any(
        a.seat == DepartmentAssignment.SEAT_HEAD and is_finance_department(a.department) for a in rows
    )
    any_head = any(a.seat == DepartmentAssignment.SEAT_HEAD for a in rows)
    pays = any(a.can_pay for a in rows)
    if finance_head:
        return "finance"
    if any_head:
        return "hod"
    if pays:
        return "cashier"
    return "none"


def sync_pay_flags_for_job(job_category, tenant=None):
    """Keep assignment.can_pay (and Membership.archetype) in sync with the job flag."""
    if job_category is None:
        return
    pays = bool(getattr(job_category, "can_process_payments", False))
    user_ids = set()
    for assignment in DepartmentAssignment.objects.filter(job_category=job_category):
        next_pay = bool(pays and assignment.seat != DepartmentAssignment.SEAT_HEAD)
        if assignment.can_pay != next_pay:
            assignment.can_pay = next_pay
            assignment.save(update_fields=["can_pay"])
        user_ids.add(assignment.user_id)
    if not tenant or not user_ids:
        return
    from apps.accounts.models import User

    for uid in user_ids:
        user = User.objects.filter(pk=uid).first()
        if user:
            sync_membership_archetype_from_seats(user, tenant)


def sync_membership_archetype_from_seats(user, tenant):
    if user is None or tenant is None:
        return
    from apps.accounts.models import Membership

    membership = Membership.objects.filter(user=user, tenant=tenant).first()
    if not membership:
        return
    next_archetype = archetype_from_assignments(assignments_for(user), current=membership.archetype)
    if membership.archetype != next_archetype:
        membership.archetype = next_archetype
        membership.save(update_fields=["archetype"])

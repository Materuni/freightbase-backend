"""Module 1 / Phase D — auth completion (logout/password-reset/verify-token)
and user management (last-approver protection, change-password, bulk
update, by-department, role-options)."""
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
from rest_framework_simplejwt.tokens import RefreshToken
import pytest

from apps.accounts.models import Membership, User, WorkspaceInvite
from apps.accounts.views.auth import (
    LogoutView, PasswordResetConfirmView, PasswordResetRequestView, VerifyTokenView,
)
from apps.accounts.views.invite import InviteAcceptView, InvitePreviewView
from apps.accounts.views.team import TeamInviteView, TeamMemberView, TeamView
from apps.accounts.views.user_management import (
    ChangePasswordView, UserBulkUpdateView, UserRoleOptionsView, UsersByDepartmentView,
)
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


def make_tenant(schema_name):
    return Tenant.objects.create(schema_name=schema_name, name=schema_name)


def make_user(username, *, password="orig-pw-12345"):
    return User.objects.create_user(username=username, email=f"{username}@example.com", password=password)


def make_membership(user, tenant, *, role="staff", archetype="none", status="active"):
    return Membership.objects.create(user=user, tenant=tenant, role=role, archetype=archetype, status=status)


def call(view_cls, method_map, user=None, tenant=None, pk=None, data=None, authenticated=True):
    """`method_map` is only used to pick which HTTP verb to send — every
    view here is a plain APIView (not a ViewSet), so as_view() takes no
    dict argument the way a ViewSet's does."""
    http_method = list(method_map)[0]
    factory = APIRequestFactory()
    if http_method == "get":
        req = factory.get("/", data or {})
    else:
        req = getattr(factory, http_method)("/", data or {}, format="json")
    if tenant is not None:
        req.tenant = tenant
    if authenticated and user is not None:
        force_authenticate(req, user=user)
    view = view_cls.as_view()
    return view(req, pk=str(pk)) if pk is not None else view(req)


# ── Logout ──────────────────────────────────────────────────────────────

def test_logout_blacklists_refresh_token():
    user = make_user("logout_user")
    refresh = RefreshToken.for_user(user)
    resp = call(LogoutView, {"post": "post"}, user, data={"refresh": str(refresh)})
    assert resp.status_code == 200
    jti = refresh["jti"]
    outstanding = OutstandingToken.objects.get(jti=jti)
    assert BlacklistedToken.objects.filter(token=outstanding).exists()


def test_logout_missing_refresh_returns_400():
    user = make_user("logout_missing_user")
    resp = call(LogoutView, {"post": "post"}, user, data={})
    assert resp.status_code == 400


def test_logout_invalid_refresh_still_returns_200():
    """Best-effort: the client's goal (end up logged out) succeeds either way."""
    user = make_user("logout_invalid_user")
    resp = call(LogoutView, {"post": "post"}, user, data={"refresh": "not-a-real-token"})
    assert resp.status_code == 200


def test_logout_requires_authentication():
    resp = call(LogoutView, {"post": "post"}, authenticated=False, data={"refresh": "x"})
    assert resp.status_code == 401


# ── Password reset (real implementation, not Thosmamis's stub) ──────────

def test_password_reset_request_has_uniform_response_for_existing_and_missing_email():
    """The response must not differ by whether the email matched — that
    would be an account-enumeration oracle. The token itself is logged
    server-side, not returned in the response (see PasswordResetRequestView's
    docstring); test coverage of the token round-trip below derives its own
    token the same stateless way the view does, rather than trying to
    exfiltrate it through logging (which the test settings globally disable)."""
    user = make_user("pwreset_request_user")
    resp = call(PasswordResetRequestView, {"post": "post"}, authenticated=False, data={"email": user.email})
    resp2 = call(PasswordResetRequestView, {"post": "post"}, authenticated=False, data={"email": "nobody@example.com"})
    assert resp.status_code == resp2.status_code == 200
    assert resp.data == resp2.data


def _reset_uid_and_token(user):
    """The exact same, stateless derivation PasswordResetRequestView uses —
    valid to compute independently since it depends only on the user's own
    pk/password-hash/last_login, not on any server-side stored state."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = PasswordResetTokenGenerator().make_token(user)
    return uid, token


def test_password_reset_full_flow_changes_password():
    user = make_user("pwreset_flow_user", password="old-password-123")
    uid, token = _reset_uid_and_token(user)

    confirm_resp = call(PasswordResetConfirmView, {"post": "post"}, authenticated=False, data={
        "uid": uid, "token": token, "new_password": "brand-new-password-456",
    })
    assert confirm_resp.status_code == 200

    user.refresh_from_db()
    assert user.check_password("brand-new-password-456")
    assert not user.check_password("old-password-123")


def test_password_reset_confirm_rejects_invalid_token():
    user = make_user("pwreset_bad_token_user")
    uid, _real_token = _reset_uid_and_token(user)
    resp = call(PasswordResetConfirmView, {"post": "post"}, authenticated=False, data={
        "uid": uid, "token": "totally-invalid-token", "new_password": "brand-new-password-456",
    })
    assert resp.status_code == 400
    user.refresh_from_db()
    assert user.check_password("orig-pw-12345")


def test_password_reset_confirm_rejects_weak_password():
    user = make_user("pwreset_weak_pw_user")
    uid, token = _reset_uid_and_token(user)
    resp = call(PasswordResetConfirmView, {"post": "post"}, authenticated=False, data={
        "uid": uid, "token": token, "new_password": "123",
    })
    assert resp.status_code == 400
    user.refresh_from_db()
    assert user.check_password("orig-pw-12345")


def test_password_reset_token_is_single_use():
    user = make_user("pwreset_single_use_user")
    uid, token = _reset_uid_and_token(user)
    first = call(PasswordResetConfirmView, {"post": "post"}, authenticated=False, data={
        "uid": uid, "token": token, "new_password": "brand-new-password-456",
    })
    assert first.status_code == 200

    second = call(PasswordResetConfirmView, {"post": "post"}, authenticated=False, data={
        "uid": uid, "token": token, "new_password": "yet-another-password-789",
    })
    assert second.status_code == 400  # token invalidated by the password change above


# ── Verify token ────────────────────────────────────────────────────────

def test_verify_token_authenticated_returns_valid():
    user = make_user("verify_token_user")
    resp = call(VerifyTokenView, {"get": "get"}, user)
    assert resp.status_code == 200
    assert resp.data["valid"] is True


def test_verify_token_unauthenticated_is_401():
    resp = call(VerifyTokenView, {"get": "get"}, authenticated=False)
    assert resp.status_code == 401


# ── Change password (self-service) ───────────────────────────────────────

def test_change_password_success():
    user = make_user("change_pw_user", password="old-password-123")
    resp = call(ChangePasswordView, {"post": "post"}, user, data={
        "current_password": "old-password-123", "new_password": "new-password-456",
    })
    assert resp.status_code == 200
    user.refresh_from_db()
    assert user.check_password("new-password-456")


def test_change_password_rejects_wrong_current_password():
    user = make_user("change_pw_wrong_user", password="old-password-123")
    resp = call(ChangePasswordView, {"post": "post"}, user, data={
        "current_password": "totally-wrong", "new_password": "new-password-456",
    })
    assert resp.status_code == 400
    user.refresh_from_db()
    assert user.check_password("old-password-123")


# ── Last-approver protection (TeamMemberView) ────────────────────────────

def test_cannot_suspend_the_only_finance_archetype_member():
    tenant = make_tenant("t_last_finance")
    owner = make_user("last_finance_owner")
    make_membership(owner, tenant, role="owner")
    finance_user = make_user("last_finance_member")
    finance_membership = make_membership(finance_user, tenant, archetype="finance")

    with schema_context(tenant.schema_name):
        resp = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=finance_membership.pk, data={"status": "suspended"})
    assert resp.status_code == 400
    finance_membership.refresh_from_db()
    assert finance_membership.status == "active"


def test_can_suspend_finance_member_when_another_exists():
    tenant = make_tenant("t_finance_backup")
    owner = make_user("finance_backup_owner")
    make_membership(owner, tenant, role="owner")
    finance_a = make_user("finance_backup_a")
    finance_b = make_user("finance_backup_b")
    m_a = make_membership(finance_a, tenant, archetype="finance")
    make_membership(finance_b, tenant, archetype="finance")

    with schema_context(tenant.schema_name):
        resp = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=m_a.pk, data={"status": "suspended"})
    assert resp.status_code == 200


def test_cannot_reassign_the_only_finance_archetype_member_away():
    tenant = make_tenant("t_last_finance_reassign")
    owner = make_user("last_finance_reassign_owner")
    make_membership(owner, tenant, role="owner")
    finance_user = make_user("last_finance_reassign_member")
    finance_membership = make_membership(finance_user, tenant, archetype="finance")

    with schema_context(tenant.schema_name):
        resp = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=finance_membership.pk, data={"archetype": "hod"})
    assert resp.status_code == 400
    finance_membership.refresh_from_db()
    assert finance_membership.archetype == "finance"


# ── Bulk update ────────────────────────────────────────────────────────────

def test_bulk_update_role_and_archetype():
    tenant = make_tenant("t_bulk_update")
    owner = make_user("bulk_update_owner")
    make_membership(owner, tenant, role="owner")
    staff_a = make_user("bulk_update_staff_a")
    staff_b = make_user("bulk_update_staff_b")
    m_a = make_membership(staff_a, tenant)
    m_b = make_membership(staff_b, tenant)

    with schema_context(tenant.schema_name):
        resp = call(UserBulkUpdateView, {"post": "post"}, owner, tenant, data={
            "membership_ids": [str(m_a.pk), str(m_b.pk)], "archetype": "finance",
        })
    assert resp.status_code == 200
    m_a.refresh_from_db()
    m_b.refresh_from_db()
    assert m_a.archetype == "finance"
    assert m_b.archetype == "finance"


def test_bulk_update_rejects_when_it_would_remove_last_owner():
    tenant = make_tenant("t_bulk_owner_guard")
    owner = make_user("bulk_owner_guard_owner")
    m_owner = make_membership(owner, tenant, role="owner")

    with schema_context(tenant.schema_name):
        resp = call(UserBulkUpdateView, {"post": "post"}, owner, tenant, data={
            "membership_ids": [str(m_owner.pk)], "role": "staff",
        })
    assert resp.status_code == 400
    m_owner.refresh_from_db()
    assert m_owner.role == "owner"


def test_bulk_update_assigns_department():
    tenant = make_tenant("t_bulk_department")
    owner = make_user("bulk_department_owner")
    make_membership(owner, tenant, role="owner")
    staff = make_user("bulk_department_staff")
    m_staff = make_membership(staff, tenant)

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department, DepartmentAssignment
        dept = Department.objects.get(name="Operations")

        resp = call(UserBulkUpdateView, {"post": "post"}, owner, tenant, data={
            "membership_ids": [str(m_staff.pk)], "department_id": str(dept.id),
        })
        assert resp.status_code == 200
        assert DepartmentAssignment.objects.get(user=staff).department_id == dept.id


def test_bulk_update_denied_for_regular_staff():
    tenant = make_tenant("t_bulk_denied")
    staff = make_user("bulk_denied_staff")
    m_staff = make_membership(staff, tenant)

    with schema_context(tenant.schema_name):
        resp = call(UserBulkUpdateView, {"post": "post"}, staff, tenant, data={
            "membership_ids": [str(m_staff.pk)], "archetype": "finance",
        })
    assert resp.status_code == 403


# ── By-department / role-options ─────────────────────────────────────────

def test_users_by_department_lists_only_active_members_of_that_department():
    tenant = make_tenant("t_by_department")
    owner = make_user("by_department_owner")
    make_membership(owner, tenant, role="owner")
    in_dept = make_user("by_department_in")
    make_membership(in_dept, tenant)
    other_dept = make_user("by_department_other")
    make_membership(other_dept, tenant)

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department, DepartmentAssignment
        dept = Department.objects.get(name="Finance")
        other = Department.objects.get(name="Operations")
        DepartmentAssignment.objects.create(user=in_dept, department=dept)
        DepartmentAssignment.objects.create(user=other_dept, department=other)

        req = APIRequestFactory().get("/")
        req.tenant = tenant
        force_authenticate(req, user=owner)
        resp = UsersByDepartmentView.as_view()(req, department_id=str(dept.id))
        emails = {row["email"] for row in resp.data}
        assert emails == {"by_department_in@example.com"}


def test_role_options_returns_role_and_archetype_choices():
    tenant = make_tenant("t_role_options")
    staff = make_user("role_options_staff")
    make_membership(staff, tenant)

    with schema_context(tenant.schema_name):
        resp = call(UserRoleOptionsView, {"get": "get"}, staff, tenant)
    assert resp.status_code == 200
    role_values = {r["value"] for r in resp.data["roles"]}
    archetype_values = {a["value"] for a in resp.data["archetypes"]}
    assert {"owner", "admin", "staff", "viewer"} <= role_values
    assert {"none", "hod", "finance", "cashier"} <= archetype_values
    assert "accountant" not in archetype_values


def test_hod_can_invite_and_staff_cannot():
    tenant = make_tenant("t_hod_invite")
    hod = make_user("hod_invite_hod")
    make_membership(hod, tenant, archetype="hod")
    staff = make_user("hod_invite_staff")
    make_membership(staff, tenant)
    newcomer = make_user("hod_invite_newcomer")

    with schema_context(tenant.schema_name):
        denied = call(TeamView, {"post": "post"}, staff, tenant, data={
            "email": newcomer.email, "role": "staff",
        })
        assert denied.status_code == 403

        allowed = call(TeamView, {"post": "post"}, hod, tenant, data={
            "email": newcomer.email, "role": "staff", "archetype": "cashier",
        })
        assert allowed.status_code == 201
        assert allowed.data["archetype"] == "cashier"
        assert allowed.data["email"] == newcomer.email


def test_invite_and_patch_assign_department():
    tenant = make_tenant("t_invite_dept")
    owner = make_user("invite_dept_owner")
    make_membership(owner, tenant, role="owner")
    newcomer = make_user("invite_dept_newcomer")

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department, DepartmentAssignment, JobCategory
        dept = Department.objects.get(name="Finance")
        job = JobCategory.objects.get(name="Cashier", department=dept)

        invite = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": newcomer.email, "role": "staff", "archetype": "cashier",
            "department_id": str(dept.id), "job_category_id": str(job.id),
        })
        assert invite.status_code == 201
        assert invite.data["department_name"] == "Finance"
        assert invite.data["job_category_name"] == "Cashier"
        assert DepartmentAssignment.objects.get(user=newcomer).department_id == dept.id

        membership_id = invite.data["id"]
        ops = Department.objects.get(name="Operations")
        patched = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=membership_id, data={
            "department_id": str(ops.id), "archetype": "hod",
        })
        assert patched.status_code == 200
        assert patched.data["department_name"] == "Operations"
        assert patched.data["archetype"] == "hod"


def test_invite_home_and_extra_department_seats():
    tenant = make_tenant("t_invite_seats")
    owner = make_user("invite_seats_owner")
    make_membership(owner, tenant, role="owner")
    newcomer = make_user("invite_seats_newcomer")

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department, DepartmentAssignment
        decl = Department.objects.get(name="Declaration")
        ops = Department.objects.get(name="Operations")
        invite = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": newcomer.email,
            "role": "staff",
            "home_department_id": str(decl.id),
            "home_seat": "head",
            "extra_assignments": [{"department_id": str(ops.id), "seat": "head"}],
        })
        assert invite.status_code == 201, invite.data
        assert invite.data["home_seat"] == "head"
        assert invite.data["department_name"] == "Declaration"
        assert invite.data["archetype"] == "hod"
        extras = [a for a in invite.data["assignments"] if not a["is_home"]]
        assert len(extras) == 1
        assert extras[0]["department_name"] == "Operations"
        assert extras[0]["seat"] == "staff"
        assert DepartmentAssignment.objects.filter(user=newcomer).count() == 2
        extra_row = DepartmentAssignment.objects.get(user=newcomer, is_home=False)
        assert extra_row.seat == "staff"


def test_patch_extras_keeps_existing_can_pay():
    tenant = make_tenant("t_patch_keep_pay")
    owner = make_user("patch_keep_pay_owner")
    make_membership(owner, tenant, role="owner")
    newcomer = make_user("patch_keep_pay_newcomer")

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department, DepartmentAssignment
        finance = Department.objects.get(name="Finance")
        ops = Department.objects.get(name="Operations")
        invite = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": newcomer.email,
            "role": "staff",
            "home_department_id": str(finance.id),
            "home_seat": "staff",
            "can_pay": True,
        })
        assert invite.status_code == 201, invite.data
        assert invite.data["can_pay"] is True
        patched = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=invite.data["id"], data={
            "home_department_id": str(finance.id),
            "home_seat": "staff",
            "extra_assignments": [{"department_id": str(ops.id), "seat": "head"}],
        })
        assert patched.status_code == 200, patched.data
        assert patched.data["can_pay"] is True
        extras = [a for a in patched.data["assignments"] if not a["is_home"]]
        assert extras[0]["department_name"] == "Operations"
        assert extras[0]["seat"] == "staff"
        home = DepartmentAssignment.objects.get(user=newcomer, is_home=True)
        assert home.can_pay is True


def test_invite_and_patch_assign_branch():
    tenant = make_tenant("t_invite_branch")
    owner = make_user("invite_branch_owner")
    make_membership(owner, tenant, role="owner")
    newcomer = make_user("invite_branch_newcomer")

    with schema_context(tenant.schema_name):
        from apps.branches.models import Branch, BranchAuthorization
        hq = Branch.objects.create(name="HQ", branch_code="TM1")
        other = Branch.objects.create(name="Warehouse", branch_code="TM2")

        invite = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": newcomer.email, "role": "staff", "archetype": "cashier",
            "branch_id": str(hq.id),
        })
        assert invite.status_code == 201
        assert invite.data["branch_id"] == str(hq.id)
        assert invite.data["branch_name"] == "HQ"
        assert BranchAuthorization.objects.filter(user=newcomer, branch=hq).exists()

        membership_id = invite.data["id"]
        patched = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=membership_id, data={
            "branch_id": str(other.id),
        })
        assert patched.status_code == 200
        assert patched.data["branch_name"] == "Warehouse"
        assert not BranchAuthorization.objects.filter(user=newcomer, branch=hq).exists()
        assert BranchAuthorization.objects.filter(user=newcomer, branch=other).exists()

        cleared = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=membership_id, data={
            "branch_id": None,
        })
        assert cleared.status_code == 200
        assert cleared.data["branch_id"] is None
        assert not BranchAuthorization.objects.filter(user=newcomer).exists()


def test_can_suspend_the_only_cashier():
    """Cashiers are not last-approver protected — only Head of Finance is."""
    tenant = make_tenant("t_last_cashier")
    owner = make_user("last_cashier_owner")
    make_membership(owner, tenant, role="owner")
    cashier = make_user("last_cashier_member")
    cashier_membership = make_membership(cashier, tenant, archetype="cashier")

    with schema_context(tenant.schema_name):
        resp = call(TeamMemberView, {"patch": "patch"}, owner, tenant, pk=cashier_membership.pk, data={"status": "suspended"})
    assert resp.status_code == 200
    cashier_membership.refresh_from_db()
    assert cashier_membership.status == "suspended"


def test_invite_job_title_derives_can_pay():
    tenant = make_tenant("t_invite_job_pay")
    owner = make_user("invite_job_pay_owner")
    make_membership(owner, tenant, role="owner")
    cashier_user = make_user("invite_job_pay_cashier")
    accountant_user = make_user("invite_job_pay_acct")

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department, JobCategory
        finance = Department.objects.get(name="Finance")
        cashier_job = JobCategory.objects.get(department=finance, name="Cashier")
        accountant_job = JobCategory.objects.get(department=finance, name="Accountant")

        cashier_invite = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": cashier_user.email,
            "role": "staff",
            "home_department_id": str(finance.id),
            "home_seat": "staff",
            "job_category_id": str(cashier_job.id),
        })
        assert cashier_invite.status_code == 201, cashier_invite.data
        assert cashier_invite.data["job_category_name"] == "Cashier"
        assert cashier_invite.data["can_pay"] is True
        assert cashier_invite.data["archetype"] == "cashier"

        accountant_invite = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": accountant_user.email,
            "role": "staff",
            "home_department_id": str(finance.id),
            "home_seat": "staff",
            "job_category_id": str(accountant_job.id),
        })
        assert accountant_invite.status_code == 201, accountant_invite.data
        assert accountant_invite.data["job_category_name"] == "Accountant"
        assert accountant_invite.data["can_pay"] is False
        assert accountant_invite.data["archetype"] == "none"


def test_invite_unknown_email_creates_pending_invite_not_user():
    tenant = make_tenant("t_invite_pending")
    owner = make_user("invite_pending_owner")
    make_membership(owner, tenant, role="owner")

    with schema_context(tenant.schema_name):
        resp = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": "brand-new-invitee@example.com", "role": "staff",
        })
    assert resp.status_code == 201, resp.data
    assert resp.data["status"] == "invited"
    assert resp.data["email"] == "brand-new-invitee@example.com"
    assert resp.data["invite_code"]
    assert not User.objects.filter(email__iexact="brand-new-invitee@example.com").exists()
    invite = WorkspaceInvite.objects.get(code=resp.data["invite_code"])
    assert invite.tenant_id == tenant.id
    assert invite.is_valid


def test_accept_invite_creates_user_membership_and_handoff():
    tenant = make_tenant("t_invite_accept")
    owner = make_user("invite_accept_owner")
    make_membership(owner, tenant, role="owner")

    with schema_context(tenant.schema_name):
        from apps.departments.models import Department
        decl = Department.objects.get(name="Declaration")
        invited = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": "accept.me@example.com",
            "role": "staff",
            "home_department_id": str(decl.id),
            "home_seat": "head",
        })
    assert invited.status_code == 201, invited.data
    code = invited.data["invite_code"]

    preview = call(InvitePreviewView, {"get": "get"}, authenticated=False, data={"code": code})
    assert preview.status_code == 200
    assert preview.data["email"] == "accept.me@example.com"
    assert preview.data["needs_account"] is True
    assert preview.data["tenant_name"] == tenant.name

    accepted = call(InviteAcceptView, {"post": "post"}, authenticated=False, data={
        "code": code,
        "first_name": "Asha",
        "last_name": "Mwinyi",
        "password": "InvitePass-4567",
    })
    assert accepted.status_code == 201, accepted.data
    assert accepted.data["handoff_code"]
    user = User.objects.get(email="accept.me@example.com")
    assert user.first_name == "Asha"
    assert user.check_password("InvitePass-4567")
    membership = Membership.objects.get(user=user, tenant=tenant)
    assert membership.status == "active"
    assert membership.role == "staff"
    with schema_context(tenant.schema_name):
        from apps.departments.models import DepartmentAssignment
        assignment = DepartmentAssignment.objects.get(user=user, is_home=True)
        assert assignment.department.name == "Declaration"
        assert assignment.seat == "head"
    invite = WorkspaceInvite.objects.get(code=code)
    assert invite.accepted_at is not None


def test_expired_or_unknown_invite_cannot_be_accepted():
    resp = call(InvitePreviewView, {"get": "get"}, authenticated=False, data={"code": "not-a-real-code"})
    assert resp.status_code == 400
    denied = call(InviteAcceptView, {"post": "post"}, authenticated=False, data={
        "code": "not-a-real-code",
        "first_name": "Asha",
        "last_name": "Mwinyi",
        "password": "InvitePass-4567",
    })
    assert denied.status_code == 400


def test_reinvite_refreshes_pending_invite_and_list_includes_it():
    tenant = make_tenant("t_invite_refresh")
    owner = make_user("invite_refresh_owner")
    make_membership(owner, tenant, role="owner")
    staff = make_user("invite_refresh_staff")
    make_membership(staff, tenant)

    with schema_context(tenant.schema_name):
        first = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": "refresh.me@example.com", "role": "staff",
        })
        assert first.status_code == 201
        old_code = first.data["invite_code"]
        second = call(TeamView, {"post": "post"}, owner, tenant, data={
            "email": "refresh.me@example.com", "role": "admin",
        })
        assert second.status_code == 201
        assert second.data["invite_code"] != old_code
        assert second.data["role"] == "admin"
        assert WorkspaceInvite.objects.filter(email="refresh.me@example.com", tenant=tenant).count() == 1

        listed = call(TeamView, {"get": "get"}, owner, tenant)
        invited_rows = [row for row in listed.data if row["status"] == "invited"]
        assert len(invited_rows) == 1
        assert invited_rows[0]["invite_code"]

        as_staff = call(TeamView, {"get": "get"}, staff, tenant)
        staff_invited = [row for row in as_staff.data if row["status"] == "invited"]
        assert len(staff_invited) == 1
        assert staff_invited[0]["invite_code"] is None

        revoked = call(TeamInviteView, {"delete": "delete"}, owner, tenant, pk=second.data["id"])
        assert revoked.status_code == 204
        assert not WorkspaceInvite.objects.pending().filter(tenant=tenant).exists()


def test_team_list_search_matches_name_and_skips_invites():
    tenant = make_tenant("t_team_search")
    owner = make_user("team_search_owner")
    owner.first_name = "Amina"
    owner.last_name = "Mwamba"
    owner.save(update_fields=["first_name", "last_name"])
    other = make_user("team_search_other")
    other.first_name = "John"
    other.last_name = "Doe"
    other.save(update_fields=["first_name", "last_name"])
    make_membership(owner, tenant, role="owner")
    make_membership(other, tenant)
    WorkspaceInvite.issue(email="pending.search@example.com", tenant=tenant, invited_by=owner)

    with schema_context(tenant.schema_name):
        listed = call(TeamView, {"get": "get"}, owner, tenant)
        assert any(row.get("status") == "invited" for row in listed.data)

        searched = call(TeamView, {"get": "get"}, owner, tenant, data={"search": "amina", "status": "active"})
        assert searched.status_code == 200
        names = [row["display_name"].lower() for row in searched.data]
        assert any("amina" in name for name in names)
        assert not any("john" in name for name in names)
        assert all(row.get("user_id") for row in searched.data)
        assert not any(row.get("status") == "invited" for row in searched.data)

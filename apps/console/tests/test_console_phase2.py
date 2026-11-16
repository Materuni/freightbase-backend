"""Console phase 2: editing plans, finding people across workspaces, and the
console team -- invites by link or code, role changes, the last founder."""
from decimal import Decimal

import pytest
from rest_framework.test import APIRequestFactory

from apps.accounts.models import Membership
from apps.billing.models import Entitlement, Plan, PlanEntitlement, PlatformConfiguration
from apps.console import team, views
from apps.console.models import PlatformAuditLog, PlatformInvite
from apps.console.tests.test_console import call, person, workspace

pytestmark = pytest.mark.django_db
STRONG = "Ship-it-2026!"


def public(view, data):
    return view.as_view()(APIRequestFactory().post("/", data, format="json"))


# ── plans ──

def test_only_a_founder_edits_plans_and_every_change_is_logged():
    founder, sales = person("founder"), person("sales")
    assert call(views.PlanManageView, sales).status_code == 403
    made = call(views.PlanManageView, founder, "post", {"name": "Fleet Pro", "monthly_price": "350,000", "user_cap": 25})
    assert made.status_code == 201, made.data
    assert made.data["code"] == "fleet-pro" and made.data["monthly_price"] == "350000.00"
    edited = call(views.PlanEditView, founder, "patch", {"monthly_price": "400000", "user_cap": "unlimited"}, code="fleet-pro")
    assert edited.status_code == 200 and edited.data["user_cap"] is None
    assert PlatformAuditLog.objects.filter(action="plan_updated", details__plan="fleet-pro").exists()
    dup = call(views.PlanManageView, founder, "post", {"name": "Fleet Pro", "monthly_price": "1"})
    assert dup.status_code == 400


def test_a_plan_in_use_cannot_be_archived_and_features_toggle():
    founder = person("founder")
    plan = Plan.objects.create(code="busy", name="Busy", monthly_price=Decimal("1000"))
    workspace(plan=plan)
    assert call(views.PlanEditView, founder, "post", code="busy", action="archive").status_code == 400
    feature = Entitlement.objects.create(code="fuel-x", name="Fuel X")
    ok = call(views.PlanEditView, founder, "post", {"code": "fuel-x", "included": True}, code="busy", action="features")
    assert ok.status_code == 200
    assert PlanEntitlement.objects.get(plan=plan, entitlement=feature).enabled_by_default is True


def test_trial_length_is_bounded():
    founder = person("founder")
    assert call(views.TrialSettingView, founder, "patch", {"trial_duration_days": 120}).status_code == 400
    assert call(views.TrialSettingView, founder, "patch", {"trial_duration_days": 21}).status_code == 200
    assert PlatformConfiguration.get_solo().trial_duration_days == 21


# ── people ──

def test_support_finds_people_across_workspaces_and_can_deactivate():
    support, sales = person("support"), person("sales")
    tenant = workspace()
    worker = person()
    Membership.objects.create(user=worker, tenant=tenant, role="admin")
    assert call(views.UserSearchView, sales).status_code == 403
    found = call(views.UserSearchView, support, data={"search": tenant.name[:12]})
    assert found.status_code == 200 and [u["email"] for u in found.data["results"]] == [worker.email]
    assert found.data["results"][0]["workspaces"][0]["role"] == "admin"
    assert call(views.UserActionView, support, "post", pk=worker.pk, action="deactivate").status_code == 400  # reason
    assert call(views.UserActionView, support, "post", {"reason": "Left company"}, pk=worker.pk,
                action="deactivate").status_code == 200
    worker.refresh_from_db()
    assert worker.is_active is False
    assert call(views.UserActionView, support, "post", pk=worker.pk, action="reset-link").status_code == 400
    call(views.UserActionView, support, "post", pk=worker.pk, action="reactivate")
    link = call(views.UserActionView, support, "post", pk=worker.pk, action="reset-link")
    assert link.status_code == 200 and "/reset-password?uid=" in link.data["link"]


def test_a_founder_cannot_be_deactivated_from_people():
    support, founder = person("support"), person("founder")
    r = call(views.UserActionView, support, "post", {"reason": "x"}, pk=founder.pk, action="deactivate")
    assert r.status_code == 400


# ── team & invites ──

def test_invite_by_link_creates_the_account_and_signs_in():
    founder = person("founder")
    made = call(views.TeamInviteView, founder, "post", {"email": "New.Person@Example.com", "role": "finance"})
    assert made.status_code == 201, made.data
    token = made.data["link"].split("token=")[1]
    assert len(made.data["code"]) == 6
    looked = public(views.InviteLookupView, {"token": token})
    assert looked.status_code == 200 and looked.data["has_account"] is False and looked.data["role"] == "finance"
    weak = public(views.InviteAcceptView, {"token": token, "first_name": "Neema", "password": "123"})
    assert weak.status_code == 400
    ok = public(views.InviteAcceptView, {"token": token, "first_name": "Neema", "password": STRONG})
    assert ok.status_code == 201, ok.data
    assert ok.data["user"]["role"] == "finance" and ok.data["user"]["email"] == "new.person@example.com"
    again = public(views.InviteAcceptView, {"token": token, "first_name": "Neema", "password": STRONG})
    assert again.status_code == 400  # one use only


def test_invite_by_code_and_an_existing_account_needs_its_password():
    founder, existing = person("founder"), person()
    made = call(views.TeamInviteView, founder, "post", {"email": existing.email, "role": "support"})
    code = made.data["code"]
    wrong = "000000" if code != "000000" else "111111"
    assert public(views.InviteLookupView, {"email": existing.email, "code": wrong}).status_code == 400
    assert public(views.InviteAcceptView, {"email": existing.email, "code": code, "password": "nope"}).status_code == 400
    invite = PlatformInvite.objects.get(email=existing.email.lower())
    assert invite.attempts == 2  # wrong code + wrong password both counted
    ok = public(views.InviteAcceptView, {"email": existing.email, "code": code, "password": "pw-12345"})
    assert ok.status_code == 201, ok.data
    existing.refresh_from_db()
    assert existing.platform_role == "support"


def test_five_wrong_codes_close_the_invite():
    founder = person("founder")
    _, _, code, _ = team.create_invite(founder, "brute@example.com", "sales")
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(5):
        public(views.InviteLookupView, {"email": "brute@example.com", "code": wrong})
    assert public(views.InviteLookupView, {"email": "brute@example.com", "code": code}).status_code == 400


def test_a_new_invite_replaces_the_old_and_revoke_closes_it():
    founder = person("founder")
    first = call(views.TeamInviteView, founder, "post", {"email": "twice@example.com", "role": "sales"})
    second = call(views.TeamInviteView, founder, "post", {"email": "twice@example.com", "role": "sales"})
    old_token = first.data["link"].split("token=")[1]
    assert public(views.InviteLookupView, {"token": old_token}).status_code == 400
    call(views.TeamInviteView, founder, "post", pk=second.data["id"], action="revoke")
    assert public(views.InviteLookupView, {"token": second.data["link"].split("token=")[1]}).status_code == 400


def test_roles_change_on_screen_but_the_last_founder_stays():
    founder, other = person("founder"), person("sales")
    assert call(views.TeamView, other).status_code == 403
    listed = call(views.TeamView, founder)
    assert {m["email"] for m in listed.data["members"]} >= {founder.email, other.email}
    assert call(views.TeamMemberView, founder, "patch", {"role": "finance"}, pk=other.pk).status_code == 200
    assert call(views.TeamMemberView, founder, "patch", {"role": "sales"}, pk=founder.pk).status_code == 400  # self
    assert call(views.TeamMemberView, founder, "delete", pk=founder.pk).status_code == 400
    assert call(views.TeamMemberView, founder, "delete", pk=other.pk).status_code == 204
    other.refresh_from_db()
    assert other.platform_role == ""
    # A second founder can't demote the only *other* founder if that leaves none.
    second = person("founder")
    for f in type(founder).objects.filter(platform_role="founder").exclude(pk__in=[founder.pk, second.pk]):
        f.platform_role = ""
        f.save()
    assert call(views.TeamMemberView, second, "patch", {"role": "sales"}, pk=founder.pk).status_code == 200
    founder.refresh_from_db()
    assert call(views.TeamMemberView, founder, "patch", {"role": "sales"}, pk=second.pk).status_code == 403  # no longer founder

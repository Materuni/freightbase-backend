"""Platform console: its own sign-in, role-based access, and the actions on
workspaces -- each one changing the subscription and leaving an audit row."""
import uuid
from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.billing.models import Plan, Subscription
from apps.console import views
from apps.console.models import PlatformAuditLog, PlatformPayment
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db
CONSOLE = {"scope": "console"}


def person(role=""):
    name = f"c{uuid.uuid4().hex[:8]}"
    return User.objects.create_user(username=name, email=f"{name}@example.com", password="pw-12345",
                                    first_name="Asha", last_name=role.title() or "Member", platform_role=role)


def workspace(status="trialing", plan=None):
    name = f"t_console_{uuid.uuid4().hex[:8]}"
    tenant = Tenant.objects.create(schema_name=name, name=name.replace("_", " ").title(), schema_status="pending")
    plan = plan or Plan.objects.get_or_create(code="growth", defaults={"name": "Growth", "monthly_price": Decimal("150000")})[0]
    Subscription.objects.create(tenant=tenant, plan=plan, status=status, is_trial=status == "trialing",
                                trial_started_at=timezone.now(), trial_ends_at=timezone.now() + timedelta(days=3))
    return tenant


def call(view, user, method="get", data=None, token=CONSOLE, **kwargs):
    factory = APIRequestFactory()
    req = getattr(factory, method)("/", data or {}, format="json")
    force_authenticate(req, user=user, token=token)
    return view.as_view()(req, **kwargs)


def test_sign_in_needs_a_platform_role_and_gives_a_console_token():
    nobody, founder = person(), person("founder")
    factory = APIRequestFactory()
    denied = views.ConsoleLoginView.as_view()(factory.post("/", {"email": nobody.email, "password": "pw-12345"}, format="json"))
    assert denied.status_code == 400
    ok = views.ConsoleLoginView.as_view()(factory.post("/", {"email": founder.email.upper(), "password": "pw-12345"}, format="json"))
    assert ok.status_code == 200, ok.data
    from rest_framework_simplejwt.tokens import AccessToken
    assert AccessToken(ok.data["access"])["scope"] == "console"
    assert ok.data["user"]["role"] == "founder" and "record_payment" in ok.data["user"]["capabilities"]


def test_a_workspace_session_or_a_missing_role_cannot_open_the_console():
    founder, nobody = person("founder"), person()
    assert call(views.OverviewView, founder, token={}).status_code == 403  # workspace token: no console scope
    assert call(views.OverviewView, nobody).status_code == 403             # console token, role taken away
    assert call(views.OverviewView, founder).status_code == 200


def test_roles_see_and_do_only_their_part():
    tenant = workspace()
    support, finance, sales = person("support"), person("finance"), person("sales")

    overview = call(views.OverviewView, support)
    assert overview.status_code == 200 and "money" not in overview.data          # support: no money
    assert "money" in call(views.OverviewView, finance).data

    assert call(views.WorkspaceListView, support).status_code == 200
    pay = {"amount": "150,000", "months": 1}
    assert call(views.WorkspaceActionView, support, "post", pay, pk=tenant.id, action="payments").status_code == 403
    assert call(views.WorkspaceActionView, sales, "post", pay, pk=tenant.id, action="payments").status_code == 403
    assert call(views.WorkspaceActionView, finance, "post", {"days": 7}, pk=tenant.id, action="extend-trial").status_code == 403
    assert call(views.ActivityView, finance).status_code == 403                  # full log: founder only


def test_record_payment_activates_the_subscription_and_is_logged():
    tenant = workspace()
    finance = person("finance")
    resp = call(views.WorkspaceActionView, finance, "post",
                {"amount": "300,000", "currency": "tzs", "method": "bank_transfer", "reference": "CRDB-991",
                 "paid_on": date.today().isoformat(), "months": 2}, pk=tenant.id, action="payments")
    assert resp.status_code == 201, resp.data
    payment = PlatformPayment.objects.get(tenant=tenant)
    assert payment.amount == Decimal("300000.00") and payment.currency == "TZS" and payment.months == 2
    assert payment.recorded_by == finance and payment.period_start == date.today()
    sub = Subscription.objects.get(tenant=tenant)
    assert sub.status == "active" and not sub.is_trial and sub.last_payment_reference == "CRDB-991"
    assert timezone.localtime(sub.current_period_end).date() == payment.period_end
    entry = PlatformAuditLog.objects.get(tenant=tenant, action="record_payment")
    assert entry.actor == finance and entry.actor_role == "finance"

    bad = call(views.WorkspaceActionView, finance, "post", {"amount": "0"}, pk=tenant.id, action="payments")
    assert bad.status_code == 400


def test_extend_trial_suspend_and_reactivate():
    tenant = workspace()
    founder = person("founder")
    before = Subscription.objects.get(tenant=tenant).trial_ends_at
    assert call(views.WorkspaceActionView, founder, "post", {"days": 14, "reason": "Demo next week"},
                pk=tenant.id, action="extend-trial").status_code == 200
    after = Subscription.objects.get(tenant=tenant).trial_ends_at
    assert after - before == timedelta(days=14)

    no_reason = call(views.WorkspaceActionView, founder, "post", {}, pk=tenant.id, action="suspend")
    assert no_reason.status_code == 400
    assert call(views.WorkspaceActionView, founder, "post", {"reason": "Unpaid 60 days"},
                pk=tenant.id, action="suspend").status_code == 200
    tenant.refresh_from_db()
    assert tenant.status == "suspended"
    r = call(views.WorkspaceActionView, founder, "post", {}, pk=tenant.id, action="reactivate")
    assert r.status_code == 200, r.data
    tenant.refresh_from_db()
    assert tenant.status == "active"
    assert list(PlatformAuditLog.objects.filter(tenant=tenant).values_list("action", flat=True).order_by("created_at")) == [
        "extend_trial", "suspend", "reactivate"]


def test_workspace_list_and_detail():
    tenant = workspace(status="active")
    sales = person("sales")
    listing = call(views.WorkspaceListView, sales)
    assert listing.status_code == 200
    row = next(r for r in listing.data["results"] if r["id"] == str(tenant.id))
    assert row["subscription_status"] == "active" and row["plan"] == "growth" and "monthly_price" in row
    detail = call(views.WorkspaceDetailView, sales, pk=tenant.id)
    assert detail.status_code == 200 and "payments" not in detail.data   # sales: no payments list
    assert "features" in detail.data and detail.data["usage"] is None      # schema not built in this test

"""Online payments: checkout → provider → webhook → status check → credit,
and the shared apply_payment path, plan-change policy and lapse sweep."""
import json
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIRequestFactory

from apps.accounts.models import User
from apps.billing.models import Checkout, PaymentEvent, Plan, Subscription
from apps.billing.services import payments
from apps.billing import views
from apps.console.models import PlatformAuditLog, PlatformPayment
from apps.integrations.payments.sandbox import sign
from apps.tenants.models import Tenant

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def sandbox(settings):
    settings.PAYMENT_PROVIDER = "sandbox"
    settings.PAYMENT_ALLOW_SANDBOX = True
    settings.PAYMENT_GRACE_DAYS = 7


def plan(code, price):
    return Plan.objects.get_or_create(code=code, defaults={"name": code.title(), "monthly_price": Decimal(price)})[0]


def workspace(status="trialing", on=None, period_end=None):
    name = f"t_pay_{uuid.uuid4().hex[:8]}"
    tenant = Tenant.objects.create(schema_name=name, name=name.title(), schema_status="pending")
    Subscription.objects.create(tenant=tenant, plan=on or plan("starter", "50000"), status=status,
                                is_trial=status == "trialing", trial_ends_at=timezone.now() + timedelta(days=3),
                                current_period_end=period_end)
    return tenant


def owner():
    n = uuid.uuid4().hex[:8]
    return User.objects.create_user(username=f"o{n}", email=f"o{n}@example.com", password="pw-12345")


def webhook(body: dict, signature=None):
    raw = json.dumps(body).encode()
    req = APIRequestFactory().post("/", raw, content_type="application/json",
                                   HTTP_X_SANDBOX_SIGNATURE=signature if signature is not None else sign(raw))
    return views.PaymentWebhookView.as_view()(req, provider="sandbox")


def test_checkout_paid_via_webhook_credits_once_and_switches_plan():
    tenant, growth = workspace(), plan("growth", "150000")
    c = payments.start_checkout(owner(), tenant, "growth", 3, "0712 345 678", "M-Pesa")
    assert c.status == "pending" and c.amount == Decimal("450000") and c.provider_reference.startswith("SBX-")
    assert c.redirect_url == "" and c.phone == "255712345678" and "255712345678" in c.instructions

    # A webhook alone credits nothing: the provider's status says still pending.
    assert webhook({"event": "payment.updated", "reference": c.provider_reference}).status_code == 200
    c.refresh_from_db()
    assert c.status == "pending" and not PlatformPayment.objects.filter(tenant=tenant).exists()

    code, outcome = payments.sandbox_complete(c.provider_reference, "paid")
    assert (code, outcome) == (200, "checkout_paid")
    c.refresh_from_db()
    sub = Subscription.objects.get(tenant=tenant)
    assert c.status == "paid" and c.payment.provider == "sandbox" and c.payment.months == 3
    assert sub.status == "active" and sub.plan == growth
    assert PlatformAuditLog.objects.filter(tenant=tenant, action="record_payment", actor_role="system").exists()

    # Repeated webhook: nothing new.
    webhook({"event": "payment.updated", "reference": c.provider_reference})
    assert PlatformPayment.objects.filter(tenant=tenant).count() == 1
    assert PaymentEvent.objects.filter(checkout=c, source="webhook").count() >= 2


def test_unsigned_webhook_is_stored_and_rejected():
    tenant = workspace()
    c = payments.start_checkout(owner(), tenant, "starter", 1, "0754000111", "Airtel Money")
    c.provider_data = {"sandbox_outcome": "paid"}
    c.save()
    r = webhook({"event": "payment.updated", "reference": c.provider_reference}, signature="forged")
    assert r.status_code == 400
    assert PaymentEvent.objects.get(source="webhook", provider_reference=c.provider_reference).outcome == "rejected"
    c.refresh_from_db()
    assert c.status == "pending"
    assert PlatformAuditLog.objects.filter(action="webhook_rejected").exists()


def test_failed_and_expired_checkouts():
    tenant = workspace()
    c = payments.start_checkout(owner(), tenant, "starter", 1, "0754000111", "Airtel Money")
    payments.sandbox_complete(c.provider_reference, "failed")
    c.refresh_from_db()
    assert c.status == "failed" and "declined" in c.failure_reason

    old = payments.start_checkout(owner(), tenant, "starter", 1, "0754000111", "Airtel Money")
    Checkout.objects.filter(pk=old.pk).update(expires_at=timezone.now() - timedelta(minutes=1),
                                              created_at=timezone.now() - timedelta(days=2))
    assert payments.reconcile_pending_checkouts() == 1
    old.refresh_from_db()
    assert old.status == "expired"


def test_late_payment_on_expired_checkout_is_still_credited():
    tenant = workspace()
    c = payments.start_checkout(owner(), tenant, "starter", 1, "0754000111", "Airtel Money")
    Checkout.objects.filter(pk=c.pk).update(status="expired")
    payments.sandbox_complete(c.provider_reference, "paid")
    c.refresh_from_db()
    assert c.status == "paid"
    assert PlatformAuditLog.objects.filter(action="checkout_late_payment").exists()


def test_amount_mismatch_is_not_credited():
    from apps.integrations.payments import ProviderStatus
    tenant = workspace()
    c = payments.start_checkout(owner(), tenant, "starter", 1, "0754000111", "Airtel Money")
    assert payments.confirm_checkout(c.pk, ProviderStatus("paid", amount=Decimal("100"), currency="TZS")) == "amount_mismatch"
    c.refresh_from_db()
    assert c.status == "pending" and not PlatformPayment.objects.filter(tenant=tenant).exists()


def test_online_payments_off_means_no_checkout(settings):
    settings.PAYMENT_PROVIDER = ""
    with pytest.raises(ValueError):
        payments.start_checkout(owner(), workspace(), "starter", 1, "0754000111", "Airtel Money")
    assert payments.sandbox_complete("SBX-X", "paid")[0] == 404


def test_cheaper_plan_paid_in_advance_waits_for_period_end_then_sweep_applies_it():
    growth, starter = plan("growth", "150000"), plan("starter", "50000")
    end = timezone.now() + timedelta(days=10)
    tenant = workspace("active", on=growth, period_end=end)
    payments.apply_payment(tenant, amount="50000", method="mobile_money", months=1, plan=starter,
                           provider="sandbox", provider_reference="X1")
    sub = Subscription.objects.get(tenant=tenant)
    assert sub.plan == growth and sub.next_plan == starter
    assert sub.current_period_end.date() > end.date()  # added after the running period

    Subscription.objects.filter(pk=sub.pk).update(next_plan_at=timezone.now() - timedelta(minutes=1))
    assert payments.sweep_subscriptions()["plan_changes"] == 1
    sub.refresh_from_db()
    assert sub.plan == starter and sub.next_plan is None


def test_lapsed_subscription_goes_past_due_then_limited():
    tenant = workspace("active", period_end=timezone.now() - timedelta(days=1))
    assert payments.sweep_subscriptions()["past_due"] == 1
    assert Subscription.objects.get(tenant=tenant).status == "past_due"
    Subscription.objects.filter(tenant=tenant).update(current_period_end=timezone.now() - timedelta(days=8))
    assert payments.sweep_subscriptions()["limited"] == 1
    assert Subscription.objects.get(tenant=tenant).status == "limited"


def test_manual_and_online_share_the_ledger_and_duplicate_provider_refs_fail():
    tenant = workspace()
    payments.apply_payment(tenant, amount="50000", provider="sandbox", provider_reference="SAME", method="card")
    with pytest.raises(ValueError):
        payments.apply_payment(tenant, amount="50000", provider="sandbox", provider_reference="SAME", method="card")
    finance = owner()
    payments.apply_payment(tenant, amount="50000", actor=finance, reference="CRDB-1")
    assert set(PlatformPayment.objects.filter(tenant=tenant).values_list("provider", flat=True)) == {"sandbox", "manual"}


def test_phone_and_network_are_required_for_mobile_money():
    tenant = workspace()
    with pytest.raises(ValueError):
        payments.start_checkout(owner(), tenant, "starter", 1, "12345", "M-Pesa")
    with pytest.raises(ValueError):
        payments.start_checkout(owner(), tenant, "starter", 1, "0712345678", "")
    assert payments.normalize_phone("+255 712 345 678") == "255712345678"


def test_limited_workspace_is_read_only_except_billing_and_sign_in():
    from django.test import RequestFactory
    from apps.billing.middleware import LimitedSubscriptionMiddleware
    tenant = workspace("limited")
    mw = LimitedSubscriptionMiddleware(lambda r: __import__("django.http").http.HttpResponse("ok"))

    def call(method, path):
        req = getattr(RequestFactory(), method)(path)
        req.tenant = tenant
        return mw(req).status_code

    assert call("post", "/api/v1/clearance/files/") == 402
    assert call("patch", "/api/v1/trips/1/") == 402
    assert call("get", "/api/v1/clearance/files/") == 200
    assert call("post", "/api/v1/billing/checkouts/") == 200
    assert call("post", "/api/v1/auth/login/") == 200
    Subscription.objects.filter(tenant=tenant).update(status="past_due")
    assert call("post", "/api/v1/clearance/files/") == 200


def test_quote_matches_what_payment_will_do():
    growth, starter = plan("growth", "150000"), plan("starter", "50000")
    end = timezone.now() + timedelta(days=10)
    tenant = workspace("active", on=growth, period_end=end)
    q = payments.quote(tenant, "starter", 3)
    assert q["amount"] == "150000.00" and q["plan_change"] == "scheduled" and q["extends_current_period"] is True
    assert q["period_start"] == timezone.localtime(end).date().isoformat()
    assert payments.quote(tenant, "growth", 1)["plan_change"] == "same"
    trial = workspace("trialing", on=starter)
    assert payments.quote(trial, "growth", 1)["plan_change"] == "now"
    with pytest.raises(ValueError):
        payments.quote(trial, "growth", 2)

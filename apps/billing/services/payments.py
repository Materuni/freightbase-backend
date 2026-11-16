"""Subscription money: the one path every payment takes, manual or online.

    Finance records a bank transfer in the console ──┐
    Provider webhook → status check confirms paid ───┼─→ apply_payment()
    Reconcile sweep → status check confirms paid ────┘     │
                                                           ├ PlatformPayment row (unique provider reference)
                                                           ├ subscription period extended / plan switched
                                                           └ PlatformAuditLog entry

Plan-change policy for payments (decided 2026-11):
  * During a trial, switching plan is free and immediate (ChangePlanView).
  * Paying for the same or a dearer plan: the plan switches when the money
    is confirmed; the paid months are added after the current paid period.
  * Paying in advance for a cheaper plan while a paid period is running:
    the switch is scheduled for when that period ends.
  * A lapsed/limited workspace that pays: plan switches now, period starts now.
"""
import calendar
import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.billing.models import Checkout, PaymentEvent, Plan, Subscription

CHECKOUT_MONTHS = (1, 3, 6, 12)
CHECKOUT_HOURS = 24
METHODS = ("bank_transfer", "mobile_money", "card", "cash", "other")


# ── helpers ───────────────────────────────────────────────────────────

def add_months(d: date, months: int) -> date:
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def parse_amount(value) -> Decimal:
    try:
        amount = Decimal(str(value).replace(",", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValueError("Enter the amount received.")
    if amount <= 0:
        raise ValueError("The amount must be more than zero.")
    return amount


def _log(actor, action, summary, tenant=None, **details):
    from apps.console.services import log
    return log(actor, action, summary, tenant, **details)


def _aware(d: date):
    return timezone.make_aware(datetime.combine(d, time.min))


def switch_plan(sub: Subscription, plan: Plan):
    """Put the subscription (and the tenant's denormalised plan) on `plan`."""
    sub.plan = plan
    sub.next_plan, sub.next_plan_at = None, None
    sub.save(update_fields=["plan", "next_plan", "next_plan_at", "updated_at"])
    tenant = sub.tenant
    if plan.code in dict(tenant.PLAN_CHOICES) and tenant.plan != plan.code:
        tenant.plan = plan.code
        tenant.save(update_fields=["plan", "updated_at"])


def workspace_url(tenant) -> str:
    """https://<sub>.shehena.co.tz (or http://<sub>.localhost:3000)."""
    domains = list(tenant.domains.all())
    primary = next((d for d in domains if d.is_primary), domains[0] if domains else None)
    sub = primary.domain.split(".")[0] if primary else tenant.schema_name
    scheme, _, host = settings.APP_SITE_URL.partition("://")
    return f"{scheme}://{sub}.{host}".rstrip("/")


def notify_billing_admins(tenant, title, body, level="info", kind="billing"):
    from django_tenants.utils import schema_context
    from apps.billing.tasks.trial_expiry import _tenant_billing_recipients
    from apps.notifications.services import notify
    try:
        with transaction.atomic(), schema_context(tenant.schema_name):  # savepoint: a failure can't poison the payment
            for m in _tenant_billing_recipients(tenant):
                notify(m.user, title, body, level=level, link="/billing", notification_type=kind)
    except Exception:  # noqa: BLE001 -- a missing schema must not undo a payment
        pass


def _period(sub, months, paid_on):
    """(start, end, running, current_end) for `months` paid on `paid_on`."""
    running = bool(sub.status == "active" and sub.current_period_end and sub.current_period_end > _aware(paid_on))
    current_end = timezone.localtime(sub.current_period_end).date() if running else None
    start = current_end if current_end and current_end >= paid_on else paid_on
    return start, add_months(start, months), running, current_end


def quote(tenant, plan_code: str, months) -> dict:
    """What paying for `plan` × `months` today would do -- shown on the
    checkout page before anyone pays, using the same rules as apply_payment."""
    from apps.billing.models import PlanEntitlement
    plan = Plan.objects.filter(code=plan_code).first()
    if plan is None:
        raise ValueError("Choose a plan.")
    try:
        months = int(months)
    except (TypeError, ValueError):
        months = 0
    if months not in CHECKOUT_MONTHS:
        raise ValueError("Pay for 1, 3, 6 or 12 months.")
    sub = Subscription.objects.select_related("plan").filter(tenant=tenant).first()
    if sub is None:
        raise ValueError("This workspace has no subscription yet.")
    today = timezone.localdate()
    start, end, running, current_end = _period(sub, months, today)
    if plan.pk == sub.plan_id:
        effect, effect_on = "same", None
    elif running and plan.monthly_price < sub.plan.monthly_price:
        effect, effect_on = "scheduled", current_end
    else:
        effect, effect_on = "now", today
    features = list(PlanEntitlement.objects.filter(plan=plan, enabled_by_default=True)
                    .values_list("entitlement__name", flat=True).order_by("entitlement__name"))
    return {
        "plan": {"code": plan.code, "name": plan.name, "description": plan.description, "user_cap": plan.user_cap,
                 "monthly_price": str(plan.monthly_price), "currency": plan.currency, "features": features},
        "current_plan": {"code": sub.plan.code, "name": sub.plan.name},
        "months": months, "amount": str(plan.monthly_price * months), "currency": plan.currency,
        "period_start": start.isoformat(), "period_end": end.isoformat(),
        "extends_current_period": running, "plan_change": effect,
        "plan_change_on": effect_on.isoformat() if effect_on else None,
        "month_options": list(CHECKOUT_MONTHS),
    }


# ── the one way money is credited ────────────────────────────────────

@transaction.atomic
def apply_payment(tenant, *, amount, currency="TZS", method="bank_transfer", months=1, paid_on=None,
                  reference="", notes="", actor=None, provider="manual", provider_reference="", plan=None):
    from apps.console.models import PlatformPayment
    from apps.core.models import StatusModel

    amount = parse_amount(amount)
    months = int(months or 1)
    if not 1 <= months <= 36:
        raise ValueError("A payment covers 1 to 36 months.")
    if method not in METHODS:
        raise ValueError("Choose how it was paid.")
    paid_on = paid_on or timezone.localdate()
    if isinstance(paid_on, str):
        paid_on = date.fromisoformat(paid_on)
    if paid_on > timezone.localdate():
        raise ValueError("The payment date can't be in the future.")
    sub = Subscription.objects.select_for_update().select_related("plan").filter(tenant=tenant).first()
    if sub is None:
        raise ValueError("This workspace has no subscription yet.")

    start, end, running, current_end = _period(sub, months, paid_on)

    plan_note = ""
    if plan is not None and plan.pk != sub.plan_id:
        if running and plan.monthly_price < sub.plan.monthly_price:
            sub.next_plan, sub.next_plan_at = plan, sub.current_period_end
            sub.save(update_fields=["next_plan", "next_plan_at", "updated_at"])
            plan_note = f"; moves to {plan.name} on {current_end:%d %b %Y}"
        else:
            before = sub.plan.name
            switch_plan(sub, plan)
            plan_note = f"; plan {before} → {plan.name}"
    elif plan is not None and sub.next_plan_id:
        sub.next_plan, sub.next_plan_at = None, None  # paid again for the current plan: drop the scheduled downgrade
        sub.save(update_fields=["next_plan", "next_plan_at", "updated_at"])

    try:
        with transaction.atomic():
            payment = PlatformPayment.objects.create(
                tenant=tenant, amount=amount, currency=(currency or "TZS").upper()[:3], method=method,
                reference=(reference or "").strip()[:120], paid_on=paid_on, months=months,
                period_start=start, period_end=end, notes=(notes or "").strip(), recorded_by=actor,
                provider=provider, provider_reference=(provider_reference or "").strip()[:120],
            )
    except IntegrityError:
        raise ValueError("This provider payment was already recorded.")

    sub.status, sub.is_trial = "active", False
    sub.payment_method = {"bank_transfer": "bank_transfer", "mobile_money": "mobile_money", "card": "card"}.get(method, "manual")
    sub.last_payment_at = timezone.now()
    sub.last_payment_reference = payment.reference[:100]
    sub.current_period_end = _aware(end)
    sub.save(update_fields=["status", "is_trial", "payment_method", "last_payment_at", "last_payment_reference",
                            "current_period_end", "updated_at"])
    if tenant.status != "active":
        # Not tenant.activate(): TenantMixin.activate() switches the DB
        # connection to the workspace's schema and shadows StatusModel's.
        StatusModel.activate(tenant, changed_by=actor)
    who = "recorded" if actor else f"received via {provider}"
    _log(actor, "record_payment",
         f"Payment {payment.currency} {payment.amount:,.2f} {who} ({months} month{'s' if months != 1 else ''}){plan_note}",
         tenant, payment=str(payment.id), amount=str(payment.amount), currency=payment.currency, method=method,
         reference=payment.reference, provider=provider, provider_reference=payment.provider_reference,
         period_start=start.isoformat(), period_end=end.isoformat(), plan=plan.code if plan else sub.plan.code)
    return payment


# ── online checkout ──────────────────────────────────────────────────

def normalize_phone(raw: str) -> str:
    """07XX XXX XXX / +255 7XX... / 2557XX... -> 2557XXXXXXXX (Tanzania)."""
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if digits.startswith("0") and len(digits) == 10:
        digits = "255" + digits[1:]
    elif len(digits) == 9:
        digits = "255" + digits
    if not (digits.startswith("255") and len(digits) == 12 and digits[3] in "67"):
        raise ValueError("Enter the mobile money number, e.g. 0712 345 678.")
    return digits


def start_checkout(user, tenant, plan_code: str, months, phone: str = "", network: str = "") -> Checkout:
    from apps.integrations.payments import get_provider, online_payments_enabled

    if not online_payments_enabled():
        raise ValueError("Online payment isn't available yet. Pay by bank transfer using the details on this page.")
    plan = Plan.objects.filter(code=plan_code).first()
    if plan is None:
        raise ValueError("Choose a plan.")
    try:
        months = int(months)
    except (TypeError, ValueError):
        months = 0
    if months not in CHECKOUT_MONTHS:
        raise ValueError("Pay for 1, 3, 6 or 12 months.")
    if not Subscription.objects.filter(tenant=tenant).exists():
        raise ValueError("This workspace has no subscription yet.")
    provider = get_provider()
    if provider.needs_phone:
        phone = normalize_phone(phone)
    if provider.networks and network not in provider.networks:
        raise ValueError("Choose the mobile money network.")
    checkout = Checkout.objects.create(
        tenant=tenant, plan=plan, months=months, amount=plan.monthly_price * months, currency=plan.currency,
        provider=provider.name, phone=(phone or "").strip()[:20], return_base=workspace_url(tenant),
        provider_data={"network": network} if network else {},
        started_by=user, expires_at=timezone.now() + timedelta(hours=CHECKOUT_HOURS),
    )
    try:
        started = provider.start_checkout(checkout)
    except Exception as exc:  # noqa: BLE001
        checkout.status, checkout.failure_reason = "failed", f"Couldn't start: {exc}"[:255]
        checkout.save(update_fields=["status", "failure_reason", "updated_at"])
        raise ValueError("Couldn't reach the payment provider. Try again in a few minutes.")
    checkout.provider_reference = started.provider_reference[:120]
    checkout.redirect_url = started.redirect_url[:500]
    checkout.instructions = started.instructions[:255]
    checkout.provider_data = {**checkout.provider_data, "start": started.raw}
    checkout.save(update_fields=["provider_reference", "redirect_url", "instructions", "provider_data", "updated_at"])
    _log(user, "checkout_started", f"Online checkout started: {plan.name} × {months} month{'s' if months != 1 else ''}, "
         f"{checkout.currency} {checkout.amount:,.0f}", tenant, checkout=str(checkout.id), provider=provider.name,
         provider_reference=checkout.provider_reference)
    return checkout


def check_checkout(checkout: Checkout, *, late_ok: bool = False) -> Checkout:
    """Ask the provider where a checkout stands and act on it. Never credits
    from a webhook body alone -- only from this answer. `late_ok` (webhooks):
    also look at a checkout we already closed, in case the money came late."""
    from apps.integrations.payments import get_provider

    if checkout.status == "paid" or (checkout.status != "pending" and not late_ok):
        return checkout
    provider = get_provider(checkout.provider)
    try:
        answer = provider.fetch_status(checkout)
    except Exception as exc:  # noqa: BLE001
        PaymentEvent.objects.create(provider=checkout.provider, source="status_check", checkout=checkout,
                                    provider_reference=checkout.provider_reference, outcome="provider_error",
                                    error=str(exc)[:255])
        return checkout
    event = PaymentEvent.objects.create(
        provider=checkout.provider, source="status_check", event_type=answer.status, checkout=checkout,
        provider_reference=checkout.provider_reference, verified=True,
        payload={**answer.raw, "status": answer.status, "amount": str(answer.amount or ""), "currency": answer.currency,
                 "transaction_id": answer.transaction_id})
    Checkout.objects.filter(pk=checkout.pk).update(last_checked_at=timezone.now(), checks=checkout.checks + 1)
    if answer.status == "paid":
        try:
            event.outcome = confirm_checkout(checkout.pk, answer)
        except ValueError as exc:
            event.outcome, event.error = "not_credited", str(exc)[:255]
            _log(None, "checkout_not_credited", f"Paid checkout couldn't be credited: {exc}", checkout.tenant,
                 checkout=str(checkout.id))
    elif checkout.status != "pending":
        event.outcome = "no_change"
    elif answer.status in ("failed", "expired"):
        event.outcome = _close_checkout(checkout.pk, answer.status, answer.failure_reason)
    elif timezone.now() > checkout.expires_at:
        event.outcome = _close_checkout(checkout.pk, "expired", "No payment arrived in time.")
    else:
        event.outcome = "still_pending"
    event.save(update_fields=["outcome", "error", "updated_at"])
    checkout.refresh_from_db()
    return checkout


@transaction.atomic
def _close_checkout(checkout_id, status, reason=""):
    checkout = Checkout.objects.select_for_update().get(pk=checkout_id)
    if checkout.status != "pending":
        return f"already_{checkout.status}"
    checkout.status, checkout.failure_reason = status, (reason or "")[:255]
    checkout.save(update_fields=["status", "failure_reason", "updated_at"])
    _log(None, f"checkout_{status}", f"Online checkout {status}: {checkout.plan.name}, {checkout.currency} {checkout.amount:,.0f}",
         checkout.tenant, checkout=str(checkout.id), reason=checkout.failure_reason)
    return status


@transaction.atomic
def confirm_checkout(checkout_id, answer) -> str:
    """Credit a checkout the provider says is paid. Safe to call twice."""
    checkout = Checkout.objects.select_for_update().select_related("tenant", "plan").get(pk=checkout_id)
    if checkout.status == "paid":
        return "already_paid"
    if checkout.status != "pending":
        # Paid after we gave up on it (expired/failed): still their money.
        _log(None, "checkout_late_payment", f"Payment arrived for a {checkout.status} checkout", checkout.tenant,
             checkout=str(checkout.id))
    if answer.amount is None or answer.amount < checkout.amount or (answer.currency or checkout.currency) != checkout.currency:
        _log(None, "checkout_amount_mismatch",
             f"Provider reported {answer.currency} {answer.amount} for a {checkout.currency} {checkout.amount:,.0f} checkout — not credited",
             checkout.tenant, checkout=str(checkout.id), reported_amount=str(answer.amount), reported_currency=answer.currency)
        return "amount_mismatch"
    payment = apply_payment(
        checkout.tenant, amount=answer.amount, currency=checkout.currency, method=answer.method or "mobile_money",
        months=checkout.months, reference=answer.transaction_id or checkout.provider_reference,
        provider=checkout.provider, provider_reference=checkout.provider_reference, plan=checkout.plan,
        notes=f"Online checkout {checkout.id}",
    )
    checkout.status, checkout.paid_at, checkout.payment = "paid", timezone.now(), payment
    checkout.method = answer.method or checkout.method
    checkout.save(update_fields=["status", "paid_at", "payment", "method", "updated_at"])
    notify_billing_admins(checkout.tenant, "Payment received",
                          f"{checkout.currency} {checkout.amount:,.0f} for {checkout.plan.name}, "
                          f"{checkout.months} month{'s' if checkout.months != 1 else ''}. Paid until {payment.period_end:%d %b %Y}.",
                          level="success", kind="payment_received")
    return "credited"


SAFE_HEADERS = ("content-type", "user-agent", "x-forwarded-for")


def handle_webhook(provider_name: str, body: bytes, headers: dict) -> tuple[int, str]:
    """Store, verify, then confirm with the provider. Returns (http status, outcome)."""
    from apps.integrations.payments import get_provider

    headers = {k.lower(): v for k, v in headers.items()}
    try:
        provider = get_provider(provider_name)
    except LookupError:
        return 404, "unknown_provider"
    result = provider.parse_webhook(body, headers)
    payload = result.raw
    if not payload:
        try:
            payload = json.loads(body or b"{}")
        except ValueError:
            payload = {"_raw": (body or b"")[:2000].decode("utf-8", "replace")}
    event = PaymentEvent.objects.create(
        provider=provider.name, source="webhook", event_type=result.event_type[:60],
        provider_reference=result.provider_reference[:120], verified=result.verified, payload=payload,
        headers={k: v for k, v in headers.items() if k in SAFE_HEADERS}, error=result.error[:255])
    if not result.verified:
        event.outcome = "rejected"
        event.save(update_fields=["outcome", "updated_at"])
        _log(None, "webhook_rejected", f"Unverified {provider.name} webhook rejected", None,
             event=str(event.id), reference=result.provider_reference, error=result.error)
        return 400, "rejected"
    checkout = Checkout.objects.filter(provider=provider.name, provider_reference=result.provider_reference).first()
    if checkout is None:
        event.outcome = "unknown_reference"
        event.save(update_fields=["outcome", "updated_at"])
        return 200, "unknown_reference"
    event.checkout = checkout
    checkout = check_checkout(checkout, late_ok=True)
    event.outcome = f"checkout_{checkout.status}"
    event.save(update_fields=["checkout", "outcome", "updated_at"])
    return 200, event.outcome


def sandbox_complete(reference: str, outcome: str) -> tuple[int, str]:
    """The sandbox checkout page's Pay / Fail buttons: play the provider."""
    from apps.integrations.payments.sandbox import sign

    if settings.PAYMENT_PROVIDER != "sandbox" or not settings.PAYMENT_ALLOW_SANDBOX:
        return 404, "sandbox_off"
    if outcome not in ("paid", "failed"):
        return 400, "bad_outcome"
    checkout = Checkout.objects.filter(provider="sandbox", provider_reference=reference).first()
    if checkout is None:
        return 404, "unknown_reference"
    checkout.provider_data = {**checkout.provider_data, "sandbox_outcome": outcome}
    checkout.save(update_fields=["provider_data", "updated_at"])
    body = json.dumps({"event": "payment.updated", "reference": reference}).encode()
    return handle_webhook("sandbox", body, {"X-Sandbox-Signature": sign(body), "Content-Type": "application/json"})


# ── sweeps (Celery beat) ─────────────────────────────────────────────

def reconcile_pending_checkouts() -> int:
    """Webhooks get lost: ask the provider about checkouts still pending."""
    now = timezone.now()
    due = Checkout.objects.filter(status="pending", created_at__lt=now - timedelta(minutes=2)).exclude(
        last_checked_at__gt=now - timedelta(minutes=5))
    n = 0
    for checkout in due[:200]:
        check_checkout(checkout)
        n += 1
    return n


def sweep_subscriptions() -> dict:
    """Daily: start scheduled plan changes, and move lapsed paid
    subscriptions to past due (with warnings), then to limited."""
    now = timezone.now()
    grace = timedelta(days=settings.PAYMENT_GRACE_DAYS)
    out = {"plan_changes": 0, "past_due": 0, "limited": 0}

    for sub in Subscription.objects.select_related("tenant", "plan", "next_plan").filter(
            next_plan__isnull=False, next_plan_at__lte=now):
        before = sub.plan.name
        switch_plan(sub, sub.next_plan)
        _log(None, "plan_change_applied", f"Scheduled plan change: {before} → {sub.plan.name}", sub.tenant)
        out["plan_changes"] += 1

    for sub in Subscription.objects.select_related("tenant").filter(status="active", current_period_end__lt=now):
        sub.status = "past_due"
        sub.save(update_fields=["status", "updated_at"])
        _log(None, "subscription_past_due", "Paid period ended without a new payment", sub.tenant,
             period_end=sub.current_period_end.isoformat())
        notify_billing_admins(sub.tenant, "Your subscription payment is due",
                              f"Your paid period ended. Pay within {settings.PAYMENT_GRACE_DAYS} days to keep full access.",
                              level="warning", kind="payment_due")
        out["past_due"] += 1

    for sub in Subscription.objects.select_related("tenant").filter(status="past_due", current_period_end__lt=now - grace):
        sub.status = "limited"
        sub.save(update_fields=["status", "updated_at"])
        _log(None, "subscription_limited", "Unpaid after the grace period", sub.tenant)
        notify_billing_admins(sub.tenant, "Your workspace is now limited",
                              "Your subscription is unpaid. Pay in Billing to restore full access.",
                              level="warning", kind="payment_overdue")
        out["limited"] += 1
    return out

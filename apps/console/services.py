"""Console actions on workspaces. Each one changes the workspace's
subscription or status through the billing services and writes an audit row
in the same transaction, so the log never disagrees with what happened."""
import calendar
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.billing.models import Plan, Subscription
from apps.billing.services import change_plan as billing_change_plan
from apps.billing.services import record_payment as billing_record_payment
from apps.console.models import PlatformAuditLog, PlatformPayment
from apps.console.permissions import role_of
from apps.core.models import StatusModel


def log(actor, action, summary, tenant=None, **details):
    return PlatformAuditLog.objects.create(
        actor=actor, actor_role=role_of(actor), action=action, tenant=tenant,
        summary=summary[:255], details=details,
    )


def _subscription(tenant) -> Subscription | None:
    return Subscription.objects.select_related("plan").filter(tenant=tenant).first()


def _add_months(d: date, months: int) -> date:
    month = d.month - 1 + months
    year = d.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


@transaction.atomic
def extend_trial(actor, tenant, days: int, reason: str = ""):
    if not 1 <= int(days) <= 90:
        raise ValueError("Extend by 1 to 90 days.")
    sub = Subscription.objects.select_for_update().filter(tenant=tenant).first()
    if sub is None:
        raise ValueError("This workspace has no subscription yet.")
    if sub.status not in ("trialing", "limited"):
        raise ValueError("Only a workspace on trial (or whose trial ended unpaid) can have its trial extended.")
    now = timezone.now()
    base = sub.trial_ends_at if sub.trial_ends_at and sub.trial_ends_at > now else now
    before = sub.trial_ends_at
    sub.trial_ends_at = base + timedelta(days=int(days))
    sub.status, sub.is_trial = "trialing", True
    sub.save(update_fields=["trial_ends_at", "status", "is_trial", "updated_at"])
    log(actor, "extend_trial", f"Trial extended by {days} days", tenant,
        days=int(days), reason=reason, before=before.isoformat() if before else None,
        after=sub.trial_ends_at.isoformat())
    return sub


@transaction.atomic
def change_plan(actor, tenant, plan_code: str, reason: str = ""):
    plan = Plan.objects.filter(code=plan_code).first()
    if plan is None:
        raise ValueError("Unknown plan.")
    sub = Subscription.objects.select_for_update().select_related("plan").filter(tenant=tenant).first()
    if sub is None:
        raise ValueError("This workspace has no subscription yet.")
    before = sub.plan.code
    if before == plan.code:
        raise ValueError(f"The workspace is already on {plan.name}.")
    billing_change_plan(sub, plan)
    tenant.plan = plan.code if plan.code in dict(tenant.PLAN_CHOICES) else tenant.plan
    tenant.save(update_fields=["plan", "updated_at"])
    log(actor, "change_plan", f"Plan changed from {before} to {plan.code}", tenant,
        before=before, after=plan.code, reason=reason)
    return sub


def _amount(value):
    try:
        amount = Decimal(str(value).replace(",", "")).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        raise ValueError("Enter the amount received.")
    if amount <= 0:
        raise ValueError("The amount must be more than zero.")
    return amount


@transaction.atomic
def record_payment(actor, tenant, *, amount, currency="TZS", method="bank_transfer", reference="",
                   paid_on=None, months=1, notes=""):
    """A payment for the subscription: extends the paid period from where it
    ends now (or from the payment date if it has lapsed) by `months`."""
    amount = _amount(amount)
    months = int(months or 1)
    if not 1 <= months <= 36:
        raise ValueError("A payment covers 1 to 36 months.")
    if method not in dict(PlatformPayment.METHODS):
        raise ValueError("Choose how it was paid.")
    paid_on = paid_on or timezone.localdate()
    if isinstance(paid_on, str):
        paid_on = date.fromisoformat(paid_on)
    if paid_on > timezone.localdate():
        raise ValueError("The payment date can't be in the future.")
    sub = Subscription.objects.select_for_update().select_related("plan").filter(tenant=tenant).first()
    if sub is None:
        raise ValueError("This workspace has no subscription yet.")

    current_end = timezone.localtime(sub.current_period_end).date() if sub.current_period_end else None
    start = current_end if current_end and current_end >= paid_on and sub.status == "active" else paid_on
    end = _add_months(start, months)
    payment = PlatformPayment.objects.create(
        tenant=tenant, amount=amount, currency=(currency or "TZS").upper()[:3], method=method,
        reference=(reference or "").strip()[:120], paid_on=paid_on, months=months,
        period_start=start, period_end=end, notes=(notes or "").strip(), recorded_by=actor,
    )
    subscription_method = {"bank_transfer": "bank_transfer", "mobile_money": "mobile_money", "card": "card"}.get(method, "manual")
    billing_record_payment(
        sub, method=subscription_method, reference=payment.reference,
        period_end=timezone.make_aware(datetime.combine(end, time.min)),
    )
    if tenant.status != "active":
        StatusModel.activate(tenant, changed_by=actor)  # see set_suspended
    log(actor, "record_payment", f"Payment {payment.currency} {payment.amount:,.2f} recorded ({months} month{'s' if months != 1 else ''})",
        tenant, payment=str(payment.id), amount=str(payment.amount), currency=payment.currency, method=method,
        reference=payment.reference, period_start=start.isoformat(), period_end=end.isoformat())
    return payment


@transaction.atomic
def set_suspended(actor, tenant, suspended: bool, reason: str = ""):
    if tenant.schema_name == "public":
        raise ValueError("The platform itself can't be suspended.")
    if suspended:
        if not (reason or "").strip():
            raise ValueError("Give the reason for suspending the workspace.")
        if tenant.status == "suspended":
            raise ValueError("The workspace is already suspended.")
        tenant.suspend(changed_by=actor)
        log(actor, "suspend", "Workspace suspended", tenant, reason=reason.strip())
    else:
        if tenant.status == "active":
            raise ValueError("The workspace is already active.")
        # Not tenant.activate(): TenantMixin.activate() switches the DB
        # connection to the workspace's schema and shadows StatusModel's.
        StatusModel.activate(tenant, changed_by=actor)
        log(actor, "reactivate", "Workspace reactivated", tenant, reason=(reason or "").strip())
    return tenant


def rebuild_schema(actor, tenant):
    """Queue the schema build again for a workspace whose setup failed or never ran."""
    from apps.tenants.tasks import provision_tenant_schema

    if tenant.schema_name == "public":
        raise ValueError("The platform's own schema is not rebuilt from here.")
    if tenant.schema_status == "ready":
        raise ValueError("This workspace's setup already finished.")
    tenant.schema_status = "pending"
    tenant.save(update_fields=["schema_status", "updated_at"])
    provision_tenant_schema.delay(tenant.id)
    log(actor, "rebuild_schema", "Workspace setup queued again", tenant)
    return tenant


@transaction.atomic
def set_feature(actor, tenant, entitlement_code: str, enabled, note: str = ""):
    """Turn one feature on or off for this workspace, or back to its plan's default (enabled=None)."""
    from apps.billing.models import Entitlement, TenantEntitlementOverride

    entitlement = Entitlement.objects.filter(code=entitlement_code).first()
    if entitlement is None:
        raise ValueError("Unknown feature.")
    if enabled is None:
        TenantEntitlementOverride.objects.filter(tenant=tenant, entitlement=entitlement).delete()
        log(actor, "feature_default", f"{entitlement.name}: back to the plan's default", tenant,
            feature=entitlement.code)
        return None
    override, _ = TenantEntitlementOverride.objects.update_or_create(
        tenant=tenant, entitlement=entitlement, defaults={"enabled": bool(enabled), "note": (note or "")[:255]},
    )
    log(actor, "feature_on" if enabled else "feature_off",
        f"{entitlement.name} turned {'on' if enabled else 'off'}", tenant, feature=entitlement.code, note=note)
    return override


# ── Phase 2: plans, trial length, users ─────────────────────────────────

PLAN_FIELDS = ("name", "description", "monthly_price", "currency", "user_cap", "is_featured", "sort_order")


def _clean_plan(data, partial):
    from django.utils.text import slugify as _slug
    out = {}
    if "name" in data or not partial:
        name = (data.get("name") or "").strip()
        if not name:
            raise ValueError("Give the plan a name.")
        out["name"] = name[:100]
    if "description" in data:
        out["description"] = (data.get("description") or "").strip()[:255]
    if "monthly_price" in data or not partial:
        price = Decimal(str(data.get("monthly_price") or "0").replace(",", "")).quantize(Decimal("0.01"))
        if price < 0:
            raise ValueError("The price can't be negative.")
        out["monthly_price"] = price
    if "currency" in data:
        out["currency"] = (data.get("currency") or "TZS").upper()[:3]
    if "user_cap" in data:
        cap = data.get("user_cap")
        cap = None if cap in (None, "", "unlimited") else int(cap)
        if cap is not None and cap < 1:
            raise ValueError("The user limit must be at least 1, or unlimited.")
        out["user_cap"] = cap
    if "is_featured" in data:
        out["is_featured"] = bool(data.get("is_featured"))
    if "sort_order" in data:
        out["sort_order"] = max(0, int(data.get("sort_order") or 0))
    if not partial:
        code = _slug(data.get("code") or out["name"])[:30]
        if not code:
            raise ValueError("Give the plan a code.")
        if Plan.all_objects.filter(code=code).exists():
            raise ValueError(f"A plan with the code “{code}” already exists.")
        out["code"] = code
    return out


@transaction.atomic
def save_plan(actor, data, code=None):
    try:
        values = _clean_plan(data, partial=code is not None)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("Check the price and the user limit.") from exc
    manager = Plan.all_objects
    if code is None:
        plan = Plan.objects.create(**values)
        log(actor, "plan_created", f"Plan {plan.name} created", plan=plan.code, values={k: str(v) for k, v in values.items()})
        return plan
    plan = manager.select_for_update().filter(code=code).first()
    if plan is None:
        raise ValueError("Unknown plan.")
    changes = {k: [str(getattr(plan, k)), str(v)] for k, v in values.items() if getattr(plan, k) != v}
    for k, v in values.items():
        setattr(plan, k, v)
    plan.save()
    if changes:
        log(actor, "plan_updated", f"Plan {plan.name} updated", plan=plan.code, changes=changes)
    return plan


@transaction.atomic
def set_plan_status(actor, code, active: bool):
    manager = Plan.all_objects
    plan = manager.select_for_update().filter(code=code).first()
    if plan is None:
        raise ValueError("Unknown plan.")
    if not active and Subscription.objects.filter(plan=plan).exclude(status="cancelled").exists():
        raise ValueError("Workspaces are still on this plan. Move them to another plan first.")
    plan.activate(changed_by=actor) if active else plan.archive(changed_by=actor)
    log(actor, "plan_restored" if active else "plan_archived", f"Plan {plan.name} {'restored' if active else 'archived'}", plan=plan.code)
    return plan


@transaction.atomic
def set_plan_feature(actor, code, feature_code, enabled: bool):
    from apps.billing.models import Entitlement, PlanEntitlement
    manager = Plan.all_objects
    plan = manager.filter(code=code).first()
    feature = Entitlement.objects.filter(code=feature_code).first()
    if plan is None or feature is None:
        raise ValueError("Unknown plan or feature.")
    PlanEntitlement.objects.update_or_create(plan=plan, entitlement=feature, defaults={"enabled_by_default": bool(enabled)})
    log(actor, "plan_feature", f"{plan.name}: {feature.name} {'included' if enabled else 'not included'}",
        plan=plan.code, feature=feature.code, enabled=bool(enabled))


def set_trial_days(actor, days):
    from apps.billing.models import PlatformConfiguration
    days = int(days)
    if not 1 <= days <= 90:
        raise ValueError("A trial lasts 1 to 90 days.")
    config = PlatformConfiguration.get_solo()
    before = config.trial_duration_days
    config.trial_duration_days = days
    config.save(update_fields=["trial_duration_days", "updated_at"])
    log(actor, "trial_length", f"New workspaces' trial: {before} → {days} days", before=before, after=days)
    return config


def set_user_active(actor, user, active: bool, reason=""):
    if user.pk == actor.pk:
        raise ValueError("You can't deactivate yourself.")
    if user.platform_role == "founder" and not active:
        raise ValueError("Remove this person's founder role from the Team page first.")
    if not active and not (reason or "").strip():
        raise ValueError("Give the reason for deactivating this person.")
    if user.is_active == active:
        raise ValueError("Already " + ("active." if active else "deactivated."))
    user.is_active = active
    user.save(update_fields=["is_active"])
    if not active:
        # End their sessions now: blacklist every refresh token they hold.
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken
        for t in OutstandingToken.objects.filter(user=user):
            BlacklistedToken.objects.get_or_create(token=t)
    log(actor, "user_reactivated" if active else "user_deactivated",
        f"{user.email} {'reactivated' if active else 'deactivated'}", email=user.email, reason=(reason or "").strip())


def password_reset_link(actor, user):
    """A reset link for the person (emailed when email is set up) -- shown to
    the console user too, so support can pass it on over the phone or chat."""
    from django.conf import settings
    from django.contrib.auth.tokens import PasswordResetTokenGenerator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from apps.integrations.email.dispatcher import send_email

    if not user.is_active:
        raise ValueError("Reactivate this person first.")
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = PasswordResetTokenGenerator().make_token(user)
    link = f"{settings.APP_SITE_URL}/reset-password?uid={uid}&token={token}"
    try:
        delivery = send_email(user.email, "Reset your Shehena password",
                              f'<p>Set a new password for your Shehena account:</p><p><a href="{link}">Reset password</a></p>',
                              f"Set a new password for your Shehena account: {link}")
    except Exception:  # noqa: BLE001
        delivery = "email-failed"
    log(actor, "password_reset_link", f"Password reset link made for {user.email}", email=user.email, delivery=delivery)
    return link, delivery

from datetime import timedelta
from django.utils import timezone
from apps.billing.models import Subscription, PlatformConfiguration


def start_trial(tenant, plan) -> Subscription:
    """Provision a trial subscription on signup. Trial length comes from the
    single-row PlatformConfiguration so it can be tuned without a deploy."""
    config = PlatformConfiguration.get_solo()
    now = timezone.now()
    subscription, _ = Subscription.objects.update_or_create(
        tenant=tenant,
        defaults={
            "plan": plan,
            "status": "trialing",
            "is_trial": True,
            "trial_started_at": now,
            "trial_ends_at": now + timedelta(days=config.trial_duration_days),
        },
    )
    return subscription


def expire_trial(subscription: Subscription) -> Subscription:
    """Move an ended, unpaid trial to 'limited'. Called by a scheduled sweep."""
    if subscription.status == "trialing":
        subscription.status = "limited"
        subscription.is_trial = False
        subscription.save(update_fields=["status", "is_trial", "updated_at"])
    return subscription


def record_payment(subscription: Subscription, *, method: str, reference: str = "", period_end=None) -> Subscription:
    """Mark a subscription paid — the seam a real payment gateway webhook
    (mobile money, Stripe, bank confirmation) plugs into."""
    now = timezone.now()
    subscription.status = "active"
    subscription.is_trial = False
    subscription.payment_method = method
    subscription.last_payment_at = now
    subscription.last_payment_reference = reference
    subscription.current_period_end = period_end or (now + timedelta(days=30))
    subscription.save()
    return subscription


def change_plan(subscription: Subscription, plan) -> Subscription:
    """Upgrade or downgrade — swapping the plan is always a data change."""
    subscription.plan = plan
    subscription.save(update_fields=["plan", "updated_at"])
    return subscription

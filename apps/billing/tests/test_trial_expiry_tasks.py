from datetime import timedelta

import pytest
from django.utils import timezone

from apps.billing.models import Plan, Subscription
from apps.billing.tasks.trial_expiry import expire_ended_trials, notify_trials_expiring_soon
from apps.tenants.models import Tenant


@pytest.fixture
def starter_plan(db):
    return Plan.objects.create(code="starter", name="Starter", monthly_price=0)


@pytest.mark.django_db
def test_expire_ended_trials_flips_status(starter_plan):
    tenant = Tenant.objects.create(name="Expired Co", schema_name="expired_co_test", schema_status="ready")
    sub = Subscription.objects.create(
        tenant=tenant,
        plan=starter_plan,
        status="trialing",
        is_trial=True,
        trial_ends_at=timezone.now() - timedelta(hours=1),
    )

    count = expire_ended_trials()

    sub.refresh_from_db()
    assert count == 1
    assert sub.status == "limited"
    assert sub.is_trial is False


@pytest.mark.django_db
def test_notify_trials_expiring_soon_skips_non_imminent_trials(starter_plan):
    tenant = Tenant.objects.create(name="Later Co", schema_name="later_co_test", schema_status="ready")
    Subscription.objects.create(
        tenant=tenant,
        plan=starter_plan,
        status="trialing",
        is_trial=True,
        trial_ends_at=timezone.now() + timedelta(days=10),
    )

    assert notify_trials_expiring_soon() == 0

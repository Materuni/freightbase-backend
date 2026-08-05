"""Fast platform-level checks: URL wiring, handoff expiry, dynamic plan seeding."""
from datetime import timedelta

import pytest
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone


def test_public_and_tenant_urlconfs_wired():
    assert reverse("accounts_public:register_tenant", urlconf="freightbase.urls_public").endswith("/register/")
    assert reverse("accounts_public:resolve_workspace", urlconf="freightbase.urls_public").endswith("/resolve/")
    assert reverse("accounts:handoff_login", urlconf="freightbase.urls").endswith("/handoff/")
    assert reverse("billing:subscription", urlconf="freightbase.urls").endswith("/subscription/")
    assert reverse("notifications:list", urlconf="freightbase.urls").endswith("/notifications/")
    assert reverse("notifications:read_all", urlconf="freightbase.urls").endswith("/read-all/")
    assert reverse("bond:inbond_file-list", urlconf="freightbase.urls").endswith("/in-bond-files/")
    assert reverse("bond:chassis_unit-release", urlconf="freightbase.urls", args=["x"]).endswith("/release/")
    assert reverse("cash:cash_request-list", urlconf="freightbase.urls").endswith("/cash-requests/")
    assert reverse("cash:cash_request-approve", urlconf="freightbase.urls", args=["x"]).endswith("/approve/")


def test_login_handoff_expiry_window():
    from apps.accounts.models import LoginHandoff

    live = LoginHandoff(expires_at=timezone.now() + timedelta(minutes=2))
    assert live.is_valid
    stale = LoginHandoff(expires_at=timezone.now() - timedelta(seconds=1))
    assert not stale.is_valid


@pytest.mark.django_db
def test_seed_plans_is_idempotent():
    from apps.billing.models import Plan, Entitlement

    call_command("seed_plans")
    call_command("seed_plans")  # second run must not duplicate
    assert Plan.objects.count() == 3
    assert set(Plan.objects.values_list("code", flat=True)) == {"starter", "growth", "enterprise"}
    assert Entitlement.objects.count() == 6

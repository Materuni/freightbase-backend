"""Default TZS/USD rate: copied onto new clearance files, never back-filled."""
from decimal import Decimal

from django_tenants.utils import schema_context
from rest_framework.test import APIRequestFactory, force_authenticate
import pytest

from apps.clearance.tests.test_clearance_ops_parity import make_file, make_tenant, make_user
from apps.finance.models import ExchangeRateSetting
from apps.finance.views.exchange_rate import ExchangeRateSettingView

pytestmark = pytest.mark.django_db


def _request(method, user, tenant, data=None):
    req = getattr(APIRequestFactory(), method)("/", data or {}, format="json")
    req.tenant = tenant
    force_authenticate(req, user=user)
    return ExchangeRateSettingView.as_view()(req)


def test_new_file_copies_default_and_keeps_it_after_change():
    tenant = make_tenant("t_fx_snapshot")
    with schema_context(tenant.schema_name):
        setting = ExchangeRateSetting.get_or_create_default()
        setting.tzs_per_usd = Decimal("2550")
        setting.save()
        file = make_file()
        assert file.dollar_rate == Decimal("2550")

        setting.tzs_per_usd = Decimal("2700")
        setting.save()
        file.refresh_from_db()
        assert file.dollar_rate == Decimal("2550")      # old file unchanged
        assert make_file().dollar_rate == Decimal("2700")  # new file takes the new default


def test_explicit_rate_and_no_default():
    tenant = make_tenant("t_fx_explicit")
    with schema_context(tenant.schema_name):
        assert make_file().dollar_rate is None          # no default set: left blank
        ExchangeRateSetting.objects.create(tzs_per_usd=Decimal("2550"))
        assert make_file(dollar_rate=Decimal("2600")).dollar_rate == Decimal("2600")


def test_owner_updates_and_staff_cannot():
    tenant = make_tenant("t_fx_api")
    with schema_context(tenant.schema_name):
        owner = make_user("fx_owner", tenant, role="owner")
        staff = make_user("fx_staff", tenant, department_category="declaration")
        assert _request("patch", owner, tenant, {"tzs_per_usd": "2580"}).status_code == 200
        assert ExchangeRateSetting.current_tzs_per_usd() == Decimal("2580")
        assert _request("get", staff, tenant).data["tzs_per_usd"] == "2580.00"
        assert _request("patch", staff, tenant, {"tzs_per_usd": "1"}).status_code == 403
        assert _request("patch", owner, tenant, {"tzs_per_usd": "0"}).status_code == 400
